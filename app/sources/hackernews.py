# -*- coding: utf-8 -*-
"""Hacker News Algolia API 源（免费、无 key）。"""
from __future__ import annotations

import json
import urllib.parse
import urllib.request

from app.models import RawItem
from app.sources.base import Source

API_BASE = "https://hn.algolia.com/api/v1/search"


class HackerNewsSource(Source):
    name = "hackernews"
    display_name = "Hacker News"

    def __init__(self, timeout: int = 15) -> None:
        self.timeout = timeout

    def search(self, keyword: str, limit: int = 20) -> list[RawItem]:
        query = urllib.parse.urlencode({
            "query": keyword,
            "tags": "story",
            "hitsPerPage": limit,
        })
        url = f"{API_BASE}?{query}"
        req = urllib.request.Request(url, headers={"User-Agent": "ai-hotspot-monitor/0.1"})
        with urllib.request.urlopen(req, timeout=self.timeout) as resp:
            body = json.loads(resp.read().decode("utf-8"))
        items: list[RawItem] = []
        for hit in body.get("hits", []):
            title = (hit.get("title") or "").strip()
            if not title:
                continue
            url = hit.get("url") or f"https://news.ycombinator.com/item?id={hit.get('objectID', '')}"
            story_text = (hit.get("story_text") or "").strip()
            points = hit.get("points") or 0
            comments = hit.get("num_comments") or 0
            if story_text:
                summary = story_text[:400] + ("…" if len(story_text) > 400 else "")
            else:
                summary = f"{points} points / {comments} comments"
            items.append(RawItem(
                keyword=keyword,
                source=self.name,
                title=title,
                summary=summary,
                url=url,
                published_at=hit.get("created_at") or "",
                source_meta={
                    "object_id": hit.get("objectID", ""),
                    "points": points,
                    "num_comments": comments,
                    "author": hit.get("author") or "",
                },
            ))
        return items
