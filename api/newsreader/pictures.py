"""Public publisher lead-image metadata, adapted for the independent reader."""
import html, re
from urllib.parse import urljoin, urlsplit


_META = re.compile(r"<meta\b[^>]*>", re.I)
_ATTR = re.compile(r"([a-zA-Z:_-]+)\s*=\s*(?:\"([^\"]*)\"|'([^']*)')")
_LINK = re.compile(r"<link\b[^>]*>", re.I)
_KEYS = ("og:image", "og:image:url", "og:image:secure_url", "twitter:image", "twitter:image:src")
# logos, icons, blank placeholders and generic share cards are not pictures of the story
_BAD = re.compile(r"(?<![a-z])(logos?|favicon|sprite|placeholder|avatar|spacer|pixel|icons?|blank|brand)(?![a-z])"
                  r"|default[-_ ]?(image|img|share|og|thumb|social)", re.I)
MIN_SIDE = 200          # px, when the page says how big the picture is


def _attrs(tag): return {m.group(1).lower(): html.unescape(m.group(2) if m.group(2) is not None else m.group(3)) for m in _ATTR.finditer(tag)}


def good_url(u):
    if not u or any(c.isspace() for c in u):
        return False
    try:
        p = urlsplit(u)
    except ValueError:
        return False
    path = p.path.lower()
    return (p.scheme in ("http", "https") and bool(p.hostname) and not p.username and not p.password
            and not path.endswith((".svg", ".ico")) and not _BAD.search(path + "?" + p.query))


def lead_picture(page, base):
    """The article's lead picture from its page head, or None. page: bytes/str of the start of the page."""
    text = page.decode("utf-8", "ignore") if isinstance(page, bytes) else page
    meta = {}
    for tag in _META.findall(text):
        a = _attrs(tag); k = (a.get("property") or a.get("name") or "").lower()
        if k and a.get("content") and k not in meta: meta[k] = a["content"].strip()
    try: w, h = int(meta.get("og:image:width", 0)), int(meta.get("og:image:height", 0))
    except ValueError: w = h = 0
    if (w and w < MIN_SIDE) or (h and h < MIN_SIDE): return None
    cands = [meta[k] for k in _KEYS if k in meta]
    for tag in _LINK.findall(text):
        a = _attrs(tag)
        if a.get("rel", "").lower() == "image_src" and a.get("href"): cands.append(a["href"])
    for c in cands:
        u = urljoin(base, c)
        if good_url(u): return u
    return None
