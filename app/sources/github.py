# -*- coding: utf-8 -*-
"""GitHub Search API 源（免费、无 key）。

注意：GitHub 未认证 API 限流 10 次/分钟（search 端点独立配额）。
本工具每轮每关键词只发 1 次请求，默认 2 关键词 = 2 次/轮，安全。
"""
from __future__ import annotations

import json
import urllib.parse
import urllib.request

from app.models import RawItem
from app.sources.base import Source

API = "https://api.github.com/search/repositories"


class GitHubSource(Source):
    name = "github"
    display_name = "GitHub Search"

    def __init__(self, timeout: int = 15, limit: int = 20, min_stars: int = 0) -> None:
        self.timeout = timeout
        self.limit = limit
        self.min_stars = min_stars

    def search(self, keyword: str, limit: int = 20) -> list[RawItem]:
        limit = limit or self.limit
        q = keyword
        if self.min_stars > 0:
            q = f"{keyword} stars:>={self.min_stars}"
        query = urllib.parse.urlencode({
            "q": q,
            "sort": "updated",
            "order": "desc",
            "per_page": limit,
        })
        url = f"{API}?{query}"
        req = urllib.request.Request(url, headers={
            "User-Agent": "ai-hotspot-monitor/0.1",
            "Accept": "application/vnd.github+json",
        })
        with urllib.request.urlopen(req, timeout=self.timeout) as resp:
            body = json.loads(resp.read().decode("utf-8"))
        items: list[RawItem] = []
        for repo in body.get("items", []):
            full_name = repo.get("full_name") or repo.get("name") or ""
            if not full_name:
                continue
            items.append(RawItem(
                keyword=keyword,
                source=self.name,
                title=full_name,
                summary=(repo.get("description") or "").strip(),
                url=repo.get("html_url", ""),
                published_at=repo.get("updated_at") or "",
                source_meta={
                    "stars": repo.get("stargazers_count", 0),
                    "language": repo.get("language") or "",
                    "owner": (repo.get("owner") or {}).get("login", ""),
                    "created_at": repo.get("created_at") or "",
                    "forks": repo.get("forks_count", 0),
                },
            ))
        return items
