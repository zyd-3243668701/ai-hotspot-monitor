# -*- coding: utf-8 -*-
"""GitHub 源双通道与 summary 增强测试（mock urlopen，不访问网络）。"""
from __future__ import annotations

import json

from app.sources.github import GitHubSource


class _Resp:
    def __init__(self, payload: dict):
        self._body = json.dumps(payload).encode()

    def read(self) -> bytes:
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def test_github_dual_channel_and_summary(monkeypatch) -> None:
    calls = []

    def fake_urlopen(req, timeout=15):
        calls.append(req.full_url)
        return _Resp({"items": [
            {"full_name": "acme/new-llm", "html_url": "https://github.com/acme/new-llm",
             "description": "新模型发布", "updated_at": "2026-11-30T00:00:00Z",
             "stargazers_count": 120, "forks_count": 5, "language": "Python",
             "created_at": "2026-11-28T00:00:00Z", "owner": {"login": "acme"}},
        ]})

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    src = GitHubSource(min_stars=5, new_projects=True)
    items = src.search("大模型", limit=8)
    # 双通道：updated + stars 各一次请求
    assert len(calls) == 2
    assert any("sort=stars" in c for c in calls)
    assert any("created%3A%3E%3D" in c or "created:>=" in c for c in calls)
    # 两通道同一仓库去重
    assert len(items) == 1
    it = items[0]
    assert "[stars=120" in it.summary
    assert "created=2026-11-28" in it.summary
    assert it.source_meta["stars"] == 120
    assert it.source_meta["channel"] == "new-project"


def test_github_single_channel_when_disabled(monkeypatch) -> None:
    calls = []

    def fake_urlopen(req, timeout=15):
        calls.append(req.full_url)
        return _Resp({"items": []})

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    src = GitHubSource(min_stars=5, new_projects=False)
    src.search("AI Agent", limit=8)
    assert len(calls) == 1
    assert "sort=stars" not in calls[0]
