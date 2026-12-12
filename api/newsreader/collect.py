"""Collection engine: several independent routes per outlet, then grouping. Progress is product-level, never technical."""
import json, logging, re, threading, time
from concurrent.futures import ThreadPoolExecutor, as_completed
from copy import deepcopy
from urllib.parse import urljoin
from . import archive, catalogue, config, db, enrichment
from .adapters import net
from .workflow import Workflow

log = logging.getLogger(__name__)
STALE_H = 36
_LINK = re.compile(r"<link[^>]+type=[\"']application/(?:rss|atom)\+xml[\"'][^>]*>", re.I)
_HREF = re.compile(r"href=[\"']([^\"']+)", re.I)

def _fresh(items): return bool(items) and time.time() - max(i["pub"] for i in items) <= STALE_H * 3600

def probe_site(site, stopped=None):
    """Read one 'my source' by whichever path works: its feeds, a feed announced on its site, then search routes. Never raises."""
    name, domain, got = site["name"], site.get("domain", ""), {}
    def cancelled(): return stopped is not None and stopped.is_set()
    def add(items, tag=""):
        for i in items:
            i["outlet"], i["tier"] = name, config.KNOWN_TIER.get(name, "major")
            got.setdefault(i["url"], i)
    strat = site.get("strategy", "auto")
    if strat in ("auto", "feed"):
        for u in site.get("feeds", [])[:4]:
            if cancelled(): break
            try:
                items = net.parse_feed(net.http_get(u), name)
                if _fresh(items): add(items)
            except Exception: pass
        if not got and domain and not cancelled():
            try:
                html = net.http_get(f"https://{domain}/", timeout=8).decode("utf-8", "ignore")
                for tag in _LINK.findall(html)[:2]:
                    if cancelled(): break
                    m = _HREF.search(tag)
                    if m:
                        try:
                            items = net.parse_feed(net.http_get(urljoin(f"https://{domain}/", m.group(1))), name)
                            if _fresh(items): add(items); break
                        except Exception: pass
            except Exception: pass
    for route in ("a", "b"):                                   # fallbacks, and extra depth on the Iran lens
        if cancelled(): break
        if got and route == "b": break
        for q, days in ((f"site:{domain}", 2),) if not got else ():
            if cancelled(): break
            try: add(net.fetch_search(route, q, days))
            except Exception: pass
        try:
            if not cancelled(): add([i for i in net.fetch_search(route, f"site:{domain} {config.REG['lens']['name']}", 14)])
        except Exception: pass
    # search routes name the outlet per item; keep only items that really belong to this site
    items = sorted((i for i in got.values() if i["outlet"] == name), key=lambda i:i["pub"], reverse=True)[:config.MAX_REPORTS_PER_SOURCE]
    return {"id": catalogue.slug(name), "name": name, "ok": bool(items), "items": items}

