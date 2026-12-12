"""HTTP + feed parsing. Ported from the v1 adapters (stdlib only); public-network guard kept."""
import html, ipaddress, re, socket, time, urllib.request as ur
import xml.etree.ElementTree as ET
from contextlib import contextmanager
from contextvars import ContextVar
from urllib.error import HTTPError
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import urlsplit, urlunsplit, parse_qsl, urlencode, parse_qs, quote_plus
from .. import config

UA = {"User-Agent": "Mozilla/5.0 (compatible; NewsV3/0.1)"}
_TRACK = re.compile(r"(utm_|fbclid|gclid|oc$|ref|cmp|ocid|at_|xtor|cid$|mc_)")
MAX_BYTES = 8 * 1024 * 1024
IMG_RX = re.compile(r"<img[^>]+src=[\"']([^\"']+)", re.I)

def public_url(url):
    p = urlsplit(url)
    if p.scheme not in ("http", "https") or not p.hostname or p.username or p.password or any(c.isspace() for c in url):
        raise ValueError("A public HTTP(S) URL is required")
    addrs = socket.getaddrinfo(p.hostname, p.port or (443 if p.scheme == "https" else 80), type=socket.SOCK_STREAM)
    if not addrs or any(not ipaddress.ip_address(a[4][0]).is_global for a in addrs):
        raise ValueError("Local/private addresses are not allowed")
    return url

class _Redirect(ur.HTTPRedirectHandler):
    def __init__(self, allow=None):
        self.allow = allow

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if self.allow and not self.allow(newurl):
            raise ValueError("Redirect leaves the publisher domain")
        public_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)

class PayloadTooLarge(ValueError):
    def __init__(self, size):
        super().__init__("Response too large")
        self.size = size


_capture = ContextVar("news_capture", default=None)


@contextmanager
def capture_with(observer):
    token = _capture.set(observer)
    try:
        yield
    finally:
        _capture.reset(token)


def http_get(url, timeout=None):
    observer = _capture.get()
    kind = "search" if urlsplit(url).hostname in ("news.google.com", "www.bing.com", "bing.com") else "feed"
    try:
        body, final_url, media_type = _payload(url, MAX_BYTES, timeout)
    except (OSError, ValueError) as exc:
        if observer:
            outcome = "too_large" if isinstance(exc, PayloadTooLarge) else f"http_{exc.code}" if isinstance(exc, HTTPError) else "failed"
            observer(kind, url, None, None, None, outcome, getattr(exc, "size", None))
        raise
    if observer:
        looks_like_feed = "xml" in media_type or body.lstrip().startswith((b"<?xml", b"<rss", b"<feed", b"<rdf:"))
        observer(kind, url, body if looks_like_feed else None, final_url, media_type,
                 "captured" if looks_like_feed else "non_feed", len(body))
    return body


def http_page(url, timeout=None, *, allow=None):
    body, final_url, _ = _payload(url, MAX_BYTES, timeout, allow=allow)
    return body, final_url


def http_image(url, limit, timeout=None):
    data, final_url, media_type = _payload(url, limit, timeout)
    signatures = {
        "image/jpeg": data.startswith(b"\xff\xd8\xff"),
        "image/png": data.startswith(b"\x89PNG\r\n\x1a\n"),
        "image/gif": data.startswith((b"GIF87a", b"GIF89a")),
        "image/webp": data.startswith(b"RIFF") and data[8:12] == b"WEBP",
        "image/avif": data[4:12] in (b"ftypavif", b"ftypavis"),
    }
    if not signatures.get(media_type):
        media_type = next((mime for mime, valid in signatures.items() if valid), "")
    if not media_type:
        raise ValueError("Unsupported image")
    return data, final_url, media_type


def _payload(url, limit, timeout, *, allow=None):
    if allow and not allow(url):
        raise ValueError("URL is outside the publisher domain")
    public_url(url)
    with ur.build_opener(_Redirect(allow)).open(ur.Request(url, headers=UA), timeout=timeout or config.HTTP_TIMEOUT) as r:
        length = r.headers.get("Content-Length", "")
        if length.isdecimal() and int(length) > limit:
            raise PayloadTooLarge(int(length))
        body = r.read(limit + 1)
        if len(body) > limit:
            raise PayloadTooLarge(len(body))
        return body, r.geturl(), r.headers.get_content_type()


def http_head(url, limit=300_000, timeout=None):
    return http_page_head(url, limit, timeout)[0]

def http_page_head(url, limit=300_000, timeout=None, *, allow=None):
    """Read the start of a public page and return its final URL."""
    if allow and not allow(url):
        raise ValueError("URL is outside the publisher domain")
    public_url(url)
    with ur.build_opener(_Redirect(allow)).open(ur.Request(url, headers=UA), timeout=timeout or config.HTTP_TIMEOUT) as r:
        return r.read(limit), r.geturl()

def norm_url(u):
    p = urlsplit(u.strip())
    q = [(k, v) for k, v in parse_qsl(p.query) if not _TRACK.match(k.lower())]
    return urlunsplit(("https", p.netloc.lower().removeprefix("www."), p.path.rstrip("/") or "/", urlencode(q), ""))

def parse_date(s):
    """0 means 'no trustworthy date' — never 'published now'."""
    if not isinstance(s, str): return 0
    now = time.time()
    try:
        try: d = parsedate_to_datetime(s)
        except Exception: d = datetime.fromisoformat(s.strip().replace("Z", "+00:00"))
        if d.tzinfo is None: d = d.replace(tzinfo=timezone.utc)
        t = d.timestamp()
        return 0 if t <= 0 or t > now + 300 else int(min(t, now))
    except (ValueError, TypeError, OverflowError, OSError):
        return 0

