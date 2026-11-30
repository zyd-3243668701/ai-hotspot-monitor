# -*- coding: utf-8 -*-
"""增量复用与轮次清理测试。"""
from __future__ import annotations

import pytest

from app.models import AuditedItem, now_iso
from app.storage import Storage


def _item(item_id: str, url: str, run_id: str = "run-1") -> AuditedItem:
    return AuditedItem(
        item_id=item_id, run_id=run_id, keyword="大模型", source="github",
        title=f"标题 {item_id}", summary="摘要", content="正文",
        url=url, published_at=now_iso(), fetched_at=now_iso(), fetch_status="ok",
        dedup_of=None,
        scores={"relevance": 8, "novelty": 7, "value": 7, "timeliness": 8, "credibility": 8},
        weighted_total=7.6, verdict="push", reason="原理由",
        auditor="ai:test", model="test", prompt_tokens=10, completion_tokens=5,
        audit_ms=100, created_at=now_iso(),
    )


def test_update_reused_item_updates_in_place(tmp_path) -> None:
    st = Storage(db_path=tmp_path / "t.db", jsonl_path=tmp_path / "items.jsonl")
    it = _item("a1", "https://a.com/1")
    st.insert_item(it)
    new_scores = {"relevance": 8, "novelty": 7, "value": 7, "timeliness": 3, "credibility": 8}
    st.update_reused_item("a1", "run-2", now_iso(), new_scores, 6.6, "review", "复用重算")
    rec = st.get_item("a1")
    assert rec["run_id"] == "run-2"
    assert rec["scores"]["timeliness"] == 3
    assert rec["weighted_total"] == 6.6
    assert rec["verdict"] == "review"
    assert rec["reuse_count"] == 1
    assert rec["reason"] == "复用重算"
    # 不新增行
    assert len(st.list_items()) == 1
    st.close()


def test_prune_runs_keeps_recent(tmp_path) -> None:
    st = Storage(db_path=tmp_path / "t.db", jsonl_path=tmp_path / "items.jsonl")
    for i in range(4):
        st.insert_item(_item(f"i{i}", f"https://a.com/{i}", run_id=f"run-{i}"))
    # 给每轮不同 last_seen_at
    from datetime import datetime, timedelta, timezone

    base = datetime.now(timezone.utc)
    for i in range(4):
        st.update_reused_item(f"i{i}", f"run-{i}", (base - timedelta(days=10 - i)).isoformat(), {}, 0, "drop")
    pruned = st.prune_runs(keep=2)
    assert len(pruned) == 2
    remaining = {r["item_id"] for r in st.list_items()}
    assert "i2" in remaining and "i3" in remaining
    st.close()


def test_list_items_recent_order(tmp_path) -> None:
    st = Storage(db_path=tmp_path / "t.db", jsonl_path=tmp_path / "items.jsonl")
    st.insert_item(_item("old", "https://a.com/old"))
    st.insert_item(_item("new", "https://a.com/new"))
    # old 本轮又出现（最后出现时间设为未来，确保排最前）
    st.update_reused_item("old", "run-2", "2099-01-01T00:00:00+00:00", {}, 0, "drop")
    recent = st.list_items(order="recent")
    assert recent[0]["item_id"] == "old"
    st.close()
