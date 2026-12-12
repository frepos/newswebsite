import time
import pytest
from fastapi.testclient import TestClient
from newsreader.main import create_app
from newsreader import db, catalogue


@pytest.fixture
def fixture(tmp_path):
    app = create_app(tmp_path, auto_start=False)
    client = TestClient(app, headers={"x-onei-client": "1"})
    assert client.post("/api/auth/login", json={"username": "admin", "password": "test-admin-password"}).is_success
    path = tmp_path / "newsreader" / "reports.sqlite"
    c = db.connect(path)
    sources = client.get("/api/newsreader/sources").json()["mine"][:2]
    now = time.time()
    for i in range(55):
        c.execute("INSERT INTO article(id,url,outlet_id,title,snippet,published,first_seen,story_id,lens,desk,tkey) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                  (f"r{i:02}", f"https://example.test/{i}", sources[i % 2], f"Iran briefing {i}", "Tehran officials", now - i * 3600 - 60, 100,
                   "same-story", 1, "politics" if i % 2 else "tech", str(i)))
    c.execute("UPDATE news_revision SET arrival=100")
    c.commit()
    yield client, app, c, sources, now
    c.close()


def test_flat_feed_and_snapshot_pagination(fixture):
    client, app, c, sources, now = fixture
    first = client.get("/api/newsreader/reports").json()
    assert first["total"] == 48 and len(first["items"]) == 40
    assert [r["id"] for r in first["items"]] == [f"r{i:02}" for i in range(40)]
    assert len({r["story_id"] for r in first["items"]}) == 1
    scope = {k: first[k] for k in ("start", "end", "through")}
    c.execute("INSERT INTO article SELECT 'late','https://example.test/late',outlet_id,'Iran late report','',published+1,200,NULL,story_id,lens,desk,'late' FROM article WHERE id='r01'")
    c.execute("UPDATE news_revision SET arrival=200")
    c.commit()
    second = client.get("/api/newsreader/reports", params={**scope, "offset": 40}).json()
    assert second["total"] == first["total"]
    assert {r["id"] for r in first["items"]}.isdisjoint({r["id"] for r in second["items"]})
    assert "late" not in {r["id"] for r in second["items"]}
    fresh = client.get("/api/newsreader/reports", params={"after": 100}).json()
    assert [r["id"] for r in fresh["items"]] == ["late"]


def test_combined_filters_empty_sources_and_related_chart(fixture):
    client, app, c, sources, now = fixture
    params = {"start": now - 9 * 3600, "end": now + 1, "sources": sources[0], "topics": "tech", "q": "briefing"}
    feed = client.get("/api/newsreader/reports", params=params).json()
    assert {r["id"] for r in feed["items"]} == {"r00", "r02", "r04", "r06", "r08"}
    assert client.get("/api/newsreader/reports?sources=").json()["total"] == 0
    assert client.get("/api/newsreader/reports?start=20&end=10").status_code == 422
    assert client.get("/api/newsreader/reports?start=nan").status_code == 422
    related = client.get("/api/newsreader/reports/r02/related", params={**params, "order": "oldest"}).json()
    assert [r["id"] for r in related["items"]] == ["r08", "r06", "r04", "r00"]
    assert sum(b["count"] for b in related["buckets"]) == related["coverage_total"] == 5
    assert related["buckets"][0]["start"] == params["start"]
    assert related["buckets"][-1]["count"] == 1
    none = client.get("/api/newsreader/reports/r02/related?topics=sports").json()
    assert none["items"] == [] and none["coverage_total"] == 0


def test_bookmarks_reading_and_source_choices_are_independent(fixture, tmp_path):
    client, app, c, sources, now = fixture
    assert client.put("/api/newsreader/reports/r00/bookmark", json={"on": True}).is_success
    assert client.put("/api/newsreader/reports/r00/opened").is_success
    assert client.put("/api/newsreader/reading/visit", json={"through": 100}).is_success
    assert c.execute("SELECT watermark FROM news_visit WHERE user_id=1").fetchone()[0] == 100
    assert client.get("/api/newsreader/saved").json()["items"][0]["id"] == "r00"
    assert client.get("/api/news/favorites").status_code == 404
    assert client.put("/api/newsreader/sources", json={"mine": []}).is_success
    assert client.get("/api/newsreader/reports").json()["total"] == 0
    assert client.get("/api/news/sources").status_code == 404
    assert client.get("/api/newsreader/reports/r00/reader").json()["mode"] == "excerpt"
    assert client.get("/api/newsreader/saved").json()["total"] == 1
    assert client.post("/api/auth/users", json={"username": "reader", "password": "reader-password", "name": "Reader"}).status_code == 201
    other = TestClient(app, headers={"x-onei-client": "1"})
    other.post("/api/auth/login", json={"username": "reader", "password": "reader-password"})
    assert other.get("/api/newsreader/saved").json()["total"] == 0
    assert other.get("/api/newsreader/reports").json()["total"] == 48
    assert not other.get("/api/newsreader/reports").json()["items"][0]["opened"]


