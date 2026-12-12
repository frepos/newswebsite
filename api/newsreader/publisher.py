"""Shared checks for matching catalogue reports to publisher URLs."""
import re
from urllib.parse import urlsplit

from .adapters import net

REDIRECTORS = ("news.google.com", "www.bing.com", "bing.com")


def publisher_url(url, domain):
    try:
        p = urlsplit(url)
        host = p.hostname or ""
        return p.scheme in ("http", "https") and p.port in (None, 80, 443) and not p.username and not p.password and (
            host == domain or host.endswith("." + domain)
        )
    except ValueError:
        return False


def headline(title):
    return " ".join(re.findall(r"[^\W_]+", title.casefold()))


def index_publisher(index, oid, domain, item):
    if item["pub"] and publisher_url(item["url"], domain):
        index[oid, headline(item["title"])].append(item)


def match_publisher(row, index, *, max_age=2 * 86400):
    matches = {}
    for item in index.get((row["outlet_id"], headline(row["title"])), ()):
        if abs(item["pub"] - row["published"]) <= max_age:
            url = net.norm_url(item["url"])
            if url not in matches or (not matches[url]["image"] and item["image"]):
                matches[url] = item
    return next(iter(matches.values())) if len(matches) == 1 else None, len(matches) > 1
