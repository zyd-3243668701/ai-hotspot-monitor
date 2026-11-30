# -*- coding: utf-8 -*-
"""Web 服务：FastAPI + 静态托管（web/dist）+ 调度器（lifespan 内启停）。

API 与页面同进程：后端 Python + FastAPI，前端 React/Vite/Tailwind 构建产物由本服务托管。
"""
from __future__ import annotations

import threading
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from app.config import settings
from app.logger import logger
from app.scheduler import ScanScheduler
from app.storage import Storage

BASE_DIR = Path(__file__).resolve().parent.parent
WEB_DIST = BASE_DIR / "web" / "dist"

storage = Storage()
scheduler: ScanScheduler | None = None
_last_run: dict = {"running": False, "result": None, "error": None}


@asynccontextmanager
async def lifespan(_app: FastAPI):
    global scheduler
    scheduler = ScanScheduler(settings)
    scheduler.start()
    logger.log(step="web.start", scan_enabled=settings.get("scan.enabled"))
    yield
    if scheduler is not None:
        scheduler.stop()


app = FastAPI(title="AI 热点监控", version="0.1.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])


class KeywordIn(BaseModel):
    word: str


class ScanIn(BaseModel):
    enabled: bool


@app.get("/api/health")
def health() -> dict:
    return {"ok": True, "items": len(storage.list_items(limit=1)), "version": "0.1.0"}


@app.get("/api/items")
def list_items(verdict: str | None = None, keyword: str | None = None,
               source: str | None = None, sort: str = "score",
               limit: int = Query(100, le=500)) -> dict:
    items = storage.list_items(verdict=verdict or None, keyword=keyword or None,
                               source=source or None, limit=limit, order=sort)
    return {"items": items}


@app.get("/api/items/{item_id}")
def get_item(item_id: str) -> dict:
    rec = storage.get_item(item_id)
    if not rec:
        raise HTTPException(404, "not found")
    return rec


@app.get("/api/sources")
def list_sources() -> dict:
    rows = storage._conn.execute("SELECT DISTINCT source FROM items ORDER BY source").fetchall()
    return {"sources": [r["source"] for r in rows]}


@app.get("/api/keywords")
def list_keywords() -> dict:
    return {"keywords": storage.list_keywords()}


@app.post("/api/keywords")
def add_keyword(body: KeywordIn) -> dict:
    import json as _json

    word = body.word.strip()
    if not word:
        raise HTTPException(400, "empty keyword")
    storage.upsert_keywords([word])
    # 同步生成关键词专属审核层（失败不阻塞添加）
    try:
        from app.audit_layer import generate_layer

        layer = generate_layer(word, base_url=settings.ai_base_url(),
                               api_key=settings.ai_api_key(),
                               model=settings.ai_model(),
                               timeout=int(settings.get("ai.request_timeout", 90) or 90))
        storage.set_keyword_layer(word, layer)
        logger.log(step="web.audit_layer.generated", word=word)
    except Exception as exc:  # noqa: BLE001
        logger.log(step="web.audit_layer.error", word=word, error=str(exc))
    logger.log(step="web.keyword.add", word=word)
    return {"ok": True, "word": word}


@app.delete("/api/keywords/{word}")
def delete_keyword(word: str) -> dict:
    storage.delete_keyword(word)
    logger.log(step="web.keyword.delete", word=word)
    return {"ok": True}


@app.post("/api/run")
def trigger_run() -> dict:
    if _last_run.get("running"):
        return {"started": False, "reason": "already_running"}
    _last_run["running"] = True
    _last_run["error"] = None

    def worker() -> None:
        try:
            from app.pipeline.runner import run_pipeline

            result = run_pipeline(trigger="web", settings=settings)
            _last_run["result"] = result
            logger.log(step="web.run.done", **{k: v for k, v in result.items() if not isinstance(v, list)})
        except Exception as exc:  # noqa: BLE001
            _last_run["error"] = str(exc)
            logger.log(step="web.run.error", error=str(exc))
        finally:
            _last_run["running"] = False

    threading.Thread(target=worker, daemon=True).start()
    return {"started": True}


@app.get("/api/runs")
def runs() -> dict:
    return {"runs": storage.list_runs(10), "last": _last_run}


@app.get("/api/scan")
def scan_status() -> dict:
    return {
        "enabled": settings.get("scan.enabled", True),
        "interval_hours": settings.get("scan.interval_hours", 48),
        "db_enabled": storage.get_setting("scan.enabled"),
    }


@app.post("/api/scan")
def set_scan(body: ScanIn) -> dict:
    storage.set_setting("scan.enabled", "true" if body.enabled else "false")
    logger.log(step="web.scan.set", enabled=body.enabled)
    return {"ok": True, "enabled": body.enabled}


if WEB_DIST.exists():
    app.mount("/", StaticFiles(directory=str(WEB_DIST), html=True), name="web")
else:

    @app.get("/")
    def no_frontend() -> dict:
        return {"msg": "前端未构建：cd web && npm install && npm run build 后重启"}
