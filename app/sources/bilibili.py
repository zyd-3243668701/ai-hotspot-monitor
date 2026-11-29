# -*- coding: utf-8 -*-
"""B站视频搜索 API 源（免费、无 key、无需登录）。"""
from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone

from app.models import RawItem
from app.sources.base import Source

API = "https://api.bilibili.com/x/web-interface/search/type"
_TAG_RE = re.compile(r"<[^>]+>")


class BiliBiliSource(Source):
    name = "bilibili"
    display_name = "B站视频"
    kind = "search"

    def __init__(self, timeout: int = 15) -> None:
        self.timeout = timeout

    def search(self, keyword: str, limit: int = 20) -> list[RawItem]:
        query = urllib.parse.urlencode({"search_type": "video", "keyword": keyword, "page": 1})
        url = f"{API}?{query}"
        req = urllib.request.Request(url, headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            "Referer": "https://www.bilibili.com/",
            "Origin": "https://www.bilibili.com",
            "Accept": "application/json, text/plain, */*",
        })
        data = None
        for attempt in range(2):  # 412 风控偶发，重试一次
            try:
                with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                break
            except urllib.error.HTTPError as exc:
                if exc.code == 412 and attempt == 0:
                    time.sleep(0.8)
                    continue
                raise
        assert data is not None
        if data.get("code") != 0:
            raise RuntimeError(f"B站 API 错误: {data.get('code')} {data.get('message')}")
        items: list[RawItem] = []
        for it in (data.get("data") or {}).get("result", [])[:limit]:
            title = _TAG_RE.sub("", it.get("title", "") or "").strip()
            if not title:
                continue
            pubdate = it.get("pubdate") or 0
            published = datetime.fromtimestamp(pubdate, tz=timezone.utc).isoformat(timespec="seconds") if pubdate else ""
            author = it.get("author", "")
            play = it.get("play", 0)
            desc = (it.get("description") or "").strip()[:200]
            summary = desc or f"UP主 {author} · 播放 {play}"
            items.append(RawItem(
                keyword=keyword,
                source=self.name,
                title=title[:200],
                summary=summary,
                url=(it.get("arcurl") or "").replace("http://", "https://"),
                published_at=published,
                source_meta={"author": author, "play": play, "bvid": it.get("bvid", "")},
            ))
        return items
