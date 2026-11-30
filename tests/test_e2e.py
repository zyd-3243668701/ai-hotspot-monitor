# -*- coding: utf-8 -*-
"""端到端离线测试：注入假源 → 完整管道 → 验证存储/日志/可解释性。

对应总验收标准 1（全流程走通）与 2（每条能回答为什么）。
"""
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
            RawItem(keyword=keyword, source="github", title="DeepSeek 开源发布 V4 模型，推理速度提升 40%",
                    summary="官方仓库同步放出权重、推理文档与基准测试，可免费商用。",
                    url=f"https://fake.test/{keyword}/v4", published_at="2026-11-26T10:00:00Z",
                    source_meta={"stars": 500}),
            RawItem(keyword=keyword, source="娱乐头条", title="某顶流明星官宣代言 AI 手机",
                    summary="品牌方将推出联名款，粉丝期待值拉满。",
                    url=f"https://fake.test/{keyword}/star", published_at="2026-11-26T12:00:00Z"),
        ]


class FailingSource:
    name = "broken"
    display_name = "Broken"
    kind = "search"

    def search(self, keyword: str, limit: int = 20) -> list[RawItem]:
        raise ConnectionError("模拟源不可用")


def _cfg() -> Settings:
    return Settings(toml={
        "keywords": {"initial": ["大模型"]},
        "ai": {"engine": "rule"},
        "sources": {"google_news": False, "hackernews": False, "github": False},
        "notify": {"dry_run": True, "enabled": False},
    })


def test_e2e_pipeline_full_flow(tmp_path) -> None:
    """标准 1：从关键词到入库走通；坏源不拖垮整批。"""
    st = Storage(db_path=tmp_path / "t.db", jsonl_path=tmp_path / "items.jsonl")
    result = run_pipeline(trigger="e2e", settings=_cfg(), storage=st,
                          sources=[FailingSource(), FakeSource()])
    assert result["kept"] == 2
    assert result["failed"] == 0
    assert result["push"] + result["review"] + result["drop"] == 2

    items = st.list_items(order="score")
    assert len(items) == 2
    # 标准 2：每条记录能回答「为什么这个结论」
    for it in items:
        assert set(it["scores"]) == {"relevance", "novelty", "value", "timeliness", "credibility"}
        assert it["reason"]
        assert it["auditor"] == "rule"
        assert it["weighted_total"] > 0
        assert it["verdict"] in ("push", "review", "drop")
    # 干货在前（分数降序）
    assert items[0]["weighted_total"] >= items[1]["weighted_total"]
    assert "DeepSeek" in items[0]["title"]
    assert items[0]["verdict"] == "push"
    assert items[1]["verdict"] == "drop"
    # JSONL 镜像与 DB 一致
    lines = (tmp_path / "items.jsonl").read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 2
    # runs 表有完整轮次记录
    runs = st.list_runs(1)
    assert runs[0]["status"] == "ok"
    assert runs[0]["push_n"] == 1 and runs[0]["drop_n"] == 1
    st.close()


def test_e2e_why_query_answers_reason(tmp_path) -> None:
    """标准 2：why 查询能返回完整证据链字段。"""
    st = Storage(db_path=tmp_path / "t.db", jsonl_path=tmp_path / "items.jsonl")
    run_pipeline(trigger="e2e", settings=_cfg(), storage=st, sources=[FakeSource()])
    rec = st.get_item("https://fake.test/大模型/v4")
    assert rec is not None
    assert rec["verdict"] == "push"
    assert "高价值" in rec["reason"] or "信源" in rec["reason"]
    st.close()
