# -*- coding: utf-8 -*-
"""按配置启用信息源（search 源 + stream 源）。"""
from __future__ import annotations

from app.config import Settings
from app.sources.base import Source
from app.sources.bilibili import BiliBiliSource
from app.sources.feed import FeedSource
from app.sources.github import GitHubSource
from app.sources.google_news import GoogleNewsSource
from app.sources.hackernews import HackerNewsSource
from app.sources.htmlsite import HtmlSiteSource
from app.sources.juejin import JuejinSource
from app.sources.models import HfMirrorSource, OpenRouterSource


def build_sources(settings: Settings) -> list[Source]:
    flags = settings.get("sources") or {}
    out: list[Source] = []

    # ---- search 源（按关键词搜索） ----
    if flags.get("google_news", False):
        out.append(GoogleNewsSource(timeout=settings.get("sources.timeout", 15) or 15))
    if flags.get("hackernews", True):
        out.append(HackerNewsSource(timeout=settings.get("sources.timeout", 15) or 15))
    if flags.get("github", True):
        out.append(GitHubSource(timeout=settings.get("sources.timeout", 15) or 15,
                                limit=settings.get("sources.github_limit", 8) or 8,
                                min_stars=settings.get("sources.github_min_stars", 5) or 0,
                                new_projects=settings.get("sources.github_new_projects", True)))
    if flags.get("bilibili", True):
        out.append(BiliBiliSource(timeout=settings.get("sources.timeout", 15) or 15))
    if flags.get("juejin", True):
        out.append(JuejinSource(timeout=settings.get("sources.timeout", 15) or 15))

    # ---- stream 源：RSS 新闻 ----
    if flags.get("feeds", True):
        per_feed = settings.get("feeds.limit_per_feed", 30) or 30
        for f in settings.get("feeds.items") or []:
            if not f.get("enabled", True):
                continue
            out.append(FeedSource(
                name=f.get("name", "feed"),
                display_name=f.get("display_name", f.get("name", "feed")),
                url=f.get("url", ""),
                lang=f.get("lang", "zh"),
                max_items=int(per_feed),
            ))

    # ---- stream 源：模型发布信号 ----
    if flags.get("models", True):
        if settings.get("models.hf_mirror", True):
            out.append(HfMirrorSource())
        if settings.get("models.openrouter", True):
            out.append(OpenRouterSource())

    # ---- stream 源：HTML 站点 ----
    if flags.get("htmlsites", True):
        per_site = settings.get("htmlsites.limit_per_site", 40) or 40
        for h in settings.get("htmlsites.items") or []:
            if not h.get("enabled", True):
                continue
            out.append(HtmlSiteSource(
                name=h.get("name", "site"),
                display_name=h.get("display_name", h.get("name", "site")),
                url=h.get("url", ""),
                lang=h.get("lang", "zh"),
                date_regex=h.get("date_regex"),
                max_items=int(per_site),
            ))
    return out
