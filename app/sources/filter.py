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

_HIT_GROUPS = ("A", "B")                # 普通模式命中即进（AI 热点收集默认启用）
_GOV_GROUPS = ("A", "B", "E1")          # 治理模式额外启用 E1（AI 安全命中即进）
_GOV_GROUP = "E2"                        # 治理词：仅治理模式下需配 T123
_SIGNAL_GROUP = "T123"
# 治理模式触发词：监控关键词含这些词时才启用 E1 安全与 E2+T123 治理分级
GOVERNANCE_KEYWORDS = ("ai安全", "ai治理", "人工智能安全", "人工智能治理")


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


def governance_mode(keywords: list[str]) -> bool:
    """监控关键词含「AI安全/AI治理」等治理类词时，启用治理重大信号分级。"""
    for kw in keywords:
        if kw and kw.lower().replace(" ", "") in GOVERNANCE_KEYWORDS:
            return True
    return False


def _signal_hit(text: str, words: dict) -> bool:
    """治理重大信号：E2 治理词 与 T123 信号词共现。"""
    if words.get(_GOV_GROUP) and words.get(_SIGNAL_GROUP):
        return text_hits_any(text, words[_GOV_GROUP]) and text_hits_any(text, words[_SIGNAL_GROUP])
    return False


def should_include(title: str, summary: str, keywords: list[str], words: dict) -> bool:
    """决定一条流式内容是否进入管道。

    两种模式：
    - 普通模式（关键词不含 AI安全/AI治理）：A/B + 关键词命中即进；E1/E2 治理筛选不触发
    - 治理模式（关键词含 AI安全/AI治理，专门优化）：
      * A/B/E1 命中即进（E1 AI 安全不设重大门；用户长期挂 AI安全 关键词使其持续生效）
      * 治理内容（含命中「AI治理」关键词本身）必须与 T123 重大信号共现才进（重大才展示）
    """
    text = (title + " " + summary).lower()
    gov = governance_mode(keywords)
    # 1) A/B 命中即进（两种模式都生效）
    for g in _HIT_GROUPS:
        if words.get(g) and text_hits_any(text, words[g]):
            return True
    # 2) 关键词命中
    kw_hit = any(kw and kw.lower() in text for kw in keywords)
    if kw_hit:
        if gov:
            # 治理模式下：E1 安全命中即进；否则需过重大信号门
            if words.get("E1") and text_hits_any(text, words["E1"]):
                return True
            return _signal_hit(text, words)
        return True
    # 3) 治理模式：E1 命中即进；E2+T123 重大信号才进
    if gov:
        if words.get("E1") and text_hits_any(text, words["E1"]):
            return True
        return _signal_hit(text, words)
    return False


def match_keyword(title: str, summary: str, keywords: list[str]) -> str:
    """返回命中的监控关键词；无命中返回空串（仅词表命中）。"""
    text = (title + " " + summary).lower()
    for kw in keywords:
        if kw and kw.lower() in text:
            return kw
    return ""
