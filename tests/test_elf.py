import json
import os
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent.parent))
os.environ["ELF_DATA"] = tempfile.mkdtemp()
import app
import elf
import safefetch
from safefetch import FetchError

SOON = (elf.now() + timedelta(days=10)).date().isoformat()
LATER = (elf.now() + timedelta(days=12)).date().isoformat()


def dl(d="", t="", z="", q=""):
    return {"date": d, "time": t, "zone": z, "quote": q}


NONE = {"status": "not_found", "page_says": "", "quote": ""}


def read(**k):
    return {"name": "Robot Cup", "organiser": "Makers", "deadline": dl(SOON), "who": "Anyone", "cost": "Free",
            "official_url": "example.org/cup", **k}


def check(**k):
    return {"same_opportunity": True, "deadline": dl(), "who": NONE, "cost": NONE, "follow": -1, **k}


def page(text, links=()):
    return lambda url: (url, [elf.text_part(text)], text, list(links))


class Dates(unittest.TestCase):
    def test_zones(self):
        at = lambda *a: elf.moment(dl(*a)).isoformat()
        self.assertEqual(at("2027-01-01", "23:59", "PST"), "2027-01-02T07:59:00+00:00")
        self.assertEqual(at("2027-01-05", "23:59", "UTC+1"), "2027-01-05T22:59:00+00:00")
        self.assertEqual(at("2027-01-05"), "2027-01-05T23:59:00+00:00")
        self.assertEqual(at("2027-01-05", "", "AoE"), "2027-01-06T11:59:00+00:00")

    def test_zone_words_on_real_flyers(self):
        at = lambda z: elf.moment({"date": "2027-01-21", "time": "23:59", "zone": z}).strftime("%d %H:%M")
        self.assertEqual([at("Geneva Time"), at("ET"), at("Pacific time"), at("CET/UTC+1"), at("JST (UTC+9)")],
                         ["21 22:59", "22 04:59", "22 07:59", "21 22:59", "21 14:59"])
        self.assertIsNone(elf.zone("a/b/c, nowhere"))

    def test_a_missing_year_is_not_pushed_forward(self):
        with mock.patch.object(elf, "now", lambda: datetime(2026, 12, 28, tzinfo=timezone.utc)):
            year = lambda d, q: elf.settle_year({"date": d, "time": "", "zone": "", "quote": q})["date"]
            self.assertEqual(year("2027-11-15", "Applications close on November 15."), "2026-11-15")
            self.assertEqual(year("2027-10-07", "Wednesday, October 7th at 11:59 PM"), "2026-10-07")
            self.assertEqual(year("2027-01-24", "until 24 January"), "2027-01-24")
            self.assertEqual(year("2027-07-31", "by 31 July"), "2027-07-31")
            self.assertEqual(year("2027-11-15", "15 November 2027"), "2027-11-15")

    def test_date_from_the_quoted_words(self):
        with mock.patch.object(elf, "now", lambda: datetime(2026, 12, 28, tzinfo=timezone.utc)):
            got = lambda q: elf.clean_deadline({"date": "", "time": "", "zone": "", "quote": q})["date"]
            self.assertEqual(got("Deadline to apply: Wednesday, October 7th at 11:59 PM"), "2026-10-07")
            self.assertEqual(got("Closes on 24th of January"), "2027-01-24")
            self.assertEqual(got("15 April 2027"), "2027-04-15")
            for q in ("1 March to 5 April", "31 February", "Closing soon", ""):
                self.assertEqual(got(q), "", q)

    def test_nonsense_is_not_a_date(self):
        for d in ("soon", "", None, "2027-02-30", 5):
            self.assertIsNone(elf.moment({"date": d}))

    def test_earlier_date_wins(self):
        item = {"facts": {"deadline": dl(LATER)}, "checks": {"deadline": {"status": "different", "page": dl(SOON)}}}
        self.assertEqual(elf.due(item).date().isoformat(), SOON)


