# -*- coding: utf-8 -*-
"""存储测试：插入/查询/唯一约束/JSONL 镜像/settings。"""
from __future__ import annotations

from app.models import AuditedItem, now_iso
from app.storage import Storage


def _item(item_id: str, url: str, verdict: str = "push", total: float = 8.0) -> AuditedItem:
    return AuditedItem(
        item_id=item_id, run_id="run-test", keyword="大模型", source="github",
        title=f"标题 {item_id}", summary="摘要", content="正文内容",
        url=url, published_at=now_iso(), fetched_at=now_iso(), fetch_status="ok",
        dedup_of=None,
        scores={"relevance": 8, "novelty": 7, "value": 7, "timeliness": 8, "credibility": 8},
        weighted_total=total, verdict=verdict, reason="测试理由",
        auditor="rule", model=None, prompt_tokens=0, completion_tokens=0, audit_ms=1,
        created_at=now_iso(),
    )


def test_insert_and_get(tmp_path) -> None:
    st = Storage(db_path=tmp_path / "t.db", jsonl_path=tmp_path / "items.jsonl")
    it = _item("abc123", "https://a.com/1")
    st.insert_item(it)
    rec = st.get_item("abc123")
    assert rec is not None
    assert rec["title"] == "标题 abc123"
    assert rec["scores"]["relevance"] == 8
    assert rec["weighted_total"] == 8.0
    assert rec["reason"] == "测试理由"
    # JSONL 镜像
    lines = (tmp_path / "items.jsonl").read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 1
    import json

    assert json.loads(lines[0])["item_id"] == "abc123"
    st.close()


def test_unique_url_keyword(tmp_path) -> None:
    st = Storage(db_path=tmp_path / "t.db", jsonl_path=tmp_path / "items.jsonl")
    st.insert_item(_item("x1", "https://a.com/dup"))
    st.insert_item(_item("x2", "https://a.com/dup"))
    assert st.get_item("x1") is not None
    assert st.get_item("x2") is None  # url+keyword 唯一，第二次被忽略
    st.close()


def test_list_items_filters(tmp_path) -> None:
    st = Storage(db_path=tmp_path / "t.db", jsonl_path=tmp_path / "items.jsonl")
    st.insert_item(_item("p1", "https://a.com/1", verdict="push", total=8.5))
    st.insert_item(_item("d1", "https://a.com/2", verdict="drop", total=1.0))
    pushes = st.list_items(verdict="push")
    assert [p["item_id"] for p in pushes] == ["p1"]
    scored = st.list_items(order="score")
    assert scored[0]["item_id"] == "p1"
    st.close()


def test_keywords_and_settings(tmp_path) -> None:
    st = Storage(db_path=tmp_path / "t.db", jsonl_path=tmp_path / "items.jsonl")
    st.upsert_keywords(["大模型", "AI Agent"])
    st.upsert_keywords(["大模型"])
    assert len(st.list_keywords()) == 2
    st.set_setting("scan.enabled", "false")
    assert st.get_setting("scan.enabled") == "false"
    assert st.get_setting("nope", "default") == "default"
    st.close()