class Engine:
    def __init__(self, path=None):
        self.path, self.lock, self.busy, self.current = path, threading.Lock(), False, None
        self.workflow = None
        self.archive = archive.Store(path)
        self.enrichment = enrichment.Workers(self.archive)
        self.next_refresh_at = None
        self.schedule_interval = None
        self.schedule_changed = threading.Condition(self.lock)
        self.stopped = threading.Event()
        self.threads = []

    def status(self, user_id=None):
        with self.lock:
            busy, next_refresh_at, schedule_interval = self.busy, self.next_refresh_at, self.schedule_interval
            current = deepcopy(self.current)
            if current is not None:
                current["pipeline"] = self.workflow.snapshot()
        con = db.connect(self.path)
        with con:
            con.execute("BEGIN")
            last = con.execute("SELECT * FROM run ORDER BY id DESC LIMIT 1").fetchone()
            version = db.watermark(con)
            content_version = con.execute("SELECT content FROM news_revision WHERE id=1").fetchone()[0]
            jobs = self.enrichment.progress(con)
            reading_version = con.execute("SELECT COALESCE(MAX(changed),0) FROM report_open WHERE user_id=?", (user_id,)).fetchone()[0]
        con.close()
        return {"collection_enabled": not config.OFFLINE, "busy": busy, "current": current,
                "watermark": version, "reading_version": reading_version, "content_version": content_version, "enrichment": jobs,
                "server_time": time.time(), "next_refresh_at": next_refresh_at, "schedule_interval": schedule_interval,
                "last": ({"id": last["id"], "started": last["started"], "ended": last["ended"], "status": last["status"],
                          "trigger": last["trigger"], **json.loads(last["report"])} if last else None)}

    def _stage(self, run, sid, **kw):
        with self.lock:
            run["stages"][sid].update(kw)

    def start(self, trigger="manual"):
        """Begin a run in the background. Returns False if one is already running."""
        with self.lock:
            if self.stopped.is_set() or config.OFFLINE or self.busy: return False
            if trigger == "schedule" and self.next_refresh_at is not None and self.next_refresh_at > time.time(): return False
            self.busy = True
        try:
            thread = threading.Thread(target=self._run, args=(trigger,), daemon=True)
            self.threads.append(thread)
            thread.start()
        except Exception:
            self._finish_collection()
            raise
        return True

    def _finish_collection(self):
        with self.schedule_changed:
            self.current, self.busy = None, False
            self.workflow = None
            if self.schedule_interval is not None:
                self.next_refresh_at = time.time() + self.schedule_interval
            self.schedule_changed.notify_all()

    def _run(self, trigger):
        run = {"trigger": trigger, "started": time.time(), "stages": {k: {"id": k, "state": "pending"} for k in ("mine", "capture", "grouping", "ready")},
               "mine": [], "new": 0}
        workflow = Workflow()
        workflow.advance("check_capture")
        with self.lock:
            self.current, self.workflow = run, workflow
        con = None
        batch = None

        def record(status, *, committing=False):
            con.execute("INSERT INTO run(started,ended,trigger,status,report) VALUES(?,?,?,?,?)",
                        (run["started"], time.time(), trigger, status,
                         json.dumps({"stages": list(run["stages"].values()), "mine": run["mine"], "new": run["new"],
                                     "pipeline": workflow.snapshot(committing=committing)})))

        try:
            con = db.connect(self.path)
            batches, terms = [], {}
            if config.OFFLINE:
                workflow.note(offline=True)
                for k in ("mine", "capture"):
                    self._stage(run, k, state="skipped")
            else:
                capture = self.archive.pending()
                if capture:
                    batch, batches, terms, partial = capture
                    workflow.advance("resume_capture", partial=partial, batches=len(batches))
                    with self.lock:
                        run["mine"] = [report for _, report in batches if report is not None]
                    self._stage(run, "mine", state="warn" if partial else "done")
                    workflow.advance("capture", previous_state="warn" if partial else "done", resumed=True)
                else:
                    sites = config.MY_SOURCES
                    workflow.advance("fetch", total=len(sites), done=0, usable=0,
                                     publishers=[(catalogue.slug(site["name"]), site["name"]) for site in sites])
                    batch = self.archive.begin(trigger, run["started"])
                    with self.lock:
                        run["capture"] = batch
                    self._stage(run, "capture", state="running")
                    batches, terms = self._sense(run)
                    partial_fetch = run["stages"]["mine"]["state"] in ("warn", "error")
                    workflow.advance("capture", previous_state="warn" if partial_fetch else "done")
                    self.archive.ready(batch, batches, terms)
                count = sum(len(items) for items, _ in batches)
                workflow.note(count=count)
                self._stage(run, "capture", state="done", count=count)
            workflow.advance("import", done=0, total=len(batches), invalid=0, matched=0, new=0)
            with con:
                con.execute("BEGIN IMMEDIATE")
                catalogue.sync_outlets(con, commit=False)
                arrival = max(time.time(), db.watermark(con) + .000001)
                invalid = matched = 0
                for index, (items, report) in enumerate(batches, start=1):
                    outlet = report["name"] if report else (items[0].get("outlet") if items else None)
                    workflow.note(outlet=outlet)
                    stats = {}
                    new = catalogue.ingest(con, items, arrival, commit=False, stats=stats)
                    invalid += stats["invalid"]
                    matched += stats["matched"]
                    with self.lock:
                        run["new"] += new
                        if report is not None:
                            report["new"] = new
                    workflow.note(done=index, invalid=invalid, matched=matched, new=run["new"], outlet=None)
                if terms:
                    catalogue.save_trends(con, terms, arrival, commit=False)
                self._stage(run, "grouping", state="running")
                workflow.advance("order")
                n, groups, multi = catalogue.publish(con, arrival, commit=False, on_phase=workflow.advance)
                workflow.advance("commit", previous_metrics={"stories": groups, "multi": multi}, new=run["new"])
                self._stage(run, "grouping", state="done", articles=n, stories=groups, multi=multi)
                self._stage(run, "ready", state="done")
                status = "warn" if config.OFFLINE or any(s["state"] in ("warn", "error") for s in run["stages"].values()) else "done"
                if batch is not None:
                    self.archive.published(con, batch)
                record(status, committing=True)
            workflow.finish()
        except Exception:
            log.exception("Newsreader collection failed")
            status = "error"
            workflow.advance("keep_feed", previous_state="error")
            workflow.finish()
            with self.lock:
                run["new"] = 0
                for report in run["mine"]:
                    report["new"] = 0
                for stage in run["stages"].values():
                    if stage["state"] in ("pending", "running"):
                        stage["state"] = "error"
            if con is not None:
                with con:
                    record(status)
        finally:
            if con is not None:
                con.close()
            self._finish_collection()
        if status != "error" and self.enrichment.started:
            try:
                self.enrichment.enqueue_recent()
                self.archive.reclaim()
            except Exception:
                log.exception("Could not schedule News enrichment or cleanup")

    def _capture_fetch(self, batch, call, *args):
        def observe(kind, url, body, final_url, media_type, outcome, size):
            self.archive.record(kind, url, batch=batch, body=body, final_url=final_url,
                                media_type=media_type, outcome=outcome, size=size)
        with net.capture_with(observe):
            return call(*args)

    def _sense(self, run):
        sites = config.MY_SOURCES
        batches = []
        batch = run["capture"]
        workflow = self.workflow

        def save_part(items, report):
            self.archive.part(batch, len(batches), items, report)
            batches.append((items, report))

        def fetch_site(site):
            name = site["name"]
            key = catalogue.slug(name)
            workflow.publisher(key, name, "running")
            try:
                result = self._capture_fetch(batch, probe_site, site, self.stopped)
            except Exception:
                workflow.publisher(key, name, "error")
                raise
            workflow.publisher(key, name, "done" if result["ok"] else "empty", items=len(result["items"]))
            return result

        self._stage(run, "mine", state="running", done=0, total=len(sites), ok=0)
        done = ok = 0
        with ThreadPoolExecutor(min(config.WORKERS, 8)) as ex:
            futures = [ex.submit(fetch_site, s) for s in sites]
            for f in as_completed(futures):
                if self.stopped.is_set():
                    for pending in futures: pending.cancel()
                    break
                r = f.result(); done += 1; ok += bool(r["ok"])
                report = {"id": r["id"], "name": r["name"], "ok": r["ok"], "items": len(r["items"]), "new": 0}
                with self.lock:
                    run["mine"].append(report)
                save_part(r["items"], report)
                self._stage(run, "mine", done=done, ok=ok)
                workflow.note(done=done, usable=ok)
        self._stage(run, "mine", state="error" if sites and not ok else "warn" if ok < len(sites) else "done")
        return batches, {}

    def boot(self):
        self.enrichment.start()
        start_scheduler(self)

    def close(self):
        self.stopped.set()
        with self.schedule_changed:
            self.schedule_changed.notify_all()
        self.enrichment.close()
        deadline = time.monotonic() + 30
        for thread in self.threads:
            thread.join(max(0, deadline - time.monotonic()))


def start_scheduler(engine):
    """Start a new countdown when the current collection finishes."""
    if not config.SCHEDULE.get("enabled") or config.OFFLINE: return
    engine.schedule_interval = max(60, int(config.SCHEDULE.get("every_seconds", config.SCHEDULE.get("every_minutes", 1) * 60)))
    engine.next_refresh_at = time.time() + 5

    def loop():
        while not engine.stopped.is_set():
            with engine.schedule_changed:
                while not engine.stopped.is_set() and (engine.busy or engine.next_refresh_at > time.time()):
                    delay = None if engine.busy else max(0, engine.next_refresh_at - time.time())
                    engine.schedule_changed.wait(delay)
            if engine.stopped.is_set():
                return
            try:
                engine.start("schedule")
            except Exception:
                log.exception("Could not start scheduled News collection")

    thread = threading.Thread(target=loop, daemon=True)
    engine.threads.append(thread)
    thread.start()