def test_standalone_archive_and_collector_stop(fixture, tmp_path):
    client, app, c, sources, now = fixture
    assert app.state.newsreader.path == str(tmp_path / "newsreader" / "reports.sqlite")
    assert app.state.newsreader.archive.root == tmp_path / "newsreader" / "reports.archive"
    assert not (tmp_path / "news.sqlite").exists()
    engine = app.state.newsreader
    engine.boot()
    assert not engine.start("manual")  # Offline is enforced independently.
    engine.close()
    assert engine.stopped.is_set() and engine.enrichment.stopped.is_set()


def test_collection_failure_preserves_reports_and_cannot_overlap(fixture, monkeypatch):
    import threading
    from newsreader import config
    client, app, c, sources, now = fixture
    engine = app.state.newsreader
    monkeypatch.setattr(config, "OFFLINE", False)
    started, finish = threading.Event(), threading.Event()
    def fail(run):
        started.set()
        finish.wait(3)
        raise RuntimeError("fixture collector failure")
    monkeypatch.setattr(engine, "_sense", fail)
    assert engine.start("manual")
    assert started.wait(2)
    assert not engine.start("manual")
    finish.set()
    for thread in engine.threads: thread.join(3)
    assert not engine.busy
    assert c.execute("SELECT COUNT(*) FROM article").fetchone()[0] == 55
    assert c.execute("SELECT status FROM run ORDER BY id DESC LIMIT 1").fetchone()[0] == "error"
    workflow = client.get("/api/newsreader/refresh").json()["last"]["pipeline"]
    assert workflow["edges"] == [["check_capture", "fetch"], ["fetch", "keep_feed"]]
    assert workflow["stages"]["fetch"]["state"] == "error"
    assert "commit" not in workflow["stages"]
    engine.close()
    assert not engine.start("manual")


def test_workflow_observes_parallel_probes_serial_import_and_grouping(fixture, monkeypatch):
    from threading import Event
    from newsreader import collect, config
    client, app, c, sources, now = fixture
    engine = app.state.newsreader
    outlets = [c.execute("SELECT name FROM outlet WHERE id=?", (source,)).fetchone()[0] for source in sources]
    monkeypatch.setattr(config, "OFFLINE", False)
    monkeypatch.setattr(config, "WORKERS", 2)
    monkeypatch.setattr(config, "MY_SOURCES", [{"name": name} for name in outlets])
    probe_started, release_probe, import_started, release_import = [[Event(), Event()] for _ in range(4)]
    grouping, release_group = Event(), Event()
    ingest, cluster = catalogue.ingest, catalogue.cluster

    def probe(site, stopped):
        i = outlets.index(site["name"])
        probe_started[i].set()
        assert release_probe[i].wait(4)
        items = [{"outlet": site["name"], "url": "https://example.test/0", "title": "Iran briefing 0", "pub": now - 60},
                 {"outlet": site["name"]},
                 {"outlet": site["name"], "url": "https://example.test/new", "title": "Iran airport reopens", "pub": now - 1}] if i == 0 else []
        return {"id": catalogue.slug(site["name"]), "name": site["name"], "ok": bool(items), "items": items}

    def import_batch(con, items, *args, **kwargs):
        i = 0 if items else 1
        import_started[i].set()
        assert release_import[i].wait(4)
        return ingest(con, items, *args, **kwargs)

    def group(articles):
        grouping.set()
        assert release_group.wait(4)
        return cluster(articles)

    monkeypatch.setattr(collect, "probe_site", probe)
    monkeypatch.setattr(catalogue, "ingest", import_batch)
    monkeypatch.setattr(catalogue, "cluster", group)
    begin = engine.archive.begin

    def begin_batch(*args):
        queued = engine.workflow.snapshot()["publishers"]
        assert {p["name"]: p["state"] for p in queued.values()} == dict.fromkeys(outlets, "queued")
        return begin(*args)

    monkeypatch.setattr(engine.archive, "begin", begin_batch)
    def current():
        return client.get("/api/newsreader/refresh").json()["current"]["pipeline"]

    assert engine.start("manual")
    try:
        assert all(event.wait(3) for event in probe_started)
        fetching = current()
        assert fetching["active"] == "fetch"
        assert {p["name"] for p in fetching["publishers"].values() if p["state"] == "running"} == set(outlets)
        release_probe[0].set()
        deadline = time.monotonic() + 3
        while current()["stages"]["fetch"]["done"] < 1 and time.monotonic() < deadline:
            time.sleep(.02)
        assert current()["stages"]["fetch"]["usable"] == 1
        release_probe[1].set()
        assert import_started[0].wait(3)
        importing = current()
        assert importing["stages"]["import"]["outlet"] == outlets[0]
        assert not import_started[1].is_set()
        release_import[0].set()
        assert import_started[1].wait(3)
        importing = current()["stages"]["import"]
        assert (importing["outlet"], importing["invalid"], importing["matched"], importing["new"]) == (outlets[1], 1, 1, 1)
        release_import[1].set()
        assert grouping.wait(3)
        grouped = current()
        assert grouped["active"] == "group"
        assert grouped["edges"][-1] == ["order", "group"]
        assert grouped["stages"]["order"]["candidates"] >= 1
    finally:
        for event in [*release_probe, *release_import, release_group]:
            event.set()
        engine.close()
    last = client.get("/api/newsreader/refresh").json()["last"]
    assert last["status"] == "warn" and last["new"] == 1
    pipeline = last["pipeline"]
    assert pipeline["active"] is None
    assert pipeline["stages"]["fetch"]["state"] == "warn"
    assert pipeline["stages"]["commit"]["state"] == "done"
    assert pipeline["edges"][-2:] == [["group", "update"], ["update", "commit"]]


