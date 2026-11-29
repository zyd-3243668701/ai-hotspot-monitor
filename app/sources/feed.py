# -*- coding: utf-8 -*-
"""RSS 流式源：拉取 feed 最新条目，按监控关键词 + AI 词表本地过滤（kind=stream）。

stream 源不按关键词搜索，而是"拉全量 + 过滤"，覆盖时效性强的新闻类信源。
"""
from __future__ import annotations

import re
import urllib.request

import feedparser

from app.models import RawItem
from app.sources.base import Source
from app.sources.filter import load_words, match_keyword, match_reason

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36"
_TAG_RE = re.compile(r"<[^>]+>")
_SPACE_RE = re.compile(r"\s+")


def _clean_html(text: str) -> str:
    return _SPACE_RE.sub(" ", _TAG_RE.sub(" ", text or "")).strip()


class FeedSource(Source):
    kind = "stream"

    def __init__(self, name: str, display_name: str, url: str, lang: str = "zh",
                 max_items: int = 30, timeout: int = 15) -> None:
        self.name = name
        self.display_name = display_name
        self.url = url
        self.lang = lang
        self.max_items = max_items
        self.timeout = timeout

    def search(self, keyword: str, limit: int = 20) -> list[RawItem]:
        # stream 源不走关键词搜索
        return []

    def fetch_stream(self, keywords: list[str], limit: int = 10) -> list[RawItem]:
        words = load_words()
        req = urllib.request.Request(self.url, headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=self.timeout) as resp:
            raw = resp.read()
        parsed = feedparser.parse(raw)
        out: list[RawItem] = []
        for entry in parsed.entries[: self.max_items]:
            title = _clean_html(entry.get("title", ""))
            summary = _clean_html(entry.get("summary") or entry.get("description") or "")
            url = entry.get("link", "")
            if not title or not url:
                continue
            reason = match_reason(title, summary, keywords, words)
            if not reason:
                continue
            published = ""
            if entry.get("published_parsed"):
                from datetime import datetime, timezone

                st = entry.published_parsed
                published = datetime(*st[:6], tzinfo=timezone.utc).isoformat(timespec="seconds")
            out.append(RawItem(
                keyword=match_keyword(title, summary, keywords),
                source=self.name,
                title=title[:200],
                summary=summary[:500],
                url=url,
                published_at=published,
                source_meta={"lang": self.lang, "feed": self.url, "entry_reason": reason},
            ))
            if len(out) >= limit:
                break
        return out
