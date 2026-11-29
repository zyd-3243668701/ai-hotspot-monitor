# -*- coding: utf-8 -*-
"""翻译模块测试：注入 fake chat，验证批量翻译输出与失败回退。"""
from __future__ import annotations

from app.translate import translate_batch


def _fake_chat(messages, base_url, api_key, model, timeout=90):
    assert api_key == "test-key"
    return {"items": [
        {"title": "Anthropic 发布新模型", "summary": "这是一个测试摘要"},
        {"title": "OpenAI 更新 API", "summary": ""},
    ]}, {"prompt_tokens": 10, "completion_tokens": 8}


def test_translate_batch_with_fake_chat() -> None:
    entries = [
        {"url": "u1", "title": "Anthropic releases new model", "summary": "test summary"},
        {"url": "u2", "title": "OpenAI updates API", "summary": "s2"},
    ]
    out = translate_batch(entries, chat_fn=_fake_chat, api_key="test-key")
    assert out["u1"]["title_zh"] == "Anthropic 发布新模型"
    assert out["u1"]["summary_zh"] == "这是一个测试摘要"
    assert out["u2"]["title_zh"] == "OpenAI 更新 API"


def test_translate_batch_empty() -> None:
    assert translate_batch([], chat_fn=_fake_chat) == {}


def test_translate_batch_short_result() -> None:
    def _short(messages, base_url, api_key, model, timeout=90):
        return {"items": [{"title": "仅一条"}]}, {}

    out = translate_batch([{"url": "a", "title": "t1", "summary": "s"},
                           {"url": "b", "title": "t2", "summary": "s"}],
                          chat_fn=_short)
    assert out["a"]["title_zh"] == "仅一条"
    assert "b" not in out  # 结果不足则回退原文
