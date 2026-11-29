# -*- coding: utf-8 -*-
"""模型发布信号源（stream）：hf-mirror 模型趋势 + OpenRouter 新模型。"""
from __future__ import annotations

import json
import urllib.request
from datetime import datetime, timezone

from app.models import RawItem
from app.sources.base import Source
from app.sources.filter import load_words, should_include

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120.0"


def _iso(ts) -> str:
    """兼容 int 时间戳与 ISO 字符串（hf-mirror createdAt 是字符串）。"""
    if not ts:
        return ""
    if isinstance(ts, (int, float)):
        return datetime.fromtimestamp(int(ts), tz=timezone.utc).isoformat(timespec="seconds")
    if isinstance(ts, str):
        try:
            return datetime.fromisoformat(ts.replace("Z", "+00:00")).isoformat(timespec="seconds")
        except ValueError:
            return ts[:19]
    return ""


class HfMirrorSource(Source):
    name = "hf-mirror"
    display_name = "HF 模型趋势"
    kind = "stream"

    def __init__(self, timeout: int = 15) -> None:
        self.timeout = timeout

    def fetch_stream(self, keywords: list[str], limit: int = 10) -> list[RawItem]:
        url = "https://hf-mirror.com/api/models?limit=50"
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=self.timeout) as resp:
            models = json.loads(resp.read().decode("utf-8"))
        models.sort(key=lambda m: m.get("trendingScore") or 0, reverse=True)
        words = load_words()
        out: list[RawItem] = []
        for m in models:
            model_id = m.get("id") or ""
            if not model_id:
                continue
            tags = " ".join(m.get("tags") or [])
            if not should_include(model_id, tags, keywords, words):
                continue
            out.append(RawItem(
                keyword="",
                source=self.name,
                title=model_id[:200],
                summary=(tags or "HF trending model")[:300],
                url=f"https://huggingface.co/{model_id}",
                published_at=_iso(m.get("createdAt")),
                source_meta={
                    "downloads": m.get("downloads", 0),
                    "likes": m.get("likes", 0),
                    "trendingScore": m.get("trendingScore", 0),
                    "pipeline_tag": m.get("pipeline_tag") or "",
                },
            ))
            if len(out) >= limit:
                break
        return out


class OpenRouterSource(Source):
    name = "openrouter"
    display_name = "OpenRouter 新模型"
    kind = "stream"

    def __init__(self, timeout: int = 15) -> None:
        self.timeout = timeout

    def fetch_stream(self, keywords: list[str], limit: int = 10) -> list[RawItem]:
        url = "https://openrouter.ai/api/v1/models"
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=self.timeout) as resp:
            models = json.loads(resp.read().decode("utf-8")).get("data", [])
        models.sort(key=lambda m: m.get("created") or 0, reverse=True)
        words = load_words()
        out: list[RawItem] = []
        for m in models:
            model_id = m.get("id") or ""
            if not model_id:
                continue
            desc = m.get("description") or ""
            if not should_include(model_id, desc, keywords, words):
                continue
            out.append(RawItem(
                keyword="",
                source=self.name,
                title=model_id[:200],
                summary=(desc or "")[:300],
                url=f"https://openrouter.ai/{model_id}",
                published_at=_iso(m.get("created")),
                source_meta={
                    "name": m.get("name") or "",
                    "context_length": m.get("context_length"),
                    "hf_id": m.get("hugging_face_id") or "",
                },
            ))
            if len(out) >= limit:
                break
        return out
