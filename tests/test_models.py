# -*- coding: utf-8 -*-
"""models 模块测试：加权总分、三分类边界、item_id。"""
from __future__ import annotations

from app.models import (
    DIMS,
    WEIGHTS_DEFAULT,
    item_id_of,
    verdict_of,
    weighted_total,
)


def test_weighted_total_known_case() -> None:
    scores = {"relevance": 10, "novelty": 8, "value": 8, "timeliness": 10, "credibility": 9}
    assert weighted_total(scores, WEIGHTS_DEFAULT) == 8.9


def test_verdict_boundaries() -> None:
    assert verdict_of(7.0) == "push"
    assert verdict_of(6.99) == "review"
    assert verdict_of(4.0) == "review"
    assert verdict_of(3.99) == "drop"


def test_verdict_custom_thresholds() -> None:
    assert verdict_of(7.5, push_min=8.0, review_min=5.0) == "review"


def test_item_id_stable_and_short() -> None:
    a = item_id_of("大模型", "https://example.com/x")
    b = item_id_of("大模型", "https://example.com/x")
    c = item_id_of("大模型", "https://example.com/y")
    assert a == b
    assert a != c
    assert len(a) == 16


def test_dim_order() -> None:
    assert DIMS == ["relevance", "novelty", "value", "timeliness", "credibility"]
    assert set(WEIGHTS_DEFAULT) == set(DIMS)
