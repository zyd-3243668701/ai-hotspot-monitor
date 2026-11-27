# -*- coding: utf-8 -*-
"""Google News RSS 源（免费、无 key）。

说明：Google News RSS 为非官方接口，可能因网络/地域不可达；单源失败只降级，
不影响其它源（由调用方处理异常）。
"""
from __future__ import annotations

import re
import urllib.parse
import urllib.request
from datetime import datetime, timezone

import feedparser

from app.models import RawItem
from app.sources.base import Source

RSS_BASE = "https://news.google.com/rss/search"
_TAG_RE = re.compile(r"<[^>]+>")
_SPACE_RE = re.compile(r"\s+")


def _clean_html(text: str) -> str:
    text = _TAG_RE.sub(" ", text or "")
    return _SPACE_RE.sub(" ", text).strip()


def _to_iso(st) -> str:
    if not st:
        return ""
    return datetime(*st[:6], tzinfo=timezone.utc).isoformat(timespec="seconds")


def _split_source(title: str) -> tuple[str, str]:
    """Google News 标题形如「标题 - 来源名」，拆出标题与来源。"""
    for sep in (" - ", " – ", " — ", " | "):
        if sep in title:
            head, _, tail = title.rpartition(sep)
            if head.strip() and tail.strip():
                return head.strip(), tail.strip()
    return title.strip(), ""


class GoogleNewsSource(Source):
    name = "google_news"
    display_name = "Google News RSS"

    def __init__(self, timeout: int = 15) -> None:
        self.timeout = timeout

    def search(self, keyword: str, limit: int = 20) -> list[RawItem]:
        query = urllib.parse.urlencode({
            "q": keyword,
            "hl": "zh-CN",
            "gl": "CN",
            "ceid": "CN:zh-Hans",
        })
        url = f"{RSS_BASE}?{query}"
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (ai-hotspot-monitor)"})
        with urllib.request.urlopen(req, timeout=self.timeout) as resp:
            raw = resp.read()
        parsed = feedparser.parse(raw)
        if parsed.bozo and not parsed.entries:
            raise ValueError(f"RSS 解析失败: {parsed.bozo_exception}")
        items: list[RawItem] = []
        for entry in parsed.entries[:limit]:
            title, src_name = _split_source(entry.get("title", ""))
            if not title:
                continue
            description = _clean_html(entry.get("description", ""))
            if description.lower() == "no summary available":
                description = ""
            items.append(RawItem(
                keyword=keyword,
                source=self.name,
                title=title,
                summary=description,
                url=entry.get("link", ""),
                published_at=_to_iso(entry.get("published_parsed")),
                source_meta={"raw_title": entry.get("title", ""), "source_name": src_name, "guid": entry.get("id", "")},
            ))
        return items
