# -*- coding: utf-8 -*-
"""邮件通知测试：重要热点筛选、digest 内容、dry-run 不发送。"""
from __future__ import annotations

from app.config import Settings
from app.notifier import build_digest, important_hits, send_digest


def _item(verdict: str, novelty: int, timeliness: int, title: str = "热点") -> dict:
    return {
        "item_id": "x", "run_id": "r", "keyword": "k", "source": "github", "title": title,
        "summary": "", "content": "", "url": "https://example.com/x", "published_at": "",
        "scores": {"relevance": 8, "novelty": novelty, "value": 8, "timeliness": timeliness, "credibility": 8},
        "weighted_total": 8.0, "verdict": verdict, "reason": "理由说明",
    }


def _settings() -> Settings:
    return Settings(toml={
        "thresholds": {"notify_novelty_min": 7, "notify_timeliness_min": 6},
        "notify": {"dry_run": True, "enabled": False},
    })


def test_important_hits_filters() -> None:
    s = _settings()
    items = [
        _item("push", 9, 8, "a"),
        _item("push", 5, 9, "b"),        # novelty 不足
        _item("review", 9, 8, "c"),      # 非 push
        _item("push", 7, 6, "d"),        # 边界：恰好达标
        _item("drop", 9, 8, "e"),
    ]
    hits = important_hits(items, s)
    titles = [h["title"] for h in hits]
    assert titles == ["a", "d"]


def test_build_digest_contains_fields() -> None:
    s = _settings()
    body = build_digest(important_hits([_item("push", 9, 8, "DeepSeek V4 发布")], s), "run-1")
    assert "DeepSeek V4 发布" in body
    assert "github" in body
    assert "8.0" in body
    assert "理由说明" in body
    assert "https://example.com/x" in body


def test_send_digest_dry_run_no_smtp() -> None:
    s = _settings()
    hits = important_hits([_item("push", 9, 8)], s)
    n, sent = send_digest(hits, s, "run-1")
    assert n == 1
    assert sent is False  # dry-run 永不真发


def test_send_digest_empty_hits() -> None:
    s = _settings()
    n, sent = send_digest([], s, "run-1")
    assert n == 0
    assert sent is False
