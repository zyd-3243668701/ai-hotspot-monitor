# -*- coding: utf-8 -*-
"""管道测试：注入假源（含重复标题），rule 引擎，离线全流程。"""
from __future__ import annotations

from app.config import Settings
from app.models import RawItem
from app.pipeline.runner import run_pipeline
from app.storage import Storage


class FakeSource:
    name = "fake"
    display_name = "Fake"
    kind = "search"

    def search(self, keyword: str, limit: int = 20) -> list[RawItem]:
        return [
            RawItem(keyword=keyword, source="fake", title="DeepSeek 开源发布 V4 模型，推理速度提升 40%",
                    summary="权重文档基准测试同步放出", url=f"https://fake.com/{keyword}/1",
                    published_at="2026-11-26T10:00:00Z"),
            RawItem(keyword=keyword, source="fake", title="DeepSeek开源发布V4模型，推理速度提升40%",
                    summary="同事件转载", url=f"https://fake.com/{keyword}/2",
                    published_at="2026-11-26T11:00:00Z"),
            RawItem(keyword=keyword, source="fake", title="某明星官宣代言 AI 手机",
                    summary="蹭概念", url=f"https://fake.com/{keyword}/3",
                    published_at="2026-11-26T12:00:00Z"),
        ]


def test_run_pipeline_offline(tmp_path) -> None:
    cfg = Settings(toml={
        "keywords": {"initial": ["大模型"]},
        "ai": {"engine": "rule"},
        "sources": {"google_news": False, "hackernews": False, "github": False},
    })
    st = Storage(db_path=tmp_path / "t.db", jsonl_path=tmp_path / "items.jsonl")
    result = run_pipeline(trigger="test", settings=cfg, storage=st, sources=[FakeSource()])
    # 3 条源数据 → 标题相似去重 1 条 → 2 条保留
    assert result["raw"] == 3
    assert result["kept"] == 2
    items = st.list_items()
    assert len(items) == 2
    verdicts = {i["verdict"] for i in items}
    assert verdicts <= {"push", "review", "drop"}
    assert any(i["title"].startswith("DeepSeek") for i in items)
    # 被去重项无独立入库（url2 不存在）
    ids = {i["item_id"] for i in items}
    from app.models import item_id_of

    assert item_id_of("大模型", "https://fake.com/大模型/2") not in ids
    # runs 有完成记录
    st.close()
