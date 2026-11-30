# -*- coding: utf-8 -*-
"""增量复用三坑测试（离线，rule 引擎）。

坑1：复用只重算 timeliness，其余四维复用
坑2：通知只针对本轮新审核的 push（复用条目不通知）
坑3：复用只 UPDATE 既有行（run_id/last_seen_at/reuse_count 更新，不新增记录）
"""
from __future__ import annotations

import json

from app.config import Settings
from app.models import RawItem
from app.pipeline.runner import run_pipeline
from app.storage import Storage

OLD_TITLE = "DeepSeek 开源发布 V4 模型，推理速度提升 40%"
OLD_URL = "https://fake.test/old-v4"
NEW_TITLE = "新一代大模型发布：推理速度提升 50%，权重开源可商用"
NEW_URL = "https://fake.test/new-v5"


class FakeSource:
    name = "fake"
    kind = "search"

    def __init__(self, items: list[RawItem]) -> None:
        self.items = items

    def search(self, keyword: str, limit: int = 20) -> list[RawItem]:
        return [RawItem(**it) for it in self.items]


def _cfg() -> Settings:
    return Settings(toml={
        "keywords": {"initial": ["大模型"]},
        "ai": {"engine": "rule"},
        "sources": {"google_news": False, "hackernews": False, "github": False},
        "notify": {"dry_run": True, "enabled": False},
        "reuse": {"enabled": True, "max_age_days": 7},
        "retention": {"keep_runs": 5},
    })


def _old_item() -> dict:
    return {"keyword": "大模型", "source": "github", "title": OLD_TITLE,
            "summary": "权重、文档与基准测试同步放出", "url": OLD_URL,
            "published_at": "2026-11-26T10:00:00Z", "source_meta": {"stars": 1200}}


def _new_item() -> dict:
    return {"keyword": "大模型", "source": "github", "title": NEW_TITLE,
            "summary": "官方仓库同步放出权重与文档，可免费商用", "url": NEW_URL,
            "published_at": "2026-11-30T10:00:00Z", "source_meta": {"stars": 800}}


def test_reuse_three_pitfalls(tmp_path, capsys) -> None:
    st = Storage(db_path=tmp_path / "t.db", jsonl_path=tmp_path / "items.jsonl")
    cfg = _cfg()

    # 第一轮：只有旧条目
    r1 = run_pipeline(trigger="t1", settings=cfg, storage=st, sources=[FakeSource([_old_item()])])
    assert r1["kept"] == 1

    # 模拟当时审核给了 timeliness=10（时效分冻结坑的前置条件）
    rec = st.get_item(OLD_URL)
    frozen = dict(rec["scores"])
    frozen["timeliness"] = 10
    with st._lock:
        st._conn.execute("UPDATE items SET scores=? WHERE item_id=?",
                         (json.dumps(frozen), rec["item_id"]))
        st._conn.commit()

    # 第二轮：旧条目复用 + 新条目新审
    r2 = run_pipeline(trigger="t2", settings=cfg, storage=st,
                      sources=[FakeSource([_old_item(), _new_item()])])
    assert r2["reuse"] == 1
    assert r2["failed"] == 0

    old_after = st.get_item(OLD_URL)
    # 坑1：时效分被重算（不再是冻结的 10）
    assert old_after["scores"]["timeliness"] != 10
    # 坑3：UPDATE 既有行
    assert old_after["run_id"] == r2["run_id"]
    assert old_after["reuse_count"] == 1
    assert old_after["last_seen_at"] is not None
    assert len(st.list_items()) == 2  # 复用不新增记录
    # 新条目正常入库
    assert st.get_item(NEW_URL) is not None

    # 坑2：dry-run 通知只含新条目，不含复用条目
    captured = capsys.readouterr().out
    assert NEW_TITLE in captured
    assert OLD_TITLE not in captured

    st.close()
