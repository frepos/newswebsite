"""Serve the standalone News Reader API and built web app."""
import asyncio
import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .identity import Identity, build_auth
from .router import create_router

ROOT = Path(__file__).resolve().parents[2]


def data_path():
    return Path(os.getenv("NEWSREADER_DATA") or ROOT / "data")


def create_app(data_dir=None, auto_start=True):
    data = Path(data_dir) if data_dir is not None else data_path()
    data.mkdir(parents=True, exist_ok=True)
    identity = Identity(data / "identity.sqlite")
    identity.bootstrap(
        os.getenv("NEWSREADER_ADMIN_USER"),
        os.getenv("NEWSREADER_ADMIN_PASSWORD"),
    )
    auth, current_user = build_auth(identity)
    reports = create_router(current_user, str(data / "newsreader" / "reports.sqlite"))
    engine = reports.engine

    @asynccontextmanager
    async def lifespan(_app):
        try:
            if auto_start:
                try:
                    await asyncio.to_thread(engine.boot)
                except Exception:
                    logging.getLogger(__name__).exception("News collection startup failed")
            yield
        finally:
            await asyncio.to_thread(engine.close)

    app = FastAPI(title="Iran News", lifespan=lifespan)
    app.state.newsreader = engine

    @app.middleware("http")
    async def request_policy(request: Request, call_next):
        is_api = request.url.path.startswith("/api/")
        if is_api and request.method not in {"GET", "HEAD", "OPTIONS"}:
            origin = request.headers.get("origin")
            if request.headers.get("x-onei-client") != "1":
                return JSONResponse({"detail": "csrf"}, status_code=403)
            if origin and origin.rstrip("/") != str(request.base_url).rstrip("/"):
                return JSONResponse({"detail": "csrf_origin"}, status_code=403)
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        if is_api:
            response.headers["Cache-Control"] = "no-store"
        return response

    app.include_router(auth)
    app.include_router(reports)

    @app.get("/health")
    def health():
        return {"ok": True, "service": "irannews"}

    dist = ROOT / "web" / "dist"
    if (dist / "index.html").is_file():
        app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")
        app.mount("/icons", StaticFiles(directory=dist / "icons"), name="icons")

    @app.get("/")
    @app.get("/index.html")
    @app.get("/newsreader")
    @app.get("/newsreader/")
    @app.get("/newsreader/saved")
    @app.get("/newsreader/read/{report_id}")
    def web_page(report_id: str | None = None):
        index = dist / "index.html"
        if not index.is_file():
            raise HTTPException(503, "Build the frontend with npm run build")
        return FileResponse(index, headers={"Cache-Control": "no-cache"})

    @app.get("/{filename}")
    def web_file(filename: str):
        if filename not in {"favicon.svg", "vazirmatn.ttf", "manifest.webmanifest", "sw.js"}:
            raise HTTPException(404, "not_found")
        path = dist / filename
        if not path.is_file():
            raise HTTPException(404, "not_found")
        return FileResponse(path, headers={"Cache-Control": "no-cache"})

    return app