def test_recovery_workflow_preserves_feed_on_commit_failure(fixture, monkeypatch):
    from newsreader import config
    client, app, c, sources, now = fixture
    engine = app.state.newsreader
    monkeypatch.setattr(config, "OFFLINE", False)
    name = c.execute("SELECT name FROM outlet WHERE id=?", (sources[0],)).fetchone()[0]
    items = [{"outlet": name, "url": "https://example.test/recovered", "title": "Iran rail service returns", "pub": now - 1}]
    report = {"id": sources[0], "name": name, "ok": True, "items": 1, "new": 0}
    batch = engine.archive.begin("manual", now)
    engine.archive.ready(batch, [(items, report)], {})
    published = engine.archive.published

    def fail_commit(*args):
        raise RuntimeError("fixture commit failure")

    def run():
        assert engine.start("manual")
        engine.threads[-1].join(4)
        assert not engine.busy
        return client.get("/api/newsreader/refresh").json()["last"]

    monkeypatch.setattr(engine.archive, "published", fail_commit)
    failed = run()
    assert failed["status"] == "error" and failed["new"] == 0
    assert failed["pipeline"]["edges"][:2] == [["check_capture", "resume_capture"], ["resume_capture", "capture"]]
    assert failed["pipeline"]["edges"][-1] == ["commit", "keep_feed"]
    assert failed["pipeline"]["stages"]["commit"]["state"] == "error"
    assert "fetch" not in failed["pipeline"]["stages"]
    assert c.execute("SELECT COUNT(*) FROM article").fetchone()[0] == 55
    monkeypatch.setattr(engine.archive, "published", published)
    recovered = run()
    assert recovered["status"] == "done" and recovered["new"] == 1
    assert recovered["pipeline"]["stages"]["capture"]["resumed"]
    assert recovered["pipeline"]["stages"]["commit"]["state"] == "done"
    assert c.execute("SELECT COUNT(*) FROM article").fetchone()[0] == 56
    engine.close()


def test_timestamp_ties_and_historical_chart_bounds(fixture):
    client, app, c, sources, now = fixture
    c.execute("UPDATE article SET published=? WHERE id IN ('r00','r01')", (now - 60,))
    c.commit()
    feed = client.get('/api/newsreader/reports').json()
    assert [r['id'] for r in feed['items'][:2]] == ['r01', 'r00']
    past = {"start": now - 40 * 3600, "end": now - 10 * 3600}
    related = client.get('/api/newsreader/reports/r20/related', params=past).json()
    assert related['start'] == past['start'] and related['end'] == past['end']
    assert len(related['buckets']) == 30
    assert related['buckets'][0]['start'] == past['start']
    assert related['buckets'][-1]['end'] == past['end']


def test_refresh_status_includes_schedule_interval(fixture):
    client, app, *_ = fixture
    app.state.newsreader.schedule_interval = 90
    assert client.get("/api/newsreader/refresh").json()["schedule_interval"] == 90