class Addresses(unittest.TestCase):
    def test_private_addresses_are_refused(self):
        for ip in ("127.0.0.1", "10.0.0.5", "192.168.1.1", "169.254.169.254", "100.64.0.1", "::1", "fd00::1", "fdaa::3",
                   "::ffff:127.0.0.1", "0.0.0.0", "224.0.0.1", "2002:7f00:1::"):
            fam = [(0, 0, 0, "", (ip, 80))]
            with self.subTest(ip), mock.patch("socket.getaddrinfo", return_value=fam), self.assertRaises(FetchError):
                safefetch.public_address("evil.example", 80)

    def test_one_private_address_among_public_ones(self):
        both = [(0, 0, 0, "", ("93.184.215.14", 80)), (0, 0, 0, "", ("127.0.0.1", 80))]
        with mock.patch("socket.getaddrinfo", return_value=both), self.assertRaises(FetchError):
            safefetch.public_address("evil.example", 80)

    def test_odd_links(self):
        for u in ("file:///etc/passwd", "ftp://example.org", "http://user:pw@example.org", "http://example.org:8080", "javascript:alert(1)", "http://"):
            with self.subTest(u), self.assertRaises(FetchError):
                safefetch.fetch(u)

    def test_redirect_to_private_is_refused(self):
        class Conn:
            def __init__(self, parts): self.parts = parts
            def request(self, *a, **k): pass
            def close(self): pass
            def getresponse(self):
                r = mock.Mock(status=302); r.getheader = lambda n: "http://sprite.internal/v1/gateway/list"; return r
        opened = []

        def connect(parts, seconds):
            opened.append(parts.hostname)
            if parts.hostname == "sprite.internal":
                raise FetchError("private")
            return Conn(parts)
        with mock.patch.object(safefetch, "_connect", connect), self.assertRaises(FetchError):
            safefetch.fetch("http://example.org")
        self.assertEqual(opened, ["example.org", "sprite.internal"])

    def test_text_and_links(self):
        text, links = safefetch.page_text("https://a.org/x", b"<p>Apply by <b>5 May</b></p><script>bad()</script><a href='/how'>How to apply</a>")
        self.assertEqual(text, "Apply by 5 May\nHow to apply")
        self.assertEqual(links, [("How to apply", "https://a.org/how")])


