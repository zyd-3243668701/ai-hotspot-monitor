# -*- coding: utf-8 -*-
"""关键词审核层测试：mock chat 生成解析、空结果报错、storage 读写。"""
from __future__ import annotations

import pytest

from app.audit_layer import generate_layer
from app.storage import Storage


def _fake_chat(messages, base_url, api_key, model, timeout=90):
    return {
        "focus": "关注大模型发布与技术细节",
        "rules": ["版本号/参数规模是强信号", "厂商通稿无产品细节则价值低"],
        "governance": None,
    }, {}


def _fake_chat_gov(messages, base_url, api_key, model, timeout=90):
    return {
        "focus": "关注治理重大事件",
        "rules": ["法规生效/处罚才算重大"],
        "governance": {"major_signals": ["法规生效", "处罚"], "filter_words": ["自律"]},
    }, {}


def test_generate_layer_basic() -> None:
    layer = generate_layer("大模型", chat_fn=_fake_chat)
    assert layer["focus"].startswith("关注")
    assert len(layer["rules"]) == 2
    assert layer["governance"] is None


def test_generate_layer_governance() -> None:
    layer = generate_layer("AI治理", chat_fn=_fake_chat_gov)
    assert layer["governance"]["major_signals"] == ["法规生效", "处罚"]


def test_generate_layer_empty_raises() -> None:
    def _empty(messages, base_url, api_key, model, timeout=90):
        return {}, {}

    with pytest.raises(ValueError):
        generate_layer("x", chat_fn=_empty)


def test_storage_layer_roundtrip(tmp_path) -> None:
    st = Storage(db_path=tmp_path / "t.db", jsonl_path=tmp_path / "items.jsonl")
    st.upsert_keywords(["大模型"])
    st.set_keyword_layer("大模型", {"focus": "f", "rules": ["r"]})
    layer = st.get_keyword_layer("大模型")
    assert layer == {"focus": "f", "rules": ["r"]}
    assert st.get_keyword_layer("不存在") is None
    st.close()
