"""Read a public publisher article on demand, retaining its public preview."""
import json
import re
import time
from collections import defaultdict
from urllib.error import HTTPError
from urllib.parse import urlsplit

from lxml import etree, html
import trafilatura

from . import catalogue, config, pictures, publisher
from .adapters import net

_BLOCKED = re.compile(
    r"(subscribe|sign in|log in|register)\s+to\s+(continue reading|read (?:the rest|the full article))"
    r"|(?:this article|this content)\s+is\s+(?:for subscribers|subscriber.only)",
    re.I,
)
_ARTICLE_TYPES = {"Article", "NewsArticle", "BlogPosting", "ReportageNewsArticle", "AnalysisNewsArticle",
                  "OpinionNewsArticle", "LiveBlogPosting"}


def paragraphs(text):
    return [line.strip() for line in text.splitlines() if line.strip()]


def _domain(art):
    if art.get("outlet_domain"):
        return art["outlet_domain"]
    outlet = catalogue.slug(art["outlet"])
    for site in config.REG.get("picture_sources", ()):
        if any(catalogue.slug(name) == outlet for name in (site["name"], *site.get("aliases", ()))):
            return site["domain"]
    return None


def _publisher_match(art, candidates, domain, *, max_age=2 * 86400):
    index = defaultdict(list)
    for candidate in candidates:
        url = candidate["url"]
        try:
            host = urlsplit(url).hostname
        except ValueError:
            continue
        if host and host not in publisher.REDIRECTORS:
            publisher.index_publisher(index, art["outlet_id"], domain or host, candidate)
    return publisher.match_publisher(art, index, max_age=max_age)


def _search_matches(art, candidates, domain):
    return [item for item in candidates
            if catalogue.slug(catalogue.canon(item["outlet"])) == art["outlet_id"]
            or (domain and publisher.publisher_url(item["url"], domain))]


def preview_image(art, candidates):
    domain = _domain(art)
    candidates = _search_matches(art, candidates, domain)
    match, ambiguous = _publisher_match(art, candidates, domain)
    if not match and not ambiguous and domain and len(publisher.headline(art["title"]).split()) >= 8:
        # A feed may resurface an older article. This wider window applies to its photo only.
        match, _ = _publisher_match(art, candidates, domain, max_age=7 * 86400)
    image = match["image"] if match else None
    return image if pictures.good_url(image) else None


def _resolve(con, art, deadline):
    saved = con.execute("SELECT url FROM article_publisher WHERE article_id=?", (art["id"],)).fetchone()
    if saved:
        return {"url": saved["url"], "snippet": art["snippet"], "image": art["image"]}
    original = art["url"]
    host = urlsplit(original).hostname
    if host not in publisher.REDIRECTORS:
        return {"url": original, "snippet": art["snippet"], "image": art["image"]}

    domain = _domain(art)
    rows = con.execute(
        "SELECT url, title, published AS pub, snippet, image FROM article "
        "WHERE outlet_id=? AND published BETWEEN ? AND ?",
        (art["outlet_id"], art["published"] - 2 * 86400, art["published"] + 2 * 86400),
    )
    match, ambiguous = _publisher_match(art, rows, domain)
    if match or ambiguous:
        return match

    remaining = deadline - time.monotonic()
    if remaining <= 0:
        return None
    headline = art["title"].replace('"', '')[:180]
    restriction = f"site:{domain}" if domain else art["outlet"]
    candidates = net.fetch_search("b", f'{restriction} "{headline}"', timeout=min(3, remaining))
    match, _ = _publisher_match(art, _search_matches(art, candidates, domain), domain)
    if match:
        return match
    image = preview_image(art, candidates)
    return {"url": None, "image": image} if image else None


def _article_nodes(data):
    if isinstance(data, list):
        for item in data:
            yield from _article_nodes(item)
    elif isinstance(data, dict):
        kinds = data.get("@type", [])
        kinds = [kinds] if isinstance(kinds, str) else kinds
        if isinstance(kinds, list) and any(isinstance(kind, str) and kind.rsplit("/", 1)[-1] in _ARTICLE_TYPES for kind in kinds):
            yield data
        for key in ("@graph", "mainEntity", "mainEntityOfPage"):
            yield from _article_nodes(data.get(key))


def _metadata(document):
    meta = {}
    for tag in document.xpath("//head/meta[@content]"):
        key = tag.get("property") or tag.get("name") or tag.get("itemprop")
        if key:
            meta.setdefault(key.casefold(), tag.get("content", "").strip())
    nodes = []
    for script in document.xpath('//script[@type="application/ld+json"]/text()'):
        try:
            nodes.extend(_article_nodes(json.loads(script)))
        except (ValueError, RecursionError):
            continue
    return meta, nodes


def _access(value):
    if value is True or (isinstance(value, str) and value.casefold() == "true"):
        return True
    if value is False or (isinstance(value, str) and value.casefold() == "false"):
        return False
    return None


def _restricted(document, meta, nodes, known_paywall):
    access = [_access(meta.get(key)) for key in ("isaccessibleforfree", "article:isaccessibleforfree")]
    for node in nodes:
        access.append(_access(node.get("isAccessibleForFree")))
        parts = node.get("hasPart")
        for part in parts if isinstance(parts, list) else [parts]:
            if isinstance(part, dict):
                access.append(_access(part.get("isAccessibleForFree")))
    return (False in access or (known_paywall and True not in access)
            or bool(_BLOCKED.search(" ".join(document.xpath("//title/text() | //body//text()[not(ancestor::script or ancestor::style)]")))))


