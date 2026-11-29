# -*- coding: utf-8 -*-
"""HTML 站点流式源：抓服务端渲染的列表页，提取「标题+链接」，按词表过滤。

适合网信办 / 安全内参 / METR / Apollo / Redwood / CAIS / AISI / EU / NIST / 斯坦福 HAI
等无 RSS 但服务端渲染的站点（区别于 SPA 空壳）。
"""
from __future__ import annotations

import re
import urllib.request
from urllib.parse import urljoin

from app.models import RawItem
from app.sources.base import Source
from app.sources.filter import load_words, match_keyword, match_reason

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36"
_TAG_RE = re.compile(r"<[^>]+>")
_SCRIPT_RE = re.compile(r"<script.*?</script>|<style.*?</style>", re.S | re.I)
_SPACE_RE = re.compile(r"\s+")
_NAV_WORDS = {
    "首页", "登录", "注册", "关于", "联系我们", "更多", "搜索", "上一页", "下一页", "English",
    "Sign in", "About", "Contact", "More", "Home", "Subscribe", "Menu", "搜索", "返回",
    "©", "Copyright", "ICP", "友情链接", "网站地图", "设为首页", "加入收藏",
}
_STRIP_WORDS = {"首页", "评论", "阅读", "分享", "点赞", "标签", "作者", "来源"}
_DATE_RES = [
    re.compile(r"(20\d{2})[-/.年](\d{1,2})[-/.月](\d{1,2})日?"),
    re.compile(r"(\d{1,2})[-/](\d{1,2})[-/](20\d{2})"),
]


def _extract_date(text: str) -> str:
    """从文本提取日期，规范为 YYYY-MM-DD；找不到返回空串。"""
    for rx in _DATE_RES:
        m = rx.search(text or "")
        if m:
            y, mo, d = m.groups()
            try:
                return f"{int(y):04d}-{int(mo):02d}-{int(d):02d}"
            except ValueError:
                continue
    return ""


def _clean_anchor(raw: str) -> str:
    raw = _SCRIPT_RE.sub(" ", raw or "")
    raw = _TAG_RE.sub(" ", raw)
    raw = raw.replace("&nbsp;", " ").replace("&amp;", "&").replace("&quot;", '"')
    return _SPACE_RE.sub(" ", raw).strip()


class HtmlSiteSource(Source):
    kind = "stream"

    def __init__(self, name: str, display_name: str, url: str, lang: str = "zh",
                 date_regex: str | None = None, max_items: int = 40,
                 timeout: int = 15, min_title_len: int = 8) -> None:
        self.name = name
        self.display_name = display_name
        self.url = url
        self.lang = lang
        self.date_regex = re.compile(date_regex) if date_regex else None
        self.max_items = max_items
        self.timeout = timeout
        self.min_title_len = min_title_len

    def search(self, keyword: str, limit: int = 20) -> list[RawItem]:
        return []

    def fetch_stream(self, keywords: list[str], limit: int = 8) -> list[RawItem]:
        words = load_words()
        req = urllib.request.Request(self.url, headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=self.timeout) as resp:
            html = resp.read().decode("utf-8", "replace")
        links = re.findall(r'<a[^>]+href=["\']([^"\'#]+)["\'][^>]*>(.*?)</a>', html, re.S)
        out: list[RawItem] = []
        seen: set[str] = set()
        for href, anchor_raw in links:
            href = href.strip()
            if not href or href.startswith(("javascript:", "#", "mailto:")):
                continue
            title = _clean_anchor(anchor_raw)
            if len(title) < self.min_title_len or len(title) > 160:
                continue
            if title in _NAV_WORDS or any(len(w) > 1 and w in title for w in ("登录", "注册", "网站地图", "友情链接")):
                continue
            for w in _STRIP_WORDS:
                title = title.replace(w, "")
            title = _SPACE_RE.sub(" ", title).strip()
            if len(title) < self.min_title_len:
                continue
            reason = match_reason(title, "", keywords, words)
            if not reason:
                continue
            url = urljoin(self.url, href)
            if url in seen:
                continue
            seen.add(url)
            published = ""
            if self.date_regex:
                m = self.date_regex.search(title + " " + anchor_raw)
                if m:
                    published = m.group(0)
            else:
                published = _extract_date(title + " " + anchor_raw)
            out.append(RawItem(
                keyword=match_keyword(title, "", keywords),
                source=self.name,
                title=title[:200],
                summary="",
                url=url,
                published_at=published,
                source_meta={"lang": self.lang, "site": self.url, "entry_reason": reason},
            ))
            if len(out) >= limit * 2:
                break
        return out[:limit]
