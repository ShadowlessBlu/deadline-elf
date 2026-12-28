"""Open web pages that strangers chose, without letting them reach private machines."""
import http.client
import ipaddress
import re
import socket
import ssl
import time
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit

MAX_BYTES = 6_000_000
MAX_SECONDS = 25
MAX_REDIRECTS = 4
AGENT = "DeadlineElf/1.0 (personal deadline checker)"


class FetchError(Exception):
    """The page could not be opened. The message is safe to show."""


def tidy_url(url):
    url = (url or "").strip()
    if url and not re.match(r"^[a-z][a-z0-9+.-]*:", url, re.I):
        url = "https://" + url
    return url


def public_address(host, port):
    """One address for host, only if every address it has is on the public internet."""
    try:
        found = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except (OSError, UnicodeError):
        raise FetchError("That site could not be found.")
    addresses = [ipaddress.ip_address(f[4][0].split("%")[0]) for f in found]
    for a in addresses:
        inner = getattr(a, "ipv4_mapped", None) or getattr(a, "sixtofour", None) or a
        if not a.is_global or not inner.is_global or a.is_multicast:
            raise FetchError("That link points to a private address, so it was not opened.")
    if not addresses:
        raise FetchError("That site could not be found.")
    # IPv4 first: it works in more places.
    return str(sorted(addresses, key=lambda a: a.version)[0])


def _connect(parts, seconds):
    if parts.scheme not in ("http", "https"):
        raise FetchError("Only http and https links can be opened.")
    if parts.username or parts.password or not parts.hostname:
        raise FetchError("That link is not a normal web address.")
    try:
        port = parts.port or (443 if parts.scheme == "https" else 80)
    except ValueError:
        raise FetchError("That link is not a normal web address.")
    if port not in (80, 443):
        raise FetchError("Only normal web ports can be opened.")
    # Connect to the address that was checked, so the name cannot change in between.
    sock = socket.create_connection((public_address(parts.hostname, port), port), timeout=seconds)
    if parts.scheme == "https":
        sock = ssl.create_default_context().wrap_socket(sock, server_hostname=parts.hostname)
    conn = http.client.HTTPConnection(parts.hostname, port, timeout=seconds)
    conn.sock = sock
    conn.default_port = port  # otherwise it asks for "site:443", which some sites answer with endless redirects
    return conn


def fetch(url):
    """Returns (final_url, content_type, bytes)."""
    url = tidy_url(url)
    end = time.monotonic() + MAX_SECONDS
    for _ in range(MAX_REDIRECTS + 1):
        parts = urlsplit(url)
        conn = None
        try:
            conn = _connect(parts, 10)
            path = (parts.path or "/") + ("?" + parts.query if parts.query else "")
            conn.request("GET", path.replace(" ", "%20"), headers={
                "User-Agent": AGENT, "Accept": "text/html,application/pdf,text/plain;q=0.9,*/*;q=0.1",
                "Accept-Encoding": "identity"})
            res = conn.getresponse()
            if res.status in (301, 302, 303, 307, 308) and res.getheader("Location"):
                url = urljoin(url, res.getheader("Location"))
                continue
            if res.status in (401, 403, 429):
                raise FetchError("That site does not let programs open its pages. Add a screenshot of it instead.")
            if res.status != 200:
                raise FetchError(f"The page answered with error {res.status}.")
            body = b""
            while chunk := res.read1(65536):
                body += chunk
                if len(body) > MAX_BYTES:
                    raise FetchError("The page is too big.")
                if time.monotonic() > end:
                    raise FetchError("The page took too long.")
            return url, (res.getheader("Content-Type") or "").lower(), body
        except (OSError, http.client.HTTPException, UnicodeError, ValueError):
            raise FetchError("The page could not be opened.")
        finally:
            if conn:
                conn.close()
    raise FetchError("The link redirects too many times.")


class _Text(HTMLParser):
    SKIP = {"script", "style", "noscript", "svg", "template"}
    BREAK = {"p", "div", "li", "tr", "br", "h1", "h2", "h3", "h4", "section", "td", "th"}

    def __init__(self, base):
        super().__init__(convert_charrefs=True)
        self.base, self.out, self.links, self.skip, self.link = base, [], [], 0, None

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self.skip += 1
        elif tag in self.BREAK:
            self.out.append("\n")
        elif tag == "a":
            self.link = [dict(attrs).get("href") or "", ""]

    def handle_endtag(self, tag):
        if tag in self.SKIP:
            self.skip = max(0, self.skip - 1)
        elif tag in self.BREAK:
            self.out.append("\n")
        elif tag == "a" and self.link:
            href, words = self.link
            self.link = None
            try:
                full = urljoin(self.base, href).split("#")[0]
            except ValueError:
                return
            if full.startswith(("http://", "https://")) and words.strip():
                self.links.append((" ".join(words.split())[:90], full))

    def handle_data(self, data):
        if not self.skip:
            self.out.append(data)
            if self.link:
                self.link[1] += data


def page_text(base, body, content_type=""):
    """Returns (text, links) for a web page."""
    m = re.search(r"charset=([\w-]+)", content_type)
    try:
        html = body.decode(m.group(1) if m else "utf-8", "replace")
    except LookupError:
        html = body.decode("utf-8", "replace")
    if "text/plain" in content_type:
        return html, []
    p = _Text(base)
    p.feed(html)
    lines = (" ".join(x.split()) for x in "".join(p.out).split("\n"))
    seen, links = set(), []
    for words, link in p.links:
        if link not in seen and link != base:
            seen.add(link)
            links.append((words, link))
    return "\n".join(x for x in lines if x), links