def clean(s): return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s or ""))).strip()

def _image(el, raw):
    for c in el:
        k = c.tag.split("}")[-1].lower(); a = c.attrib
        if k == "image" and c.text:
            image = c.text.strip()
            try:
                p = urlsplit(image)
            except ValueError:
                continue
            if p.scheme in ("http", "https") and p.hostname and not p.username and not p.password:
                if p.hostname == "www.bing.com" and p.path == "/th":
                    return urlunsplit(p._replace(scheme="https"))
                return image
        if k == "thumbnail" and a.get("url"): return a["url"]
        if k == "content" and a.get("url") and (a.get("medium") == "image" or a.get("type", "").startswith("image")): return a["url"]
        if k == "enclosure" and a.get("type", "").startswith("image") and a.get("url"): return a["url"]
    m = IMG_RX.search(raw or "")
    return m.group(1) if m and m.group(1).startswith("http") else None

def parse_feed(payload, outlet_hint=None, per_item_outlet=False, unwrap=None):
    """-> [{url, outlet, title, snippet, pub, image}]. per_item_outlet: aggregator feeds name the outlet on each item."""
    root = ET.fromstring(payload)
    if root.tag.split("}")[-1].lower() not in ("rss", "feed", "rdf"): raise ValueError("Not a feed")
    out = []
    for el in root.iter():
        if el.tag.split("}")[-1] not in ("item", "entry"): continue
        d = {}
        for c in el:
            k = c.tag.split("}")[-1].lower()
            v = c.attrib.get("href") if k == "link" and c.attrib.get("href") else c.text
            if v and k not in d: d[k] = v
        title = clean(d.get("title")); link = (d.get("link") or d.get("guid") or "").strip()
        if not title or not link.startswith("http"): continue
        raw = d.get("description") or d.get("summary") or d.get("encoded") or d.get("content") or ""
        outlet, snippet = outlet_hint, clean(raw)[:600]
        if per_item_outlet:
            outlet = clean(d.get("source"))
            if not outlet: continue
            title = re.sub(r"\s+[-–]\s+[^-–]{2,60}$", "", title); snippet = ""
        if unwrap: link = unwrap(link)
        try: url = norm_url(link)
        except ValueError: continue
        out.append(dict(url=url, outlet=outlet, title=title, snippet=snippet,
                        pub=parse_date(d.get("pubdate") or d.get("published") or d.get("updated") or d.get("date") or ""),
                        image=(_image(el, "") if unwrap else None) if per_item_outlet else _image(el, raw)))
    return out

# ---- aggregator search routes (several independent paths, never just one) ----
def search_url_a(query, days=2): return f"https://news.google.com/rss/search?q={quote_plus(query)}+when:{days}d&hl=en-US&gl=US&ceid=US:en"
def search_url_b(query): return f"https://www.bing.com/news/search?q={quote_plus(query)}&format=rss"
def _unwrap_b(link):
    q = parse_qs(urlsplit(link).query); return q["url"][0] if q.get("url") else link

def parse_bing_feed(payload):
    return parse_feed(payload, per_item_outlet=True, unwrap=_unwrap_b)


def fetch_search(route, query, days=2, *, timeout=None):
    """route 'a' or 'b'. Returns items whose outlet is named per item."""
    if route == "a": return parse_feed(http_get(search_url_a(query, days)), per_item_outlet=True)
    return parse_bing_feed(http_get(search_url_b(query), timeout=timeout))

# ---- trends ----
NOISE = re.compile(r"\b(vs|v|time|score|scores|schedule|tonight|weather|lottery|results?|hints?|answers?|admit card|how to|near me|price|stream|today|lineup|odds|prediction|horoscope|wordle|quordle|connections|live|channel|trailer)\b", re.I)
_TURLS = ["https://trends.google.com/trending/rss?geo={g}", "https://trends.google.com/trends/trendingsearches/daily/rss?geo={g}"]

def _traffic(s):
    m = re.match(r"([\d.,]+)\s*([KkMm]?)", s or "")
    return float(m.group(1).replace(",", "")) * {"": 1, "k": 1e3, "m": 1e6}[m.group(2).lower()] if m else 0.0

def fetch_trends(markets):
    """-> ({term_lower: (term, traffic, market)}, errors). Keeps terms that look like news."""
    cand, errors = {}, []
    for g in markets:
        got = False
        for tpl in _TURLS:
            try: root = ET.fromstring(http_get(tpl.format(g=g)))
            except Exception as e: err = f"{g}:{type(e).__name__}"; continue
            for it in root.iter("item"):
                term = clean(it.findtext("title")); tr = max([_traffic(c.text) for c in it if c.tag.endswith("approx_traffic")] or [0])
                news = any(c.tag.endswith("news_item") for c in it)
                if term and cand.get(term.lower(), ("", -1, "", False))[1] < tr: cand[term.lower()] = (term, tr, g, news)
            got = True; break
        if not got: errors.append(err)
    has_news = any(v[3] for v in cand.values())
    out = {k: (t, tr, g) for k, (t, tr, g, n) in cand.items()
           if all(ord(ch) < 0x250 for ch in t) and not NOISE.search(t) and (tr == 0 or tr >= 2000) and (n or not has_news)}
    return out, errors
