# -*- coding: utf-8 -*-
"""去重：URL 精确 + 标题相似度（SequenceMatcher + 字符集 Jaccard 兜底，对中文友好）。"""
from __future__ import annotations

import re
from difflib import SequenceMatcher

_NON_WORD_RE = re.compile(r"[^\w\u4e00-\u9fff]+")


def normalize_title(title: str) -> str:
    t = (title or "").lower()
    return _NON_WORD_RE.sub("", t).strip()


def title_similar(a: str, b: str, threshold: float = 0.85) -> bool:
    na, nb = normalize_title(a), normalize_title(b)
    if not na or not nb:
        return False
    if na == nb:
        return True
    if SequenceMatcher(None, na, nb).ratio() >= threshold:
        return True
    ta, tb = set(na), set(nb)
    union = len(ta | tb)
    return union > 0 and len(ta & tb) / union >= 0.7


def dedup(items: list, title_threshold: float = 0.85) -> tuple[list, dict[str, str]]:
    """按输入顺序保留首个；返回 (保留列表, {被去重 url: 保留 url})。

    同 URL 直接判重；标题相似度 ≥ 阈值判为同一事件转载。
    """
    kept: list = []
    dedup_of: dict[str, str] = {}
    kept_urls: dict[str, object] = {}
    for it in items:
        if it.url and it.url in kept_urls:
            dedup_of[it.url] = kept_urls[it.url].url  # type: ignore[attr-defined]
            continue
        dup: str | None = None
        for other in kept:
            if title_similar(it.title, other.title, title_threshold):
                dup = other.url  # type: ignore[attr-defined]
                break
        if dup:
            dedup_of[it.url] = dup
            continue
        kept_urls[it.url] = it
        kept.append(it)
    return kept, dedup_of