class Work(unittest.TestCase):
    def setUp(self):
        with elf.db() as con:
            con.executescript("delete from items; delete from briefs; delete from calls;")

    def run_flyer(self, first, *checks, pages):
        with mock.patch.object(elf, "ask", side_effect=[first, *checks]), mock.patch.object(elf, "open_page", side_effect=pages):
            return elf.add_file("image/jpeg", b"x")

    def status(self, item, f="deadline"):
        return item["checks"][f]["status"]

    def test_confirmed(self):
        i = self.run_flyer(read(), check(deadline=dl(SOON, q="Closes on the tenth")), pages=[page("Closes on the tenth!")("https://example.org/cup")])
        self.assertEqual(self.status(i), "confirmed")

    def test_different(self):
        i = self.run_flyer(read(), check(deadline=dl(LATER, q="Closes on the twelfth")), pages=[page("Closes on the twelfth")("https://example.org/cup")])
        self.assertEqual(self.status(i), "different")

    def test_invented_quote_is_thrown_away(self):
        i = self.run_flyer(read(), check(deadline=dl(SOON, q="Closes tomorrow"), who={"status": "same", "page_says": "x", "quote": "open to all"}),
                           pages=[page("Nothing about dates here at all")("https://example.org/cup")])
        self.assertEqual((self.status(i), self.status(i, "who")), ("not_found", "not_found"))

    def test_follows_a_link_on_the_same_site_only(self):
        links = [("Other", "https://elsewhere.net/rules"), ("Rules", "https://example.org/rules")]
        i = self.run_flyer(read(), check(follow=0), check(deadline=dl(SOON, q="Closes on the tenth")),
                           pages=[page("Welcome", links)("https://example.org/cup"), page("Closes on the tenth")("https://example.org/rules")])
        self.assertEqual(i["trail"], ["https://example.org/cup", "https://example.org/rules"])
        self.assertEqual(self.status(i), "confirmed")

    def test_date_pages_come_first_in_the_menu(self):
        links = [(f"News {n}", f"https://example.org/n{n}") for n in range(80)] + [("Important dates", "https://example.org/dates")]
        i = self.run_flyer(read(), check(follow=0), check(deadline=dl(SOON, q="Closes on the tenth")),
                           pages=[page("Welcome", links)("https://example.org/cup"), page("Closes on the tenth")("https://example.org/dates")])
        self.assertEqual(i["trail"][1], "https://example.org/dates")

    def test_a_blank_on_the_flyer_is_not_a_disagreement(self):
        i = self.run_flyer(read(cost=""), check(deadline=dl(SOON, q="Closes on the tenth"), cost={"status": "different", "page_says": "Free", "quote": "Free to enter"}),
                           pages=[page("Closes on the tenth. Free to enter")("https://example.org/cup")])
        self.assertEqual(self.status(i, "cost"), "read")

    def test_a_date_only_the_page_gives_is_used(self):
        i = self.run_flyer(read(deadline=dl("", q="")), check(deadline=dl(SOON, q="Closes on the tenth")),
                           pages=[page("Closes on the tenth")("https://example.org/cup")])
        self.assertEqual((self.status(i), elf.due(i).date().isoformat()), ("read", SOON))

    def test_page_down(self):
        i = self.run_flyer(read(), pages=FetchError("The page could not be opened."))
        self.assertEqual((i["checks"], i["problem"]), ({}, "The page could not be opened."))
        self.assertIsNotNone(elf.due(i))

    def test_link_on_its_own_is_never_called_confirmed(self):
        p = page("Closes on the tenth")("https://example.org/cup")
        with mock.patch.object(elf, "ask", side_effect=[read(deadline=dl(SOON, q="Closes on the tenth")), check(deadline=dl(SOON, q="Closes on the tenth"))]), \
                mock.patch.object(elf, "open_page", return_value=p):
            i = elf.add_link("example.org/cup")
            self.assertEqual(self.status(i), "read")
            elf.morning()
        self.assertEqual(self.status(elf.items()[0]), "read")

    def test_morning_reports_a_moved_date(self):
        self.run_flyer(read(), check(deadline=dl(SOON, q="Closes on the tenth")), pages=[page("Closes on the tenth")("https://example.org/cup")])
        early = (elf.now() + timedelta(days=2)).date().isoformat()
        with mock.patch.object(elf, "ask", return_value=check(deadline=dl(early, q="Now closes early"))), \
                mock.patch.object(elf, "open_page", side_effect=page("Now closes early")):
            b = elf.morning()
        self.assertEqual(len(b["changes"]), 1)
        self.assertEqual(len(b["naughty"]), 1)

    def test_outage_keeps_yesterdays_answer(self):
        self.run_flyer(read(), check(deadline=dl(SOON, q="Closes on the tenth")), pages=[page("Closes on the tenth")("https://example.org/cup")])
        with mock.patch.object(elf, "open_page", side_effect=FetchError("down")):
            b = elf.morning()
        self.assertEqual((b["changes"], self.status(elf.items()[0])), ([], "confirmed"))

    def test_daily_limit(self):
        with mock.patch.object(elf, "DAILY_CALLS", 1):
            elf.count_call()
            with self.assertRaises(elf.ElfError):
                elf.count_call()

    def test_calendar(self):
        ics = elf.calendar({"id": 1, "name": "A, b; c\r\nATTENDEE:x " + "é" * 60, "facts": {"deadline": dl(SOON)}, "official_url": "https://e.org"})
        self.assertNotIn(b"\r\nATTENDEE", ics)
        self.assertTrue(all(len(x) <= 75 for x in ics.split(b"\r\n")))
        ics.replace(b"\r\n ", b"").decode()


