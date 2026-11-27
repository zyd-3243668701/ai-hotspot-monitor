# -*- coding: utf-8 -*-
"""加权总分与三分类（权重/阈值来自 config，可配置）。"""
from __future__ import annotations

from app.models import verdict_of, weighted_total


def compute(scores: dict, weights: dict, push_min: float = 7.0, review_min: float = 4.0) -> tuple[float, str]:
    total = weighted_total(scores, weights)
    return total, verdict_of(total, push_min, review_min)
