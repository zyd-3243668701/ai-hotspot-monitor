# -*- coding: utf-8 -*-
"""数据模型与打分规则（权重/阈值默认值；实际值来自 config/config.toml）。"""
from __future__ import annotations

import hashlib
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone

DIMS = ["relevance", "novelty", "value", "timeliness", "credibility"]
WEIGHTS_DEFAULT = {
    "relevance": 0.30,
    "novelty": 0.25,
    "value": 0.25,
    "timeliness": 0.10,
    "credibility": 0.10,
}
DIM_NAMES = {
    "relevance": "相关性",
    "novelty": "信息增量",
    "value": "受众价值",
    "timeliness": "时效",
    "credibility": "信源",
}
PUSH_MIN = 7.0
REVIEW_MIN = 4.0
THRESHOLDS_DEFAULT = {
    "push_min": PUSH_MIN,
    "review_min": REVIEW_MIN,
    "notify_novelty_min": 7,
    "notify_timeliness_min": 6,
}


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def item_id_of(keyword: str, url: str) -> str:
    """条目唯一 id：keyword+URL 的 sha1 前 16 位。"""
    return hashlib.sha1(f"{keyword}|{url}".encode("utf-8")).hexdigest()[:16]


def weighted_total(scores: dict, weights: dict) -> float:
    return round(sum(float(scores.get(k, 0)) * float(weights.get(k, 0)) for k in DIMS), 2)


def verdict_of(total: float, push_min: float = PUSH_MIN, review_min: float = REVIEW_MIN) -> str:
    if total >= push_min:
        return "push"
    if total >= review_min:
        return "review"
    return "drop"


@dataclass
class RawItem:
    """多源搜索的统一输出字段。"""

    keyword: str
    source: str
    title: str
    summary: str
    url: str
    published_at: str  # ISO 8601
    source_meta: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class AuditResult:
    """一次审核的完整结果（AI 版与规则版同构）。"""

    scores: dict
    reason: str
    auditor: str = "rule"  # ai:模型名 | rule | ai→rule
    model: str | None = None
    prompt_tokens: int = 0
    completion_tokens: int = 0
    audit_ms: int = 0


@dataclass
class AuditedItem:
    """入库记录：完整回答「这条为什么被判成 XX」。"""

    item_id: str
    run_id: str
    keyword: str
    source: str
    title: str
    summary: str
    content: str
    url: str
    published_at: str
    fetched_at: str
    fetch_status: str  # ok | summary_only | failed
    dedup_of: str | None  # 被去重时指向保留条目的 item_id
    scores: dict
    weighted_total: float
    verdict: str
    reason: str
    auditor: str
    model: str | None
    prompt_tokens: int
    completion_tokens: int
    audit_ms: int
    created_at: str
    source_meta: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return asdict(self)
