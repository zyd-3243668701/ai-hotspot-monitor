# -*- coding: utf-8 -*-
"""流式源本地过滤与进入原因判定。

两种模式：
- 普通模式（关键词不含 AI安全/AI治理）：A/B 词表 + 关键词命中即进（AI 热点收集默认）
- 治理模式（关键词含 AI安全/AI治理）：E1 命中即进；E2 治理需与 T123 重大信号共现；
  A/B 单独不放行（避免泛 AI 新闻混入治理监控）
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

_HIT_GROUPS = ("A", "B")                 # 普通模式命中即进
_GOV_GROUP = "E2"                        # 治理词：仅治理模式下需配 T123
_SIGNAL_GROUP = "T123"
# 治理模式触发词：监控关键词含这些词时启用 E1 安全与 E2+T123 治理分级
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
    """监控关键词含「AI安全/AI治理」等治理类词时，启用治理分级。"""
    for kw in keywords:
        if kw and kw.lower().replace(" ", "") in GOVERNANCE_KEYWORDS:
            return True
    return False


def _signal_hit(text: str, words: dict) -> bool:
    """治理重大信号：E2 治理词 与 T123 信号词共现。"""
    if words.get(_GOV_GROUP) and words.get(_SIGNAL_GROUP):
        return text_hits_any(text, words[_GOV_GROUP]) and text_hits_any(text, words[_SIGNAL_GROUP])
    return False


def match_reason(title: str, summary: str, keywords: list[str], words: dict) -> str:
    """返回条目进入管道的原因：keyword / A / B / E1 / E2+T123；不进返回空串。"""
    text = (title + " " + summary).lower()
    if governance_mode(keywords):
        # 治理模式：E1 安全命中即进；治理内容需 E2+T123；A/B 单独不放行
        if words.get("E1") and text_hits_any(text, words["E1"]):
            return "E1"
        if _signal_hit(text, words):
            return "E2+T123"
        return ""
    # 普通模式：关键词优先，其次 A/B 词表
    for kw in keywords:
        if kw and kw.lower() in text:
            return "keyword"
    for g in _HIT_GROUPS:
        if words.get(g) and text_hits_any(text, words[g]):
            return g
    return ""


def should_include(title: str, summary: str, keywords: list[str], words: dict) -> bool:
    return bool(match_reason(title, summary, keywords, words))


def match_keyword(title: str, summary: str, keywords: list[str]) -> str:
    """返回命中的监控关键词；无命中返回空串（仅词表命中）。"""
    text = (title + " " + summary).lower()
    for kw in keywords:
        if kw and kw.lower() in text:
            return kw
    return ""
