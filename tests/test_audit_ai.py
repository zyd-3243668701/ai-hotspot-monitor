# -*- coding: utf-8 -*-
"""AI 审核测试：只测纯函数（prompt 构建、JSON 容错解析、payload 构造），不发起真实 API 请求。"""
from __future__ import annotations

import json

from app.models import RawItem
from app.pipeline.audit.ai import build_messages, parse_json, read_jsonl


def test_parse_json_strict() -> None:
    assert parse_json('{"a":1}') == {"a": 1}


def test_parse_json_with_wrapping_text() -> None:
    raw = '抱歉，以下是结果：{"scores":{"relevance":8},"reason":"有具体数字"} 以上'
    parsed = parse_json(raw)
    assert parsed["scores"]["relevance"] == 8


def test_build_messages_includes_few_shot() -> None:
    examples = [{"item": {"title": "x"}, "expected": {"scores": {}}}]
    messages = build_messages({"title": "y"}, examples)
    roles = [m["role"] for m in messages]
    assert roles == ["system", "user", "assistant", "user"]
    assert messages[0]["role"] == "system"


def test_few_shot_file_loads() -> None:
    from app.pipeline.audit.ai import FEW_SHOT_FILE

    examples = read_jsonl(FEW_SHOT_FILE)
    assert len(examples) == 3
    assert set(examples[0]) == {"item", "expected"}


def test_ai_payload_truncates_long_content() -> None:
    from app.pipeline.audit.ai import _ai_payload

    item = RawItem(keyword="k", source="github", title="t", summary="s", url="u", published_at="")
    payload = _ai_payload(item, "长" * 5000)
    assert len(payload["content"]) <= 2500
    assert payload["title"] == "t"


def test_ai_payload_includes_meta() -> None:
    from app.pipeline.audit.ai import _ai_payload

    item = RawItem(keyword="k", source="github", title="t", summary="s", url="u", published_at="",
                   source_meta={"stars": 42, "forks": 3})
    payload = _ai_payload(item, "s")
    assert payload["meta"]["stars"] == 42
    assert payload["meta"]["forks"] == 3
