# -*- coding: utf-8 -*-
"""去重测试：URL 精确、标题相似（中文）、不同标题保留、归一化。"""
from __future__ import annotations

from app.models import RawItem
from app.pipeline.dedup import dedup, normalize_title, title_similar


def _item(keyword: str, title: str, url: str) -> RawItem:
    return RawItem(keyword=keyword, source="test", title=title, summary="", url=url, published_at="")


def test_url_exact_dedup() -> None:
    a = _item("k", "DeepSeek 开源 V4", "https://a.com/1")
    b = _item("k", "DeepSeek 开源 V4 全不同标题", "https://a.com/1")
    kept, dedup_of = dedup([a, b])
    assert len(kept) == 1
    assert dedup_of[b.url] == a.url


def test_title_similar_dedup() -> None:
    a = _item("k", "DeepSeek 开源发布 V4 模型，推理速度提升 40%", "https://a.com/1")
    b = _item("k", "DeepSeek开源发布V4模型，推理速度提升40%", "https://a.com/2")
    kept, dedup_of = dedup([a, b])
    assert len(kept) == 1
    assert dedup_of[b.url] == a.url


def test_different_titles_kept() -> None:
    a = _item("k", "DeepSeek 开源发布 V4 模型", "https://a.com/1")
    b = _item("k", "某明星官宣代言 AI 手机", "https://a.com/2")
    kept, dedup_of = dedup([a, b])
    assert len(kept) == 2
    assert dedup_of == {}


def test_normalize_title() -> None:
    assert normalize_title("DeepSeek V4: 推理速度") == normalize_title("deepseek v4 推理速度")
    assert normalize_title("a b c") == "abc"


def test_title_similar_jaccard_fallback() -> None:
    assert title_similar("A" * 40, "A" * 39 + "B", threshold=0.85)
