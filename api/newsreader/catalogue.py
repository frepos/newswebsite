"""Write side of the catalogue: outlets, ingest, grouping into stories."""
import hashlib, time
from collections import Counter
from urllib.parse import urlsplit
from . import config, db, publisher
from .adapters import net
from .cluster import cluster
from .desks import classify
from .provenance import repeats
from .textproc import norm_name

def slug(name): return norm_name(name) or hashlib.sha1(name.encode()).hexdigest()[:8]
def canon(name): return config.ALIASES.get(name.strip(), name.strip())

def sync_outlets(con, *, commit=True):
    """Make sure configured outlets exist. Safe to call on every start."""
    for i, s in enumerate(config.MY_SOURCES):
        con.execute("INSERT INTO outlet(id,name,domain,tier,paywall,is_default,ord) VALUES(?,?,?,?,?,1,?) "
                    "ON CONFLICT(id) DO UPDATE SET name=excluded.name, domain=excluded.domain, paywall=excluded.paywall, is_default=1, ord=excluded.ord",
                    (slug(s["name"]), s["name"], s.get("domain"), config.KNOWN_TIER.get(s["name"], "major"), int(bool(s.get("paywall"))), i))
    for s in config.SOURCES:
        if s["kind"] == "gnews": continue
        con.execute("INSERT OR IGNORE INTO outlet(id,name,tier) VALUES(?,?,?)", (slug(s["name"]), s["name"], s["tier"]))
    for name, tier in config.REG.get("known_outlets", {}).items():
        con.execute("INSERT OR IGNORE INTO outlet(id,name,tier) VALUES(?,?,?)", (slug(name), name, tier))
    if commit: con.commit()

def outlet_id(con, name, tier=None):
    name = canon(name); oid = slug(name)
    con.execute("INSERT OR IGNORE INTO outlet(id,name,tier) VALUES(?,?,?)", (oid, name, tier or config.KNOWN_TIER.get(name, "regional")))
    return oid

def _find_report(con, url, oid, title, published, direct):
    row = con.execute(
        "SELECT a.*, p.url publisher_url FROM article a LEFT JOIN article_publisher p ON p.article_id=a.id "
        "WHERE a.url=? OR a.id=(SELECT article_id FROM article_link WHERE url=?)",
        (url, net.norm_url(url)),
    ).fetchone()
    if row:
        return row
    matches = []
    distinct_publisher_link = False
    for row in con.execute(
        "SELECT a.*, p.url publisher_url FROM article a LEFT JOIN article_publisher p ON p.article_id=a.id "
        "WHERE a.outlet_id=? AND a.published BETWEEN ? AND ?",
        (oid, published - 2 * 86400, published + 2 * 86400),
    ):
        if publisher.headline(row["title"]) != title:
            continue
        old_link = row["publisher_url"] or row["url"]
        old_direct = urlsplit(old_link).hostname not in publisher.REDIRECTORS
        if net.norm_url(old_link) == net.norm_url(url):
            return row
        if direct and old_direct:
            distinct_publisher_link = True
        else:
            matches.append(row)
    return matches[0] if len(matches) == 1 and not distinct_publisher_link else None


def _classify_report(title, snippet, hint):
    classification = classify(title + " " + title + " " + snippet, [hint] if hint else [])[0]
    return config.DESK_TO_CAT.get(classification, "world"), int(bool(config.LENS_RX.search(title + " " + snippet)))


def ingest(con, items, now=None, *, commit=True, stats=None):
    """Merge captured report metadata without changing IDs or arrival times."""
    now, new = now or time.time(), 0
    invalid = matched = 0
    changed = False
    affected = set()
    for item in items:
        if not item.get("pub") or not item.get("outlet"):
            invalid += 1
            continue
        url, title = item["url"], item["title"]
        try:
            parsed = urlsplit(url)
            host = parsed.hostname
        except ValueError:
            invalid += 1
            continue
        if not host or parsed.scheme not in ('http', 'https'):
            invalid += 1
            continue
        oid = outlet_id(con, item["outlet"], item.get("tier"))
        domain = con.execute("SELECT domain FROM outlet WHERE id=?", (oid,)).fetchone()[0]
        direct = host not in publisher.REDIRECTORS and publisher.publisher_url(url, domain or host)
        key = publisher.headline(title)
        if not key:
            invalid += 1
            continue
        row = _find_report(con, url, oid, key, item["pub"], direct)
        snippet, image = item.get("snippet") or "", item.get("image")
        if row:
            matched += 1
            aid = row["id"]
            improved = snippet if len(snippet) > len(row["snippet"]) else row["snippet"]
            picture = row["image"] or image
            if improved != row["snippet"] or picture != row["image"]:
                desk, lens = _classify_report(row["title"], improved, item.get("hint"))
                con.execute("UPDATE article SET snippet=?, image=?, desk=?, lens=? WHERE id=?",
                            (improved, picture, desk, lens, aid))
                changed = True
                affected.add(row['story_id'])
        else:
            aid = hashlib.sha1(url.encode()).hexdigest()[:12]
            sid = hashlib.sha1(url.encode()).hexdigest()[:10]
            desk, lens = _classify_report(title, snippet, item.get("hint"))
            cur = con.execute(
                "INSERT OR IGNORE INTO article(id,url,outlet_id,title,snippet,published,first_seen,image,story_id,lens,desk,tkey) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                (aid, url, oid, title, snippet, item["pub"], now, image, sid, lens, desk, f"{oid}|{key}"),
            )
            if not cur.rowcount:
                matched += 1
                continue
            new += 1
            con.execute(
                "INSERT OR IGNORE INTO story(id,title,category,first_pub,last_pub,n_art,n_src,image,blurb,lens,updated) "
                "VALUES(?,?,?,?,?,1,1,?,?,?,?)",
                (sid, title, desk, item["pub"], item["pub"], image, snippet[:220], lens, now),
            )
        con.execute("INSERT OR IGNORE INTO article_link(url,article_id) VALUES(?,?)", (net.norm_url(url), aid))
        if direct:
            link = con.execute("INSERT OR IGNORE INTO article_publisher(article_id,url) VALUES(?,?)", (aid, url))
            if link.rowcount and row:
                changed = True
                con.execute("UPDATE enrichment_job SET state='queued',due=?,attempts=0 WHERE article_id=? AND state IN ('failed','done')",
                            (now, aid))
    if new:
        con.execute("UPDATE news_revision SET arrival=MAX(arrival,?) WHERE id=1", (now,))
    if changed:
        db.touch_content(con)
    if commit:
        for sid in affected:
            _refresh_story(con, sid, now)
        con.commit()
    if stats is not None:
        stats.update(invalid=invalid, matched=matched)
    return new


