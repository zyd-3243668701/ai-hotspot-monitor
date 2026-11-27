# -*- coding: utf-8 -*-
"""按配置启用信息源。"""
from __future__ import annotations

from app.config import Settings
from app.sources.base import Source
from app.sources.github import GitHubSource
from app.sources.google_news import GoogleNewsSource
from app.sources.hackernews import HackerNewsSource


def build_sources(settings: Settings) -> list[Source]:
    flags = settings.get("sources") or {}
    out: list[Source] = []
    if flags.get("google_news", False):
        out.append(GoogleNewsSource(timeout=settings.get("sources.timeout", 15) or 15))
    if flags.get("hackernews", True):
        out.append(HackerNewsSource(timeout=settings.get("sources.timeout", 15) or 15))
    if flags.get("github", True):
        out.append(GitHubSource(timeout=settings.get("sources.timeout", 15) or 15))
    # 预留：arxiv 开关为 true 时在此接入
    return out
