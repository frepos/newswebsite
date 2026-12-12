"""SQLite catalogue (WAL). One connection per call site; tiny, explicit schema."""
import sqlite3, pathlib, threading
from . import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS outlet(
  id TEXT PRIMARY KEY, name TEXT NOT NULL, domain TEXT, tier TEXT NOT NULL DEFAULT 'regional',
  paywall INTEGER NOT NULL DEFAULT 0, is_default INTEGER NOT NULL DEFAULT 0, ord INTEGER NOT NULL DEFAULT 999);
CREATE TABLE IF NOT EXISTS article(
  id TEXT PRIMARY KEY, url TEXT NOT NULL UNIQUE, outlet_id TEXT NOT NULL REFERENCES outlet(id),
  title TEXT NOT NULL, snippet TEXT NOT NULL DEFAULT '', published REAL NOT NULL, first_seen REAL NOT NULL,
  image TEXT, story_id TEXT, lens INTEGER NOT NULL DEFAULT 0, desk TEXT NOT NULL DEFAULT '', tkey TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS article_pub ON article(published DESC);
CREATE INDEX IF NOT EXISTS article_arrival ON article(first_seen);
CREATE INDEX IF NOT EXISTS article_story ON article(story_id);
CREATE INDEX IF NOT EXISTS article_outlet ON article(outlet_id, published DESC);
CREATE INDEX IF NOT EXISTS article_title_key ON article(tkey);
CREATE TABLE IF NOT EXISTS story(
  id TEXT PRIMARY KEY, title TEXT NOT NULL, category TEXT NOT NULL DEFAULT 'world', first_pub REAL NOT NULL,
  last_pub REAL NOT NULL, n_art INTEGER NOT NULL, n_src INTEGER NOT NULL, indep INTEGER NOT NULL DEFAULT 1,
  image TEXT, blurb TEXT NOT NULL DEFAULT '', lens INTEGER NOT NULL DEFAULT 0, updated REAL NOT NULL);
CREATE INDEX IF NOT EXISTS story_last ON story(last_pub DESC);
CREATE TABLE IF NOT EXISTS trend(term TEXT PRIMARY KEY, traffic REAL NOT NULL DEFAULT 0, market TEXT, seen REAL NOT NULL);
CREATE TABLE IF NOT EXISTS article_text(article_id TEXT PRIMARY KEY REFERENCES article(id), body TEXT NOT NULL, captured REAL NOT NULL);
CREATE TABLE IF NOT EXISTS article_reader_meta(article_id TEXT PRIMARY KEY REFERENCES article(id), details TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS news_revision(
  id INTEGER PRIMARY KEY CHECK(id=1), arrival REAL NOT NULL DEFAULT 0, content INTEGER NOT NULL DEFAULT 0);
INSERT OR IGNORE INTO news_revision(id,arrival) SELECT 1, COALESCE(MAX(first_seen),0) FROM article;
CREATE TABLE IF NOT EXISTS article_link(
  url TEXT PRIMARY KEY, article_id TEXT NOT NULL REFERENCES article(id) ON DELETE CASCADE);
CREATE INDEX IF NOT EXISTS article_link_owner ON article_link(article_id);
CREATE TABLE IF NOT EXISTS article_publisher(
  article_id TEXT PRIMARY KEY REFERENCES article(id) ON DELETE CASCADE, url TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS archive_blob(digest TEXT PRIMARY KEY, bytes INTEGER NOT NULL, media_type TEXT);
CREATE TABLE IF NOT EXISTS capture_batch(
  id INTEGER PRIMARY KEY, started REAL NOT NULL, trigger TEXT NOT NULL, state TEXT NOT NULL,
  terms TEXT NOT NULL DEFAULT '{}');
CREATE TABLE IF NOT EXISTS capture_part(
  batch_id INTEGER NOT NULL REFERENCES capture_batch(id) ON DELETE CASCADE,
  position INTEGER NOT NULL, items TEXT NOT NULL, report TEXT, PRIMARY KEY(batch_id, position));
CREATE TABLE IF NOT EXISTS news_capture(
  id INTEGER PRIMARY KEY, batch_id INTEGER REFERENCES capture_batch(id) ON DELETE CASCADE,
  article_id TEXT REFERENCES article(id) ON DELETE CASCADE,
  kind TEXT NOT NULL, url TEXT NOT NULL, final_url TEXT, media_type TEXT, captured REAL NOT NULL,
  size INTEGER, outcome TEXT NOT NULL, digest TEXT REFERENCES archive_blob(digest) ON DELETE SET NULL);
CREATE INDEX IF NOT EXISTS news_capture_eviction ON news_capture(captured);
CREATE INDEX IF NOT EXISTS news_capture_blob ON news_capture(digest);
CREATE INDEX IF NOT EXISTS news_capture_batch ON news_capture(batch_id);
CREATE INDEX IF NOT EXISTS news_capture_article ON news_capture(article_id);
CREATE TABLE IF NOT EXISTS article_media(
  article_id TEXT PRIMARY KEY REFERENCES article(id) ON DELETE CASCADE,
  digest TEXT NOT NULL REFERENCES archive_blob(digest), source_url TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS article_media_blob ON article_media(digest);
CREATE TABLE IF NOT EXISTS enrichment_job(
  article_id TEXT PRIMARY KEY REFERENCES article(id) ON DELETE CASCADE,
  publisher TEXT NOT NULL, priority INTEGER NOT NULL, state TEXT NOT NULL,
  due REAL NOT NULL, attempts INTEGER NOT NULL DEFAULT 0, lease REAL, result TEXT);
CREATE INDEX IF NOT EXISTS enrichment_due ON enrichment_job(state, priority, due);
CREATE INDEX IF NOT EXISTS enrichment_publisher ON enrichment_job(publisher, state, lease);
CREATE TABLE IF NOT EXISTS pic_try(article_id TEXT PRIMARY KEY, tried REAL NOT NULL);
CREATE TABLE IF NOT EXISTS favorite(user_id INTEGER NOT NULL, kind TEXT NOT NULL CHECK(kind IN ('story','article')),
  ref_id TEXT NOT NULL, saved REAL NOT NULL, PRIMARY KEY(user_id, kind, ref_id));
CREATE INDEX IF NOT EXISTS favorite_pin ON favorite(kind,ref_id);
CREATE TABLE IF NOT EXISTS pref(user_id INTEGER NOT NULL, key TEXT NOT NULL, value TEXT NOT NULL, PRIMARY KEY(user_id, key));
CREATE TABLE IF NOT EXISTS news_visit(user_id INTEGER PRIMARY KEY, watermark REAL NOT NULL);
CREATE TABLE IF NOT EXISTS news_open(
  user_id INTEGER NOT NULL, story_id TEXT NOT NULL, opened_through REAL NOT NULL, changed REAL NOT NULL,
  PRIMARY KEY(user_id, story_id));
CREATE TABLE IF NOT EXISTS report_open(user_id INTEGER NOT NULL, article_id TEXT NOT NULL REFERENCES article(id) ON DELETE CASCADE, changed REAL NOT NULL, PRIMARY KEY(user_id,article_id));
CREATE TABLE IF NOT EXISTS run(id INTEGER PRIMARY KEY AUTOINCREMENT, started REAL NOT NULL, ended REAL, trigger TEXT NOT NULL,
  status TEXT NOT NULL, report TEXT NOT NULL DEFAULT '{}');
CREATE VIRTUAL TABLE IF NOT EXISTS article_fts USING fts5(title, snippet, content='article', content_rowid='rowid', tokenize='porter unicode61');
CREATE TRIGGER IF NOT EXISTS article_ai AFTER INSERT ON article BEGIN
  INSERT INTO article_fts(rowid, title, snippet) VALUES (new.rowid, new.title, new.snippet); END;
CREATE TRIGGER IF NOT EXISTS article_au AFTER UPDATE OF title,snippet ON article BEGIN
  INSERT INTO article_fts(article_fts,rowid,title,snippet) VALUES('delete',old.rowid,old.title,old.snippet);
  INSERT INTO article_fts(rowid,title,snippet) VALUES(new.rowid,new.title,new.snippet); END;
CREATE TRIGGER IF NOT EXISTS article_ad AFTER DELETE ON article BEGIN
  INSERT INTO article_fts(article_fts, rowid, title, snippet) VALUES('delete', old.rowid, old.title, old.snippet); END;
"""
_init = threading.Lock(); _done = set()

def watermark(con):
    return con.execute("SELECT arrival FROM news_revision WHERE id=1").fetchone()[0]


def touch_content(con):
    con.execute("UPDATE news_revision SET content=content+1 WHERE id=1")


def connect(path=None):
    path = str(path or config.DB_PATH)
    if path != ":memory:": pathlib.Path(path).parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path, timeout=30, check_same_thread=False)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys=ON"); con.execute("PRAGMA busy_timeout=30000")
    with _init:
        if path not in _done or path == ":memory:":
            if path != ":memory:": con.execute("PRAGMA journal_mode=WAL")
            con.executescript(SCHEMA)
            con.execute('DROP INDEX IF EXISTS article_tkey')
            con.commit(); _done.add(path)
    return con
