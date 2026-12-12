"""Four durable enrichment workers share report and publisher leases."""
from contextlib import closing
import json
import logging
import threading
import time
from urllib.error import HTTPError
from urllib.parse import urlsplit

from . import catalogue, config, db, pictures, publisher, queries, reader
from .adapters import net

log = logging.getLogger(__name__)
_RETRY_DELAYS = (60, 300, 1800)
_LEASE_SECONDS = 120


def _publisher_key(article):
    link = article["publisher_url"] if "publisher_url" in article.keys() else article["url"]
    host = urlsplit(link or article["url"]).hostname
    domain = article["outlet_domain"] or (host if host not in publisher.REDIRECTORS else None)
    return domain.removeprefix("www.") if domain else article["outlet_id"]


class Workers:
    def __init__(self, archive):
        self.archive, self.path = archive, archive.path
        self.started = False
        self.signal = threading.Event()
        self.stopped = threading.Event()
        self.threads = []

    def start(self):
        self.archive.reconcile()
        if self.started or config.OFFLINE:
            return
        self.started = True
        self.enqueue_recent()
        self.queue_archived_photos()
        for _ in range(config.ENRICHMENT_WORKERS):
            thread = threading.Thread(target=self._loop, daemon=True)
            self.threads.append(thread)
            thread.start()

    def enqueue_recent(self):
        if not self.started:
            return
        with closing(db.connect(self.path)) as con:
            selected = set(queries.my_source_ids(con, 0))
            now = time.time()
            candidates = con.execute("""
                SELECT a.id,a.story_id,a.url,a.outlet_id,o.domain outlet_domain,p.url publisher_url
                FROM article a JOIN outlet o ON o.id=a.outlet_id
                LEFT JOIN article_publisher p ON p.article_id=a.id
                LEFT JOIN enrichment_job j ON j.article_id=a.id
                WHERE a.published>=? AND (j.article_id IS NULL OR j.state='queued')
            """, (now - config.WINDOW_H * 3600,)).fetchall()
            with con:
                con.executemany("""
                    INSERT INTO enrichment_job(article_id,publisher,priority,state,due)
                    VALUES(?,?,?,'queued',?) ON CONFLICT(article_id) DO UPDATE SET
                    priority=MIN(enrichment_job.priority,excluded.priority)
                    WHERE enrichment_job.state='queued' AND excluded.priority<enrichment_job.priority
                """, ((row["id"], _publisher_key(row),
                       1 if row["outlet_id"] in selected
                       else 2, now) for row in candidates))
        self.signal.set()

    def queue_archived_photos(self):
        """Recover photos from captured previews for reports in selected outlets."""
        with closing(db.connect(self.path)) as con:
            ids = [row[0] for row in con.execute("""
                SELECT a.id FROM article a JOIN outlet o ON o.id=a.outlet_id
                WHERE a.image IS NULL AND a.lens=1 AND a.published>=?
                  AND (o.is_default=1 OR a.outlet_id IN (
                      SELECT source.value FROM pref, json_each(pref.value) source WHERE pref.key='my_sources'))
                  AND EXISTS (SELECT 1 FROM news_capture n WHERE n.article_id=a.id AND n.kind='search'
                              AND n.digest IS NOT NULL AND n.url LIKE 'https://www.bing.com/news/search?%')
                ORDER BY a.published DESC LIMIT 200
            """, (time.time() - 7 * 86400,))]
            for aid in ids:
                art = queries.article(con, 0, aid)
                if not art:
                    continue
                image = reader.preview_image(art, self.archive.bing_results(con, aid))
                if not image or con.execute("""
                    SELECT 1 FROM news_capture WHERE article_id=? AND kind='image' AND url=? AND captured>?
                """, (aid, image, time.time() - 86400)).fetchone():
                    continue
                row = con.execute("SELECT result FROM enrichment_job WHERE article_id=?", (aid,)).fetchone()
                result = json.loads(row["result"]) if row and row["result"] else reader.preview_for(art)
                result["feed_image"] = image
                with con:
                    con.execute("""
                        INSERT INTO enrichment_job(article_id,publisher,priority,state,due,result)
                        VALUES(?,?,1,'queued',?,?) ON CONFLICT(article_id) DO UPDATE SET
                        state='queued',priority=MIN(enrichment_job.priority,1),due=excluded.due,attempts=0,
                        result=excluded.result WHERE enrichment_job.state!='running'
                    """, (aid, _publisher_key(art), time.time(), json.dumps(result)))

    def report(self, con, art, *, retry=False):
        result = reader.cached(con, art)
        if result:
            return self._display_image(art, result)
        row = con.execute("SELECT state,due,result FROM enrichment_job WHERE article_id=?", (art["id"],)).fetchone()
        if not self.started or config.OFFLINE:
            result = json.loads(row["result"]) if row and row["result"] else reader.preview_for(art)
            result.pop("feed_image", None)
            return self._display_image(art, result)
        now = time.time()
        with con:
            if row is None:
                con.execute("INSERT OR IGNORE INTO enrichment_job(article_id,publisher,priority,state,due) VALUES(?,?,0,'queued',?)",
                            (art["id"], _publisher_key(art), now))
                self.signal.set()
            elif retry or row["state"] == "evicted":
                con.execute("""UPDATE enrichment_job SET state='queued',priority=0,attempts=0,due=?
                               WHERE article_id=? AND state!='running'""", (now, art["id"]))
                self.signal.set()
            else:
                con.execute("UPDATE enrichment_job SET priority=0 WHERE article_id=? AND state='queued' AND priority>0",
                            (art["id"],))
        row = con.execute("SELECT state,due,result FROM enrichment_job WHERE article_id=?", (art["id"],)).fetchone()
        result = reader.cached(con, art)
        if result:
            return self._display_image(art, result)
        result = json.loads(row["result"]) if row and row["result"] else reader.preview_for(art)
        result.pop("feed_image", None)
        if row and (row["state"] == "running" or (row["state"] == "queued" and row["due"] <= now)):
            result["pending"] = True
        return self._display_image(art, result)

    @staticmethod
    def _display_image(art, result):
        if (art["image"] or "").startswith("/api/newsreader/media/"):
            result["image"] = art["image"]
        return result

    @staticmethod
    def progress(con):
        counts = {row["state"]: row["n"] for row in con.execute(
            "SELECT state, COUNT(*) n FROM enrichment_job GROUP BY state")}
        return {key: counts.get(key, 0) for key in ("queued", "running", "done", "failed")}

    def _claim(self):
        now = time.time()
        with closing(db.connect(self.path)) as con, con:
            con.execute("BEGIN IMMEDIATE")
            return con.execute("""
                UPDATE enrichment_job SET state='running',attempts=attempts+1,lease=? WHERE article_id=(
                    SELECT j.article_id FROM enrichment_job j JOIN article a ON a.id=j.article_id
                    WHERE ((j.state='queued' AND j.due<=?) OR (j.state='running' AND j.lease<=?))
                    AND NOT EXISTS (SELECT 1 FROM enrichment_job x WHERE x.publisher=j.publisher
                        AND x.state='running' AND x.lease>?)
                    ORDER BY j.priority, a.published DESC, j.due LIMIT 1)
                RETURNING article_id,attempts,lease,result
            """, (now + _LEASE_SECONDS, now, now, now)).fetchone()

    def _loop(self):
        while not self.stopped.is_set():
            try:
                job = self._claim()
                if job:
                    self._work(job)
                    continue
            except Exception:
                log.exception("News enrichment job failed")
            self.signal.wait(1)
            self.signal.clear()

    def _work(self, job):
        aid = job["article_id"]
        with closing(db.connect(self.path)) as con:
            art = queries.article(con, 0, aid)
            if art is None:
                return

            def capture_page(url, **metadata):
                self.archive.record("article", url, article=aid, **metadata)

            def capture_lookup(kind, url, body, final_url, media_type, outcome, size):
                self.archive.record(kind, url, article=aid, body=body, final_url=final_url,
                                    media_type=media_type, outcome=outcome, size=size)

            try:
                prior = json.loads(job["result"]) if job["result"] else {}
                feed_image = prior.pop("feed_image", None)
                if feed_image:
                    result = reader.cached(con, art) or prior
                else:
                    with net.capture_with(capture_lookup):
                        result = reader.get(con, art, capture=capture_page, persist=False)
                for image in dict.fromkeys((result.get("image"), art.get("image"), feed_image)):
                    if not pictures.good_url(image):
                        continue
                    try:
                        data, final_url, mime = net.http_image(image, config.ARCHIVE_IMAGE_LIMIT, timeout=5)
                        self.archive.image(aid, image, data, mime, final_url=final_url)
                        break
                    except (OSError, ValueError) as exc:
                        outcome = "too_large" if isinstance(exc, net.PayloadTooLarge) else (
                            f"http_{exc.code}" if isinstance(exc, HTTPError) else "failed")
                        self.archive.record("image", image, article=aid, outcome=outcome, size=getattr(exc, "size", None))
                if result["mode"] == "reader":
                    size = sum(len(p.encode("utf-8")) + 1 for p in result["paragraphs"])
                    self.archive.reclaim(incoming=size)
            except Exception:
                log.exception("Could not enrich News report %s", aid)
                result = reader.preview_for(art)
            self._finish(con, job, art, result)

    def _finish(self, con, job, art, result):
        with con:
            con.execute("BEGIN IMMEDIATE")
            owner = con.execute("SELECT 1 FROM enrichment_job WHERE article_id=? AND state='running' AND lease=?",
                                (art["id"], job["lease"])).fetchone()
            if not owner:
                return
            if result["mode"] == "reader" and reader.cached(con, art) is None:
                required = sum(len(p.encode("utf-8")) + 1 for p in result["paragraphs"])
                if self.archive.size(con) + required <= config.ARCHIVE_LIMIT:
                    reader.store(con, art, result)
                else:
                    result = {**reader.preview_for(art), "reason": "capacity",
                              **{k: result[k] for k in ("publisher_url", "image", "byline") if k in result}}
            done = result["mode"] == "reader" or result.get("reason") == "restricted"
            delay = _RETRY_DELAYS[job["attempts"] - 1] if not done and job["attempts"] <= len(_RETRY_DELAYS) else 0
            state = "done" if done else "queued" if delay else "failed"
            url = result.get("publisher_url")
            if url:
                con.execute("INSERT OR IGNORE INTO article_publisher VALUES(?,?)", (art["id"], url))
                con.execute("INSERT OR IGNORE INTO article_link VALUES(?,?)", (net.norm_url(url), art["id"]))
            current = con.execute("SELECT story_id,title,snippet,image FROM article WHERE id=?", (art["id"],)).fetchone()
            image = current["image"] or result.get("image")
            summary = current["snippet"] or " ".join(result["paragraphs"])[:600]
            if summary != current["snippet"] or image != current["image"]:
                desk, lens = catalogue._classify_report(current["title"], summary, None)
                con.execute("UPDATE article SET snippet=?, image=?, desk=?, lens=? WHERE id=?",
                            (summary, image, desk, lens, art["id"]))
            updated_card = summary != current["snippet"] or image != current["image"]
            if updated_card:
                catalogue._refresh_story(con, current["story_id"], time.time())
            con.execute("UPDATE enrichment_job SET state=?,due=?,lease=NULL,result=? WHERE article_id=?",
                        (state, time.time() + delay, None if result["mode"] == "reader" else json.dumps(result),
                         art["id"]))
            if updated_card or result["mode"] == "reader":
                db.touch_content(con)
        self.signal.set()

    def close(self):
        self.stopped.set()
        self.started = False
        self.signal.set()
        deadline = time.monotonic() + 10
        for thread in self.threads:
            thread.join(max(0, deadline - time.monotonic()))
