"""The web page and its small API."""
import base64
import binascii
import hashlib
import hmac
import json
import os
import re
import secrets
import sys
import threading
import time
from datetime import timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import elf

HERE = Path(__file__).parent
MAX_BODY = 9_000_000
WORK = threading.Lock()  # one reading at a time keeps inside the free limit
FAILS = []


def secret(name, make):
    """A value kept only on this machine, made the first time it is needed."""
    f = elf.DATA / name
    elf.DATA.mkdir(parents=True, exist_ok=True)
    if not f.exists():
        fd = os.open(f, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as out:
            out.write(make())
    return f.read_text().strip()


def passcode():
    return secret("passcode.txt", lambda: "-".join(secrets.token_hex(2) for _ in range(3)))


def ticket():
    return hmac.new(secret("cookie.key", lambda: secrets.token_hex(32)).encode(), passcode().encode(), hashlib.sha256).hexdigest()


def view(item):
    d = elf.due(item)
    return dict(item, due=d.isoformat() if d else None)


def samples():
    """Made-up notices for visitors, with dates that always look current."""
    got = json.loads((HERE / "static" / "samples.json").read_text(encoding="utf-8"))
    for i in got["items"]:
        real = elf.now().replace(minute=0, second=0, microsecond=0) + timedelta(hours=i.pop("due_in_hours"))
        flyer = real + timedelta(hours=i.pop("flyer_late_hours"))
        fact = lambda t: {"date": t.date().isoformat(), "time": t.strftime("%H:%M"), "zone": "GMT", "quote": ""}
        i["facts"]["deadline"] = fact(flyer)
        i["checks"]["deadline"].update(page=fact(real), quote=f"Entries close on {real.day} {real:%B} at {real:%H:%M} GMT")
    return dict(got, items=[view(i) for i in got["items"]])


class Handler(BaseHTTPRequestHandler):
    server_version = "DeadlineElf"
    sys_version = ""
    timeout = 60

    def log_message(self, fmt, *args):
        print(self.command, self.path.split("?")[0], args[1] if len(args) > 1 else "", file=sys.stderr, flush=True)

    def send(self, code, body, kind="application/json", extra=()):
        if not isinstance(body, bytes):
            body = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", "default-src 'none'; script-src 'self'; style-src 'self'; "
                         "img-src 'self' data: blob:; connect-src 'self'; form-action 'none'; base-uri 'none'; frame-ancestors 'none'")
        for k, v in extra:
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def owner(self):
        m = re.search(r"(?:^|;\s*)elf=([0-9a-f]{64})(?:;|$)", self.headers.get("Cookie") or "")
        return bool(m) and hmac.compare_digest(m[1], ticket())

    def do_GET(self):
        path = self.path.split("?")[0]
        static = {"/": ("index.html", "text/html; charset=utf-8"), "/elf.css": ("elf.css", "text/css; charset=utf-8"),
                  "/elf.js": ("elf.js", "text/javascript; charset=utf-8")}
        if path in static:
            name, kind = static[path]
            return self.send(200, (HERE / "static" / name).read_bytes(), kind)
        if path == "/api/list":
            if not self.owner():
                return self.send(200, dict(samples(), owner=False))
            return self.send(200, {"owner": True, "items": [view(i) for i in elf.items()], "brief": elf.latest_brief()})
        m = re.fullmatch(r"/calendar/(\d{1,9})\.ics", path)
        if m and self.owner():
            for i in elf.items():
                if i["id"] == int(m[1]):
                    try:
                        return self.send(200, elf.calendar(i), "text/calendar; charset=utf-8",
                                         [("Content-Disposition", 'attachment; filename="deadline.ics"')])
                    except elf.ElfError as e:
                        return self.send(400, {"error": str(e)})
        self.send(404, {"error": "Nothing here."})

    do_HEAD = do_GET

    def body(self):
        try:
            size = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            size = -1
        if not 0 <= size <= MAX_BODY:
            self.close_connection = True
            raise elf.ElfError("That file is too big.")
        try:
            got = json.loads(self.rfile.read(size) or b"{}")
        except ValueError:
            got = None
        if not isinstance(got, dict):
            raise elf.ElfError("That request could not be read.")
        return got

    def do_POST(self):
        path = self.path.split("?")[0]
        try:
            got = self.body()
            # Other sites cannot add this header, so they cannot use the owner's cookie.
            if self.headers.get("X-Elf") != "1":
                return self.send(403, {"error": "Not allowed."})
            if path == "/api/login":
                return self.login(got)
            if not self.owner():
                return self.send(401, {"error": "Enter the passcode first."})
            if path == "/api/delete":
                ok = isinstance(got.get("id"), int) and elf.delete(got["id"])
                return self.send(200 if ok else 404, {"ok": ok})
            if path not in ("/api/add", "/api/morning"):
                return self.send(404, {"error": "Nothing here."})
            if not WORK.acquire(timeout=100):
                raise elf.ElfError("The elf is busy. Try again in a minute.")
            try:
                if path == "/api/morning":
                    return self.send(200, elf.morning())
                if isinstance(got.get("url"), str) and got["url"].strip():
                    return self.send(200, view(elf.add_link(got["url"][:2000])))
                data = base64.b64decode(got.get("data") or "", validate=True)
                if not data:
                    raise elf.ElfError("Add a flyer or a link first.")
                return self.send(200, view(elf.add_file(got.get("kind"), data, str(got.get("official") or ""))))
            finally:
                WORK.release()
        except elf.ElfError as e:
            self.send(400, {"error": str(e)})
        except (binascii.Error, TypeError):
            self.send(400, {"error": "That file could not be read."})

    def login(self, got):
        cutoff = time.time() - 600
        FAILS[:] = [t for t in FAILS if t > cutoff]
        if len(FAILS) >= 10:
            return self.send(429, {"error": "Too many tries. Wait ten minutes."})
        if not hmac.compare_digest(str(got.get("passcode") or "").strip().encode(), passcode().encode()):
            FAILS.append(time.time())
            return self.send(401, {"error": "That is not the passcode."})
        safe = "" if self.headers.get("Host", "").startswith(("localhost", "127.0.0.1")) else "; Secure"
        self.send(200, {"ok": True}, extra=[("Set-Cookie", f"elf={ticket()}; Path=/; HttpOnly; SameSite=Strict; Max-Age=2592000{safe}")])


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8080"))
    passcode()
    print(f"Deadline Elf on port {port}", flush=True)
    ThreadingHTTPServer((os.environ.get("ELF_HOST", "0.0.0.0"), port), Handler).serve_forever()
