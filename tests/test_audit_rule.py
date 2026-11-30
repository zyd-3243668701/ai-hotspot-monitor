# -*- coding: utf-8 -*-
"""规则版审核测试：用演练 data.jsonl 的 5 条样本，固定 now 复现演练结论。"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from app.models import RawItem
from app.pipeline.audit.rule import RuleAuditor

TZ = timezone(timedelta(hours=8))
FIXED_NOW = datetime(2026, 11, 20, 20, 30, tzinfo=TZ)


def _load_sample() -> list[RawItem]:
    path = Path("演练/data.jsonl")
    items = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        data = json.loads(line)
        items.append(RawItem(
            keyword="演练",
            source=data["source"],
            title=data["title"],
            summary=data.get("content", ""),
            url=f"https://example.com/{data['id']}",
            published_at=data["published"],
        ))
    return items


def test_rule_verdicts_match_drill() -> None:
    auditor = RuleAuditor(now=FIXED_NOW)
    items = _load_sample()
    results = [auditor.audit(it, it.summary) for it in items]
    # 演练/audit.py 已知结论：h-001 push, h-002 drop, h-003 review, h-004 push, h-005 drop
    # verdict 由系统算，这里直接对 scores 复算
    from app.models import verdict_of, weighted_total

    computed = []
    for r in results:
        total = weighted_total(r.scores, {"relevance": 0.30, "novelty": 0.25, "value": 0.25, "timeliness": 0.10, "credibility": 0.10})
        computed.append(verdict_of(total))
    assert computed == ["push", "drop", "review", "push", "drop"]
    # 关键项：h-001 相关性满分
    assert results[0].scores["relevance"] == 10
    assert results[1].scores["relevance"] == 0
    # 每项都有 reason
    for r in results:
        assert r.reason


def test_rule_github_low_star_discount() -> None:
    from app.models import RawItem
    from app.pipeline.audit.rule import RuleAuditor

    auditor = RuleAuditor(now=FIXED_NOW)
    text = "开源发布，权重、训练、推理文档与 Agent 示例同步放出"
    low = RawItem(keyword="大模型", source="github", title="acme/llm-toy",
                  summary=text, url="u1", published_at="2026-11-20T10:00:00+08:00",
                  source_meta={"stars": 8})
    res = auditor.audit(low, text)
    assert res.scores["relevance"] == 6  # 原 10 被降到 6
    assert res.scores["value"] <= 5
    # 高热度不受影响
    hot = RawItem(keyword="大模型", source="github", title="acme/llm-real",
                  summary=text, url="u2", published_at="2026-11-20T10:00:00+08:00",
                  source_meta={"stars": 5000})
    res2 = auditor.audit(hot, text)
    assert res2.scores["relevance"] == 10


def test_rule_audit_needs_no_api() -> None:
    auditor = RuleAuditor(now=FIXED_NOW)
    item = _load_sample()[0]
    res = auditor.audit(item, item.summary)
    assert res.auditor == "rule"
    assert set(res.scores) == {"relevance", "novelty", "value", "timeliness", "credibility"}
