# -*- coding: utf-8 -*-
"""掘金搜索 API 源（免费、无 key）。覆盖大量同步发布的技术/AI 文章（含公众号内容转载）。"""
from __future__ import annotations

import json
import urllib.parse
import urllib.request
from datetime import datetime, timezone

from app.models import RawItem
from app.sources.base import Source

API = "https://api.juejin.cn/search_api/v1/search"


class JuejinSource(Source):
    name = "juejin"
    display_name = "掘金"
    kind = "search"

    def __init__(self, timeout: int = 15) -> None:
        self.timeout = timeout

    def search(self, keyword: str, limit: int = 20) -> list[RawItem]:
        query = urllib.parse.urlencode({"query": keyword, "id_type": 0})
        url = f"{API}?{query}"
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 Chrome/120.0"})
        with urllib.request.urlopen(req, timeout=self.timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        payload = data.get("data") or []
        # data 是 list，每个元素含 result_model（dict 或 list）
        raw_items: list[dict] = []
        for item in payload:
            if not isinstance(item, dict):
                continue
            rm = item.get("result_model")
            if isinstance(rm, dict):
                raw_items.append(rm)
            elif isinstance(rm, list):
                raw_items.extend(rm)
        items: list[RawItem] = []
        for hit in raw_items[:limit]:
            info = hit.get("article_info") or hit
            title = (info.get("title") or "").strip()
            if not title:
                continue
            def _to_int(v) -> int:
                try:
                    return int(v)
                except (TypeError, ValueError):
                    return 0

            ctime = _to_int(info.get("ctime"))
            published = datetime.fromtimestamp(ctime, tz=timezone.utc).isoformat(timespec="seconds") if ctime else ""
            article_id = str(info.get("article_id") or "")
            url = info.get("article_url") or (f"https://juejin.cn/post/{article_id}" if article_id else "")
            if not url:
                continue
            brief = (info.get("brief_content") or "").strip()[:300]
            view = _to_int(info.get("view_count"))
            items.append(RawItem(
                keyword=keyword,
                source=self.name,
                title=title[:200],
                summary=brief or f"浏览量 {view}",
                url=url,
                published_at=published,
                source_meta={"view_count": view, "article_id": article_id},
            ))
        return items
