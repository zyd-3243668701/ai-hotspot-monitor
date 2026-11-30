# -*- coding: utf-8 -*-
"""GitHub Search API 源（免费、无 key）。

双通道搜索：
- updated 通道：最近活跃的仓库（新动态）
- stars 通道：近 7 天创建且 star 达标的新项目（"新模型/新工具发布"信号）

注意：GitHub 未认证 API 限流 10 次/分钟（search 端点独立配额）。
每关键词 2 次请求，默认 2 关键词 = 4 次/轮，安全。
"""
from __future__ import annotations

import json
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

from app.models import RawItem
from app.sources.base import Source

API = "https://api.github.com/search/repositories"


class GitHubSource(Source):
    name = "github"
    display_name = "GitHub Search"

    def __init__(self, timeout: int = 15, limit: int = 20, min_stars: int = 0,
                 new_projects: bool = True) -> None:
        self.timeout = timeout
        self.limit = limit
        self.min_stars = min_stars
        self.new_projects = new_projects

    def search(self, keyword: str, limit: int = 20) -> list[RawItem]:
        limit = limit or self.limit
        # 新项目通道优先（"最新模型/工具发布"信号更强），再补充最近活跃通道
        channels: list[tuple[str, str, int]] = []
        if self.new_projects:
            since = (datetime.now(timezone.utc) - timedelta(days=7)).strftime("%Y-%m-%d")
            new_q = f"{keyword} created:>={since}"
            if self.min_stars > 0:
                new_q += f" stars:>={self.min_stars}"
            channels.append(("stars", new_q, max(1, limit // 2)))
        channels.append(("updated", keyword, limit))
        out: list[RawItem] = []
        seen: set[str] = set()
        for sort_mode, q, per_page in channels:
            if sort_mode == "updated" and self.min_stars > 0:
                q = f"{q} stars:>={self.min_stars}"
            url = f"{API}?{urllib.parse.urlencode({'q': q, 'sort': sort_mode, 'order': 'desc', 'per_page': per_page})}"
            req = urllib.request.Request(url, headers={
                "User-Agent": "ai-hotspot-monitor/0.1",
                "Accept": "application/vnd.github+json",
            })
            try:
                with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                    body = json.loads(resp.read().decode("utf-8"))
            except Exception:  # noqa: BLE001 单通道失败不影响另一通道
                continue
            for repo in body.get("items", []):
                full_name = repo.get("full_name") or repo.get("name") or ""
                html_url = repo.get("html_url", "")
                if not full_name or not html_url or html_url in seen:
                    continue
                seen.add(html_url)
                stars = repo.get("stargazers_count", 0) or 0
                forks = repo.get("forks_count", 0) or 0
                language = repo.get("language") or "-"
                created_at = repo.get("created_at") or ""
                # summary 拼接热度信息：抓取失败时 AI 也有依据判断
                desc = (repo.get("description") or "").strip()
                summary = f"[stars={stars}, forks={forks}, lang={language}, created={created_at[:10]}] {desc}"
                out.append(RawItem(
                    keyword=keyword,
                    source=self.name,
                    title=full_name,
                    summary=summary,
                    url=html_url,
                    published_at=repo.get("updated_at") or "",
                    source_meta={
                        "stars": stars,
                        "forks": forks,
                        "language": language,
                        "owner": (repo.get("owner") or {}).get("login", ""),
                        "created_at": created_at,
                        "channel": "new-project" if sort_mode == "stars" else "updated",
                    },
                ))
        return out
