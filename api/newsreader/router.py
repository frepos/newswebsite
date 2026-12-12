"""Report collection and reading endpoints."""
import time
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, Field
from . import catalogue, config, db, feeds, queries
from .collect import Engine


class Sources(BaseModel):
    mine: list[str] = Field(max_length=200)


class Bookmark(BaseModel):
    on: bool


class Acknowledge(BaseModel):
    through: float = Field(ge=0, allow_inf_nan=False)


def create_router(get_user, path):
    router = APIRouter(prefix="/api/newsreader", tags=["newsreader"])
    engine = Engine(path)
    with db.connect(path) as c:
        catalogue.sync_outlets(c)

    def con():
        c = db.connect(path)
        try:
            yield c
        finally:
            c.close()

    def filters(start: float | None = Query(None, ge=0, allow_inf_nan=False),
                end: float | None = Query(None, ge=0, allow_inf_nan=False),
                through: float | None = Query(None, ge=0, allow_inf_nan=False),
                sources: str | None = Query(None, max_length=4000),
                topics: str = Query("", max_length=300), q: str = Query("", max_length=200)):
        selected = list(dict.fromkeys(topics.split(","))) if topics else []
        if any(t not in config.CATEGORIES or t == "top" for t in selected):
            raise HTTPException(422, "invalid_topic")
        if start is not None and end is not None and start >= end:
            raise HTTPException(422, "invalid_date_range")
        return dict(start=start, end=end, through=through,
                    sources=None if sources is None else [s for s in sources.split(",") if s], topics=selected, q=q)

    def call(func, *args, **kwargs):
        try:
            return func(*args, **kwargs)
        except ValueError as error:
            raise HTTPException(422, str(error)) from error

    @router.get("/reports")
    def reports(user=Depends(get_user), c=Depends(con), scope=Depends(filters),
                limit: int = Query(40, ge=1, le=80), offset: int = Query(0, ge=0),
                after: float | None = Query(None, ge=0, allow_inf_nan=False)):
        with c:
            c.execute("BEGIN")
            return call(feeds.reports, c, user["id"], limit=limit, offset=offset, after=after, **scope)

    @router.get("/reports/{aid}")
    def report(aid: str, user=Depends(get_user), c=Depends(con)):
        result = queries.article(c, user["id"], aid)
        if result is None:
            raise HTTPException(404, "report_not_found")
        return result

    @router.get("/reports/{aid}/related")
    def related(aid: str, user=Depends(get_user), c=Depends(con), scope=Depends(filters),
                order: Literal["newest", "oldest"] = "newest", limit: int = Query(40, ge=1, le=80), offset: int = Query(0, ge=0)):
        with c:
            c.execute("BEGIN")
            result = call(feeds.related, c, user["id"], aid, order=order, limit=limit, offset=offset, **scope)
            if result is None:
                raise HTTPException(404, "report_not_found")
            return result

    @router.get("/reports/{aid}/reader")
    def reader(aid: str, user=Depends(get_user), c=Depends(con)):
        art = report(aid, user, c)
        return engine.enrichment.report(c, art)

    @router.post("/reports/{aid}/reader/retry")
    def retry(aid: str, user=Depends(get_user), c=Depends(con)):
        return engine.enrichment.report(c, report(aid, user, c), retry=True)

    @router.put("/reports/{aid}/opened")
    def opened(aid: str, user=Depends(get_user), c=Depends(con)):
        report(aid, user, c)
        with c:
            c.execute("INSERT INTO report_open VALUES(?,?,?) ON CONFLICT(user_id,article_id) DO UPDATE SET changed=excluded.changed",
                      (user["id"], aid, time.time()))
        return {"ok": True}

    @router.put("/reports/{aid}/bookmark")
    def bookmark(aid: str, body: Bookmark, user=Depends(get_user), c=Depends(con)):
        report(aid, user, c)
        queries.set_favorite(c, user["id"], "article", aid, body.on)
        return {"saved": body.on}

    @router.get("/saved")
    def saved(user=Depends(get_user), c=Depends(con), limit: int = Query(40, ge=1, le=80), offset: int = Query(0, ge=0)):
        return feeds.saved(c, user["id"], limit=limit, offset=offset)

    @router.put("/reading/visit")
    def acknowledge(body: Acknowledge, user=Depends(get_user), c=Depends(con)):
        with c:
            c.execute("INSERT INTO news_visit VALUES(?,?) ON CONFLICT(user_id) DO UPDATE SET watermark=MAX(watermark,excluded.watermark)",
                      (user["id"], min(body.through, db.watermark(c))))
        return {"ok": True}

    @router.get("/sources")
    def sources(user=Depends(get_user), c=Depends(con)):
        return {"outlets": [o for o in queries.outlets(c, user["id"]) if o["default"]],
                "mine": queries.my_source_ids(c, user["id"]), "topics": [t for t in config.CATEGORIES if t != "top"]}

    @router.put("/sources")
    def set_sources(body: Sources, user=Depends(get_user), c=Depends(con)):
        valid = {r[0] for r in c.execute("SELECT id FROM outlet WHERE is_default=1")}
        if any(s not in valid for s in body.mine):
            raise HTTPException(422, "invalid_source")
        ids = list(dict.fromkeys(body.mine))
        queries.set_pref(c, user["id"], "my_sources", ids)
        return {"mine": ids}

    @router.get("/refresh")
    def status(user=Depends(get_user)):
        return engine.status(user["id"])

    @router.post("/refresh", status_code=202)
    def refresh(user=Depends(get_user)):
        return {"started": engine.start("manual")}

    @router.get("/media/{digest}")
    def media(digest: str, user=Depends(get_user), c=Depends(con)):
        image = engine.archive.read_image(c, digest)
        if image is None:
            raise HTTPException(404, "image_not_found")
        data, mime = image
        return Response(data, media_type=mime, headers={"Cache-Control": "private, max-age=86400", "X-Content-Type-Options": "nosniff"})

    router.engine = engine
    return router