def _refresh_story(con, sid, now):
    rows = con.execute("SELECT a.*, o.name oname, o.tier FROM article a JOIN outlet o ON o.id=a.outlet_id WHERE a.story_id=? ORDER BY a.published", (sid,)).fetchall()
    if not rows:
        con.execute("DELETE FROM story WHERE id=?", (sid,)); return
    w = config.TIERS
    lead = max(rows, key=lambda r: (w.get(r["tier"], 1) + (.5 if r["image"] else 0), r["published"]))
    img = next((r["image"] for r in sorted(rows, key=lambda r: -w.get(r["tier"], 1)) if r["image"]), None)
    snip = next((r["snippet"] for r in [lead] + list(rows) if r["snippet"]), "")
    members = [dict(src=r["oname"], title=r["title"], summ=r["snippet"]) for r in rows]
    _, _, indep = repeats(members)
    cat = Counter(r["desk"] for r in rows).most_common(1)[0][0]
    con.execute("INSERT INTO story(id,title,category,first_pub,last_pub,n_art,n_src,indep,image,blurb,lens,updated) VALUES(?,?,?,?,?,?,?,?,?,?,?,?) "
                "ON CONFLICT(id) DO UPDATE SET title=excluded.title,category=excluded.category,first_pub=excluded.first_pub,last_pub=excluded.last_pub,"
                "n_art=excluded.n_art,n_src=excluded.n_src,indep=excluded.indep,image=excluded.image,blurb=excluded.blurb,lens=excluded.lens,updated=excluded.updated",
                (sid, lead["title"], cat, rows[0]["published"], rows[-1]["published"], len(rows), len({r["outlet_id"] for r in rows}), indep,
                 img, snip[:220], int(any(r["lens"] for r in rows)), now))

def publish(con, now=None, *, commit=True, on_phase=None):
    """Group recent articles into stories (ids stay stable across runs). Returns (articles, groups, multi_outlet)."""
    now = now or time.time()
    rows = con.execute("SELECT a.*, o.name oname, o.tier FROM article a JOIN outlet o ON o.id=a.outlet_id WHERE a.published>=? ORDER BY a.published",
                       (now - config.WINDOW_H * 3600,)).fetchall()
    arts = [dict(id=r["id"], title=r["title"], summ=r["snippet"], pub=r["published"], src=r["oname"], tier=r["tier"], url=r["url"], sid=r["story_id"]) for r in rows]
    if on_phase is not None:
        on_phase("group", previous_metrics={"candidates": len(arts)})
    groups = cluster(arts) if arts else []
    if on_phase is not None:
        on_phase("update", previous_metrics={"groups": len(groups)})
    claimed, touched, assign = set(), set(), []
    for g in sorted(groups, key=lambda g: -len(g)):
        votes = Counter(arts[i]["sid"] for i in g)
        sid = next((k for k, _ in votes.most_common() if k not in claimed), None)
        if sid is None: sid = hashlib.sha1(arts[min(g, key=lambda i: arts[i]["pub"])]["url"].encode()).hexdigest()[:10] + "x"
        claimed.add(sid); touched.add(sid)
        for i in g:
            if arts[i]["sid"] != sid: touched.add(arts[i]["sid"]); assign.append((sid, arts[i]["id"]))
    con.executemany("UPDATE article SET story_id=? WHERE id=?", assign)
    for sid in touched: _refresh_story(con, sid, now)
    if commit: con.commit()
    multi = sum(1 for g in groups if len({arts[i]["src"] for i in g}) >= 2)
    return len(arts), len(groups), multi

def save_trends(con, terms, now=None, *, commit=True):
    now = now or time.time()
    con.execute("DELETE FROM trend")
    con.executemany("INSERT OR REPLACE INTO trend(term,traffic,market,seen) VALUES(?,?,?,?)", [(t, tr, g, now) for t, tr, g in terms.values()])
    if commit: con.commit()