class Model(unittest.TestCase):
    def test_request_carries_no_key_and_tries_the_next_model(self):
        seen = {}

        class Fake(BaseHTTPRequestHandler):
            def log_message(self, *a): pass
            def do_POST(self):
                seen.setdefault("paths", []).append(self.path)
                seen.update( headers={k.lower() for k in self.headers}, body=json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
                out = json.dumps({"candidates": [{"content": {"parts": [{"thought": True, "text": "hm"}, {"text": "{\"a\": 1}"}]}}]}).encode()
                self.send_response(503 if len(seen["paths"]) == 1 else 200)  # the first model is busy
                self.send_header("Content-Length", str(len(out))); self.end_headers(); self.wfile.write(out)
        s = ThreadingHTTPServer(("127.0.0.1", 0), Fake); threading.Thread(target=s.serve_forever, daemon=True).start()
        with mock.patch.dict(os.environ, ELF_GATEWAY=f"http://127.0.0.1:{s.server_port}/gw"):
            self.assertEqual(elf.ask([elf.text_part("hi")], elf.READ), {"a": 1})
        s.shutdown(); s.server_close()
        self.assertEqual(seen["paths"], [f"/gw/v1beta/models/{m}:generateContent" for m in elf.MODELS[:2]])
        self.assertFalse(seen["headers"] & {"authorization", "x-goog-api-key"})
        self.assertIs(seen["body"]["store"], False)


class Web(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.s = ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
        threading.Thread(target=cls.s.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.s.shutdown(); cls.s.server_close()

    def call(self, path, body=None, **headers):
        req = urllib.request.Request(f"http://127.0.0.1:{self.s.server_port}{path}", None if body is None else json.dumps(body).encode(),
                                     {k.replace("_", "-"): v for k, v in headers.items()})
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                return r.status, r.read(), r.headers
        except urllib.error.HTTPError as e:
            with e:
                return e.code, e.read(), e.headers

    def test_strangers_see_samples_only(self):
        elf.save({"name": "PRIVATE THING", "source": "flyer", "official_url": "", "facts": {"deadline": dl(SOON), "who": "", "cost": ""}, "checks": {}})
        code, body, _ = self.call("/api/list")
        self.assertEqual(code, 200)
        self.assertNotIn(b"PRIVATE", body)
        self.assertEqual(self.call("/calendar/1.ics")[0], 404)
        for p in ("/api/add", "/api/delete", "/api/morning"):
            self.assertEqual(self.call(p, {}, X_Elf="1")[0], 401)

    def test_login_and_other_sites(self):
        app.FAILS.clear()
        self.assertEqual(self.call("/api/login", {"passcode": "wrong"}, X_Elf="1")[0], 401)
        self.assertEqual(self.call("/api/login", {"passcode": app.passcode()})[0], 403)
        code, _, h = self.call("/api/login", {"passcode": app.passcode()}, X_Elf="1")
        self.assertEqual(code, 200)
        cookie = h["Set-Cookie"].split(";")[0]
        self.assertTrue(json.loads(self.call("/api/list", Cookie=cookie)[1])["owner"])
        self.assertEqual(self.call("/api/delete", {"id": 1}, Cookie=cookie)[0], 403)
        self.assertEqual(self.call("/api/add", {"data": "%%%", "kind": "image/png"}, Cookie=cookie, X_Elf="1")[0], 400)

    def test_too_many_guesses(self):
        app.FAILS.clear()
        codes = [self.call("/api/login", {"passcode": "x"}, X_Elf="1")[0] for _ in range(11)]
        app.FAILS.clear()
        self.assertEqual(codes[-1], 429)

    def test_files_outside_the_page_are_not_served(self):
        for p in ("/../elf.py", "/data/passcode.txt", "/static/../app.py", "/elf.db"):
            self.assertEqual(self.call(p)[0], 404)


if __name__ == "__main__":
    unittest.main()
