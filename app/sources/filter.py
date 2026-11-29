# -*- coding: utf-8 -*-
"""流式源本地过滤：命中监控关键词 OR 命中 AI 通用词表（分层）。

分组规则：
- A / B / E1：命中即进
- E2（治理）：需同时命中 T123（重大信号）才进
- C / D：默认不参与触发（可选开关，未接入）

英文词用「前后非小写字母」边界匹配，避免 "AI" 误命中 brain/email；中文词子串匹配。
"""
from __future__ import annotations

import re
import tomllib
from functools import lru_cache
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent.parent
WORDS_FILE = BASE_DIR / "config" / "filter_words.toml"

# 需要词边界保护的超短英文词（子串匹配易误伤）
_BOUNDARY_WORDS = {"ai"}

_HIT_GROUPS = ("A", "B", "E1")          # 命中即进
_GOV_GROUP = "E2"                        # 需配 T123
_SIGNAL_GROUP = "T123"


@lru_cache(maxsize=1)
def load_words(path: str | None = None) -> dict[str, list[str]]:
    p = Path(path) if path else WORDS_FILE
    if not p.exists():
        return {}
    with p.open("rb") as fh:
        raw = tomllib.load(fh)
    out: dict[str, list[str]] = {}
    for group, data in raw.items():
        out[group] = [w.strip().lower() for w in data.get("words", []) if w.strip()]
    return out


def _word_hit(text: str, word: str) -> bool:
    if word in _BOUNDARY_WORDS:
        return bool(re.search(r"(?<![a-z])ai(?![a-z])", text))
    return word in text


def text_hits_any(text: str, words: list[str]) -> bool:
    return any(_word_hit(text, w) for w in words)


def should_include(title: str, summary: str, keywords: list[str], words: dict) -> bool:
    """决定一条流式内容是否进入管道。"""
    text = (title + " " + summary).lower()
    # 1) 命中任一监控关键词
    for kw in keywords:
        if kw and kw.lower() in text:
            return True
    # 2) A/B/E1 命中即进
    for g in _HIT_GROUPS:
        if words.get(g) and text_hits_any(text, words[g]):
            return True
    # 3) E2 治理 + T123 重大信号共现
    if words.get(_GOV_GROUP) and words.get(_SIGNAL_GROUP):
        if text_hits_any(text, words[_GOV_GROUP]) and text_hits_any(text, words[_SIGNAL_GROUP]):
            return True
    return False


def match_keyword(title: str, summary: str, keywords: list[str]) -> str:
    """返回命中的监控关键词；无命中返回空串（仅词表命中）。"""
    text = (title + " " + summary).lower()
    for kw in keywords:
        if kw and kw.lower() in text:
            return kw
    return ""
