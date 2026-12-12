"""Independent report metadata and account preferences for اخبار ایران."""
import json, math, re, time
from . import config

def _in(ids): return ",".join("?" * len(ids))


def get_pref(con, uid, key, default=None):
    r = con.execute("SELECT value FROM pref WHERE user_id=? AND key=?", (uid, key)).fetchone()
    return json.loads(r["value"]) if r else default


def set_pref(con, uid, key, value):
    con.execute("INSERT INTO pref(user_id,key,value) VALUES(?,?,?) ON CONFLICT(user_id,key) DO UPDATE SET value=excluded.value", (uid, key, json.dumps(value)))
    con.commit()


def my_source_ids(con, uid):
    saved = get_pref(con, uid, "my_sources")
    if saved is not None: return saved
    return [r["id"] for r in con.execute("SELECT id FROM outlet WHERE is_default=1 ORDER BY ord")]


def outlets(con, uid):
    mine, now = set(my_source_ids(con, uid)), time.time()
    cnt = {r["outlet_id"]: r["n"] for r in con.execute("SELECT outlet_id, COUNT(*) n FROM article WHERE published>=? GROUP BY outlet_id", (now - 7 * 86400,))}
    out = []
    for r in con.execute("SELECT * FROM outlet"):
        prom = config.TIERS.get(r["tier"], 1) * 10 + math.log1p(cnt.get(r["id"], 0)) * 3 + (5 if r["is_default"] else 0)
        out.append(dict(id=r["id"], name=r["name"], domain=r["domain"], tier=r["tier"], paywall=bool(r["paywall"]), mine=r["id"] in mine,
                        default=bool(r["is_default"]), prominence=round(prom, 1), recent=cnt.get(r["id"], 0)))
    return sorted(out, key=lambda o: (-o["prominence"], o["name"]))


def _saved(con, uid, kind, ids):
    if not ids: return set()
    return {r["ref_id"] for r in con.execute(f"SELECT ref_id FROM favorite WHERE user_id=? AND kind=? AND ref_id IN ({_in(ids)})", (uid, kind, *ids))}


def article(con, uid, aid):
    r = con.execute("SELECT a.*, o.name oname, o.domain outlet_domain, o.paywall FROM article a JOIN outlet o ON o.id=a.outlet_id WHERE a.id=?", (aid,)).fetchone()
    if not r: return None
    return dict(id=r["id"], title=r["title"], snippet=r["snippet"], outlet=r["oname"], url=r["url"], published=r["published"], image=r["image"],
                paywall=bool(r["paywall"]), outlet_id=r["outlet_id"], outlet_domain=r["outlet_domain"],
                story_id=r["story_id"], saved=bool(_saved(con, uid, "article", [aid])))


def _fts_query(q):
    toks = re.findall(r"[\w'’-]+", q.lower())
    return " ".join('"%s"*' % t.replace('"', "") for t in toks[:8])


def set_favorite(con, uid, kind, ref, on=True):
    if on: con.execute("INSERT OR IGNORE INTO favorite(user_id,kind,ref_id,saved) VALUES(?,?,?,?)", (uid, kind, ref, time.time()))
    else: con.execute("DELETE FROM favorite WHERE user_id=? AND kind=? AND ref_id=?", (uid, kind, ref))
    con.commit()