def _byline(meta, nodes):
    if meta.get("author"):
        return meta["author"][:240]
    for node in nodes:
        authors = node.get("author")
        if not isinstance(authors, list):
            authors = [authors]
        names = [author.get("name") if isinstance(author, dict) else author for author in authors]
        names = [name.strip() for name in names if isinstance(name, str) and name.strip()]
        if names:
            return ", ".join(names)[:240]
    return None


def _body(document, page, titles):
    text = trafilatura.extract(page, include_comments=False, include_tables=False) or ""
    lines = paragraphs(text)
    if lines and publisher.headline(lines[0]) in titles:
        lines.pop(0)
    if lines:
        return lines
    return [" ".join(p.text_content().split()) for p in document.xpath(
        "//p[ancestor::article or ancestor::*[@itemprop='articleBody']]"
        "[not(ancestor::nav or ancestor::footer or ancestor::aside or ancestor::header)]"
    ) if p.text_content().strip()]


def cached(con, art):
    row = con.execute(
        "SELECT t.body, m.details FROM article_text t LEFT JOIN article_reader_meta m USING (article_id) "
        "WHERE t.article_id=?", (art["id"],),
    ).fetchone()
    if row:
        details = json.loads(row["details"]) if row["details"] else {}
        explicitly_public = details.pop("explicitly_public", False)
        if ((not art["paywall"] or explicitly_public) and (row["details"] or len(row["body"]) < 12000)
                and (lines := paragraphs(row["body"]))):
            return {"mode": "reader", "paragraphs": lines, **details}

def preview_for(art):
    return {"mode": "excerpt", "paragraphs": paragraphs(art["snippet"]),
            "reason": "restricted" if art["paywall"] else "unavailable"}


def get(con, art, *, capture=None, persist=True):
    """Return readable text or an attributed preview via the existing reader API."""
    stored = cached(con, art)
    if stored:
        return stored
    preview = preview_for(art)
    if config.OFFLINE:
        return preview

    deadline = time.monotonic() + min(8, config.HTTP_TIMEOUT)
    try:
        match = _resolve(con, art, deadline)
        if not match:
            return preview
        if pictures.good_url(match["image"]):
            try:
                preview["image"] = net.public_url(match["image"])
            except (OSError, ValueError):
                pass
        url = match["url"]
        if not url:
            return preview
        domain = _domain(art) or (urlsplit(url).hostname or "").removeprefix("www.")
        if not domain or not publisher.publisher_url(url, domain):
            return preview
    except (OSError, ValueError, SyntaxError):
        return preview

    preview["publisher_url"] = url
    if match["snippet"] and not preview["paragraphs"]:
        preview["paragraphs"] = paragraphs(match["snippet"])
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        return preview
    try:
        page, final_url = net.http_page(url, timeout=remaining,
                                        allow=lambda target: publisher.publisher_url(target, domain))
    except HTTPError as exc:
        if exc.code in (401, 403, 451):
            preview["reason"] = "restricted"
        if capture:
            capture(url, final_url=exc.url, outcome=f"http_{exc.code}")
        return preview
    except (OSError, ValueError, SyntaxError) as exc:
        if urlsplit(art["url"]).hostname in publisher.REDIRECTORS:
            preview.pop("publisher_url", None)
        if capture:
            capture(url, outcome="too_large" if isinstance(exc, net.PayloadTooLarge) else "failed",
                    size=getattr(exc, "size", None))
        return preview

    try:
        document = html.fromstring(page)
        meta, nodes = _metadata(document)
        page_titles = [meta.get("og:title"), *document.xpath("//h1//text()"),
                       *(node.get("headline") for node in nodes)]
        titles = {publisher.headline(title) for title in page_titles if isinstance(title, str) and title.strip()}
        expected = publisher.headline(art["title"])
        if urlsplit(art["url"]).hostname in publisher.REDIRECTORS and expected not in titles:
            preview.pop("publisher_url", None)
            if capture:
                capture(url, final_url=final_url, outcome="mismatched")
            return preview
        titles.add(expected)
        preview["publisher_url"] = final_url
        byline = _byline(meta, nodes)
        if byline:
            preview["byline"] = byline
        image = pictures.lead_picture(page, final_url)
        if image:
            try:
                preview["image"] = net.public_url(image)
            except (OSError, ValueError):
                pass
        description = meta.get("description") or meta.get("og:description") or meta.get("twitter:description")
        if not description:
            description = next((node["description"] for node in nodes if isinstance(node.get("description"), str)), "")
        if description and not preview["paragraphs"]:
            preview["paragraphs"] = paragraphs(description[:600])
        if _restricted(document, meta, nodes, art["paywall"]):
            if capture:
                capture(url, final_url=final_url, outcome="restricted", size=len(page))
            return {**preview, "reason": "restricted"}
        if capture:
            capture(url, final_url=final_url, media_type="text/html", body=page)
        lines = _body(document, page, titles)
        if not lines:
            return preview
    except (etree.Error, ValueError, TypeError):
        return preview

    details = {key: preview[key] for key in ("publisher_url", "byline", "image") if key in preview}
    result = {"mode": "reader", "paragraphs": lines, **details}
    if persist:
        with con:
            store(con, art, result)
    return result


def store(con, art, result):
    details = {key: result[key] for key in ("publisher_url", "byline", "image") if key in result}
    details["explicitly_public"] = bool(art["paywall"])
    con.execute("INSERT OR REPLACE INTO article_text(article_id,body,captured) VALUES(?,?,?)",
                (art["id"], "\n".join(result["paragraphs"]), time.time()))
    con.execute("INSERT OR REPLACE INTO article_reader_meta(article_id,details) VALUES(?,?)",
                (art["id"], json.dumps(details)))
