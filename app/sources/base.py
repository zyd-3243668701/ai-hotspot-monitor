# -*- coding: utf-8 -*-
"""信息源协议。

两类源：
- search 源（kind="search"）：按关键词搜索，实现 search(keyword)
- stream 源（kind="stream"）：拉全量 + 词表过滤，实现 fetch_stream(keywords)
"""
from __future__ import annotations

from abc import ABC, abstractmethod

from app.models import RawItem


class Source(ABC):
    name: str = "base"
    display_name: str = "Base"
    kind: str = "search"  # search | stream

    def search(self, keyword: str, limit: int = 20) -> list[RawItem]:
        """search 源：按关键词搜索。stream 源可不实现（用 fetch_stream）。"""
        raise NotImplementedError(f"{self.name} 不支持 search")

    def fetch_stream(self, keywords: list[str], limit: int = 20) -> list[RawItem]:
        """stream 源：拉全量内容，按关键词+词表过滤。"""
        raise NotImplementedError(f"{self.name} 不支持 fetch_stream")
