"""Flat, snapshot-paginated report feeds. All data is owned by newsreader."""
import math
import time
from . import config, db, queries


def scope(con, uid, *, start=None, end=None, through=None, sources=None, topics=None, q="", now=None):
    now = time.time() if now is None else now
    end = min(now, end) if end is not None else now
    start = start if start is not None else end - 48 * 3600
    if start >= end:
        raise ValueError("invalid_date_range")
    through = min(db.watermark(con), through) if through is not None else db.watermark(con)
    valid = {row[0] for row in con.execute("SELECT id FROM outlet WHERE is_default=1")}
    ids = [s for s in (queries.my_source_ids(con, uid) if sources is None else sources) if s in valid]
    terms = ["a.lens=1", "a.published>=?", "a.published<=?", "a.first_seen<=?"]
    args = [start, end, through]
    if ids:
        terms.append(f"a.outlet_id IN ({queries._in(ids)})")
        args.extend(ids)
    else:
        terms.append("0")
    if topics:
        terms.append(f"a.desk IN ({queries._in(topics)})")
        args.extend(topics)
    if q.strip():
        match = queries._fts_query(q)
        if match:
            terms.append("a.rowid IN (SELECT rowid FROM article_fts WHERE article_fts MATCH ?)")
            args.append(match)
        else:
            terms.append("0")
    return " AND ".join(terms), args, dict(start=start, end=end, through=through, sources=ids, topics=topics or [], q=q)


def _rows(con, uid, where, args, *, order="newest", limit=40, offset=0, saved=False):
    direction = "ASC" if order == "oldest" else "DESC"
    join = " JOIN favorite f ON f.ref_id=a.id AND f.kind='article' AND f.user_id=?" if saved else ""
    params = [uid, *args] if saved else args
    base = f"FROM article a JOIN outlet o ON o.id=a.outlet_id{join} WHERE {where}"
    total = con.execute(f"SELECT COUNT(*) {base}", params).fetchone()[0]
    sorting = "f.saved DESC,a.id DESC" if saved else f"a.published {direction},a.id {direction}"
    rows = con.execute(f"SELECT a.id {base} ORDER BY {sorting} LIMIT ? OFFSET ?", [*params, limit, offset]).fetchall()
    items = []
    for row in rows:
        report = queries.article(con, uid, row["id"])
        report["category"] = con.execute("SELECT desk FROM article WHERE id=?", (row["id"],)).fetchone()[0]
        opened = con.execute("SELECT changed FROM report_open WHERE user_id=? AND article_id=?", (uid, row["id"])).fetchone()
        report["opened"] = bool(opened)
        items.append(report)
    return dict(items=items, total=total)


def reports(con, uid, *, limit=40, offset=0, after=None, **filters):
    where, args, resolved = scope(con, uid, **filters)
    if after is not None:
        where += " AND a.first_seen>?"
        args.append(after)
    return dict(**_rows(con, uid, where, args, limit=limit, offset=offset), **resolved,
                content_version=con.execute("SELECT content FROM news_revision WHERE id=1").fetchone()[0])


def related(con, uid, aid, *, order="newest", limit=40, offset=0, **filters):
    report = queries.article(con, uid, aid)
    if report is None:
        return None
    where, args, resolved = scope(con, uid, **filters)
    where += " AND a.story_id=?"
    args.append(report["story_id"])
    times = [r[0] for r in con.execute(f"SELECT a.published FROM article a WHERE {where}", args)] if report["story_id"] else []
    hours = (resolved["end"] - resolved["start"]) / 3600
    count = max(1, min(48, math.ceil(hours)))
    step = (resolved["end"] - resolved["start"]) / count
    buckets = [dict(start=resolved["start"] + i * step, end=resolved["start"] + (i + 1) * step, count=0) for i in range(count)]
    for published in times:
        index = min(count - 1, max(0, int((published - resolved["start"]) / step)))
        buckets[index]["count"] += 1
    return dict(**_rows(con, uid, where + " AND a.id<>?", [*args, aid], order=order, limit=limit, offset=offset),
                **resolved, buckets=buckets, coverage_total=len(times))


def saved(con, uid, *, limit=40, offset=0):
    return _rows(con, uid, "1", [], saved=True, limit=limit, offset=offset)
