"""Durable News capture receipts and a bounded, content-addressed archive."""
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import threading
import time
from contextlib import closing
from xml.etree.ElementTree import ParseError

from . import catalogue, config, db
from .adapters import net

_LOCK = threading.RLock()
_DIGEST = re.compile(r"^[0-9a-f]{64}$")
_PINNED = """(EXISTS(SELECT 1 FROM favorite f WHERE (f.kind='article' AND f.ref_id=a.id)
    OR (f.kind='story' AND f.ref_id=a.story_id))
    OR EXISTS(SELECT 1 FROM enrichment_job j WHERE j.article_id=a.id AND j.state='running'))"""


class Store:
    def __init__(self, path=None):
        self.path = path or config.DB_PATH
        self.root = Path(self.path).with_suffix(".archive")

    def _file(self, digest):
        return self.root / (digest + ".blob")

    def begin(self, trigger, started):
        with closing(db.connect(self.path)) as con, con:
            return con.execute("INSERT INTO capture_batch(started,trigger,state) VALUES(?,?,'collecting')",
                               (started, trigger)).lastrowid

    def part(self, batch, position, items, report):
        with closing(db.connect(self.path)) as con, con:
            con.execute("INSERT OR REPLACE INTO capture_part VALUES(?,?,?,?)",
                        (batch, position, json.dumps(items), json.dumps(report) if report is not None else None))

    def ready(self, batch, parts, terms):
        with closing(db.connect(self.path)) as con, con:
            con.executemany("INSERT OR REPLACE INTO capture_part VALUES(?,?,?,?)", (
                (batch, i, json.dumps(items), json.dumps(report) if report is not None else None)
                for i, (items, report) in enumerate(parts)
            ))
            con.execute("UPDATE capture_batch SET state='ready',terms=? WHERE id=?", (json.dumps(terms), batch))

    def pending(self):
        with closing(db.connect(self.path)) as con, con:
            con.execute("UPDATE capture_batch SET state='published' WHERE state='collecting' AND NOT EXISTS "
                        "(SELECT 1 FROM capture_part p WHERE p.batch_id=capture_batch.id)")
            row = con.execute(
                "SELECT * FROM capture_batch b WHERE state='ready' OR (state='collecting' AND "
                "EXISTS(SELECT 1 FROM capture_part p WHERE p.batch_id=b.id)) ORDER BY id LIMIT 1"
            ).fetchone()
            if not row:
                return None
            parts = [(json.loads(p["items"]), json.loads(p["report"]) if p["report"] else None)
                     for p in con.execute("SELECT items,report FROM capture_part WHERE batch_id=? ORDER BY position",
                                          (row["id"],))]
            return row["id"], parts, json.loads(row["terms"]), row["state"] == "collecting"

    @staticmethod
    def published(con, batch):
        con.execute("UPDATE capture_batch SET state='published' WHERE id=?", (batch,))
        con.execute("DELETE FROM capture_part WHERE batch_id=?", (batch,))

    @staticmethod
    def size(con):
        pages = con.execute("PRAGMA page_count").fetchone()[0] - con.execute("PRAGMA freelist_count").fetchone()[0]
        return pages * con.execute("PRAGMA page_size").fetchone()[0] + con.execute(
            "SELECT COALESCE(SUM(bytes),0) FROM archive_blob").fetchone()[0]

    def _store(self, con, digest, data, media_type):
        path = self._file(digest)
        exists = con.execute("SELECT 1 FROM archive_blob WHERE digest=?", (digest,)).fetchone()
        if exists and path.is_file():
            return digest
        if not exists and self.size(con) + len(data) > config.ARCHIVE_LIMIT:
            return None
        self.root.mkdir(parents=True, exist_ok=True)
        temp = path.with_suffix(".tmp")
        try:
            temp.write_bytes(data)
            os.replace(temp, path)
        finally:
            temp.unlink(missing_ok=True)
        con.execute("INSERT OR IGNORE INTO archive_blob VALUES(?,?,?)", (digest, len(data), media_type))
        return digest

    def record(self, kind, url, *, batch=None, article=None, final_url=None, media_type=None, body=None,
               outcome="captured", size=None):
        captured = time.time()
        if body is not None:
            size = len(body)
        if body is not None and len(body) > 8 * 1024**2:
            body, outcome = None, "too_large"
        digest = None
        if body is not None:
            digest = hashlib.sha256(b"capture\0" + body).hexdigest()
            data = gzip.compress(body, mtime=0)
        with _LOCK, closing(db.connect(self.path)) as con:
            if digest:
                if not con.execute("SELECT 1 FROM archive_blob WHERE digest=?", (digest,)).fetchone():
                    self.reclaim(incoming=len(data))
                with con:
                    con.execute("BEGIN IMMEDIATE")
                    try:
                        digest = self._store(con, digest, data, None)
                    except OSError:
                        digest, outcome = None, "storage_unavailable"
                    if digest is None and outcome == "captured":
                        outcome = "capacity"
                    self._receipt(con, batch, article, kind, url, final_url, media_type, captured, size, outcome, digest)
            else:
                with con:
                    self._receipt(con, batch, article, kind, url, final_url, media_type, captured, size, outcome, None)

    @staticmethod
    def _receipt(con, batch, article, kind, url, final_url, media_type, captured, size, outcome, digest):
        con.execute(
            "INSERT INTO news_capture(batch_id,article_id,kind,url,final_url,media_type,captured,size,outcome,digest) "
            "VALUES(?,?,?,?,?,?,?,?,?,?)",
            (batch, article, kind, url, final_url, media_type, captured, size, outcome, digest),
        )

    def image(self, article, url, data, media_type, *, final_url=None):
        if len(data) > config.ARCHIVE_IMAGE_LIMIT:
            self.record("image", url, article=article, outcome="too_large", size=len(data))
            return None
        digest = hashlib.sha256(b"media\0" + data).hexdigest()
        with _LOCK, closing(db.connect(self.path)) as con:
            if not con.execute("SELECT 1 FROM archive_blob WHERE digest=?", (digest,)).fetchone():
                self.reclaim(incoming=len(data))
            with con:
                con.execute("BEGIN IMMEDIATE")
                digest = self._store(con, digest, data, media_type)
                if digest is None:
                    self._receipt(con, None, article, "image", url, final_url or url, media_type, time.time(),
                                  len(data), "capacity", None)
                    return None
                con.execute(
                    "INSERT INTO article_media VALUES(?,?,?) ON CONFLICT(article_id) "
                    "DO UPDATE SET digest=excluded.digest,source_url=excluded.source_url",
                    (article, digest, url),
                )
                self._receipt(con, None, article, "image", url, final_url or url, media_type, time.time(),
                              len(data), "captured", digest)
                local = "/api/newsreader/media/" + digest
                row = con.execute("UPDATE article SET image=? WHERE id=? RETURNING story_id", (local, article)).fetchone()
                catalogue._refresh_story(con, row["story_id"], time.time())
                db.touch_content(con)
                return local

    def read_image(self, con, digest):
        if not _DIGEST.fullmatch(digest):
            return None
        row = con.execute("SELECT media_type FROM archive_blob WHERE digest=? AND media_type IS NOT NULL",
                          (digest,)).fetchone()
        if row:
            try:
                return self._file(digest).read_bytes(), row["media_type"]
            except OSError:
                pass
        return None

    def bing_results(self, con, article):
        candidates = []
        for row in con.execute("""
            SELECT digest FROM news_capture WHERE article_id=? AND kind='search'
              AND digest IS NOT NULL AND url LIKE 'https://www.bing.com/news/search?%'
            GROUP BY digest ORDER BY MAX(id) DESC LIMIT 4
        """, (article,)):
            try:
                payload = gzip.decompress(self._file(row["digest"]).read_bytes())
                candidates.extend(net.parse_bing_feed(payload))
            except (OSError, EOFError, ValueError, ParseError):
                continue
        return candidates

    def reconcile(self):
        with _LOCK, closing(db.connect(self.path)) as con:
            with con:
                con.execute("UPDATE capture_batch SET state='published' WHERE state='collecting' AND NOT EXISTS "
                            "(SELECT 1 FROM capture_part p WHERE p.batch_id=capture_batch.id)")
            if not self.root.is_dir():
                return
            known = {row["digest"] for row in con.execute("SELECT digest FROM archive_blob")}
            for path in self.root.iterdir():
                if _DIGEST.fullmatch(path.stem) and (path.suffix == ".tmp"
                        or (path.suffix == ".blob" and path.stem not in known)):
                    try:
                        path.unlink()
                    except OSError:
                        pass

    def reclaim(self, *, incoming=0):
        """Prune completed optional payloads first, then unsaved old records."""
        if incoming > config.ARCHIVE_LIMIT:
            return
        with _LOCK, closing(db.connect(self.path)) as con:
            if self.size(con) + incoming <= config.ARCHIVE_LIMIT:
                return
            target = max(0, min(int(config.ARCHIVE_LIMIT * .8), config.ARCHIVE_LIMIT - incoming))
            while self.size(con) > target:
                with con:
                    con.execute("BEGIN IMMEDIATE")
                    needed = self.size(con) - target
                    if needed <= 0:
                        break
                    files, changed = self._prune(con, needed)
                for digest in files:
                    try:
                        self._file(digest).unlink(missing_ok=True)
                    except OSError:
                        pass
                if not changed:
                    break

    def _prune(self, con, needed):
        raw = []
        reclaimed = 0
        for row in con.execute("""
            SELECT b.digest,b.bytes FROM archive_blob b LEFT JOIN news_capture c ON c.digest=b.digest
            LEFT JOIN capture_batch run ON run.id=c.batch_id LEFT JOIN enrichment_job j ON j.article_id=c.article_id
            WHERE b.media_type IS NULL
            GROUP BY b.digest
            HAVING SUM(CASE WHEN (run.id IS NOT NULL AND run.state!='published') OR j.state='running'
                            THEN 1 ELSE 0 END)=0
            ORDER BY MAX(c.captured) LIMIT 128
        """):
            raw.append(row["digest"])
            reclaimed += row["bytes"]
            if reclaimed >= needed:
                break
        if raw:
            con.executemany("UPDATE news_capture SET outcome='evicted' WHERE digest=?", ((digest,) for digest in raw))
            con.executemany("DELETE FROM archive_blob WHERE digest=?", ((digest,) for digest in raw))
            return raw, True

        row = con.execute(f"""
            SELECT a.id,a.story_id,m.digest,m.source_url FROM article a
            LEFT JOIN article_media m ON m.article_id=a.id
            LEFT JOIN article_text t ON t.article_id=a.id
            WHERE NOT {_PINNED} AND (m.digest IS NOT NULL OR t.article_id IS NOT NULL)
            ORDER BY a.first_seen LIMIT 1
        """).fetchone()
        if row:
            aid, sid = row["id"], row["story_id"]
            self._drop_reader(con, aid)
            files = []
            if row["digest"]:
                con.execute("UPDATE article SET image=? WHERE id=?", (row["source_url"], aid))
                con.execute("DELETE FROM article_media WHERE article_id=?", (aid,))
                files = self._drop_unused_image(con, row["digest"])
                catalogue._refresh_story(con, sid, time.time())
            db.touch_content(con)
            return files, True
        unused = con.execute("SELECT digest FROM archive_blob b WHERE media_type IS NOT NULL AND NOT EXISTS "
                             "(SELECT 1 FROM article_media m WHERE m.digest=b.digest) LIMIT 1").fetchone()
        if unused:
            return self._drop_unused_image(con, unused["digest"]), True

        removed = con.execute("""
            DELETE FROM news_capture WHERE id IN(
                SELECT c.id FROM news_capture c LEFT JOIN capture_batch b ON b.id=c.batch_id
                WHERE c.digest IS NULL AND (b.id IS NULL OR b.state='published')
                ORDER BY c.captured LIMIT 128)
        """).rowcount
        con.execute("DELETE FROM capture_batch WHERE state='published' AND NOT EXISTS "
                    "(SELECT 1 FROM news_capture c WHERE c.batch_id=capture_batch.id)")
        if removed:
            return [], True

        rows = con.execute(f"""
            SELECT a.id,a.story_id FROM article a WHERE a.published<? AND NOT {_PINNED}
            ORDER BY a.published LIMIT 64
        """, (time.time() - config.WINDOW_H * 3600,)).fetchall()
        stories = set()
        for row in rows:
            aid = row["id"]
            self._drop_reader(con, aid)
            con.execute("DELETE FROM pic_try WHERE article_id=?", (aid,))
            con.execute("DELETE FROM article WHERE id=?", (aid,))
            stories.add(row["story_id"])
        for sid in stories:
            catalogue._refresh_story(con, sid, time.time())
        if rows:
            db.touch_content(con)
            return [], True
        removed = con.execute("DELETE FROM run WHERE id IN(SELECT id FROM run ORDER BY id DESC LIMIT 128 OFFSET 1000)").rowcount
        return [], bool(removed)

    @staticmethod
    def _drop_reader(con, aid):
        con.execute("DELETE FROM article_text WHERE article_id=?", (aid,))
        con.execute("DELETE FROM article_reader_meta WHERE article_id=?", (aid,))
        con.execute("UPDATE enrichment_job SET state='evicted',result=NULL WHERE article_id=? AND state!='running'", (aid,))

    @staticmethod
    def _drop_unused_image(con, digest):
        if con.execute("SELECT 1 FROM article_media WHERE digest=?", (digest,)).fetchone():
            return []
        con.execute("UPDATE news_capture SET outcome='evicted' WHERE digest=?", (digest,))
        con.execute("DELETE FROM archive_blob WHERE digest=?", (digest,))
        return [digest]
