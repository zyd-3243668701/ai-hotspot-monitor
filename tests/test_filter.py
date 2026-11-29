# -*- coding: utf-8 -*-
"""词表过滤测试：分层命中、治理重大信号、英文词边界。"""
from __future__ import annotations

from app.sources.filter import load_words, match_keyword, should_include

WORDS = load_words()


def _inc(title: str, summary: str = "", keywords: list[str] | None = None) -> bool:
    return should_include(title, summary, keywords or ["大模型"], WORDS)


def test_keyword_hit() -> None:
    assert _inc("DeepSeek 开源 V4 发布", "", ["DeepSeek"])
    assert not _inc("今天天气不错", "", ["DeepSeek"])


def test_A_layer_entity() -> None:
    assert _inc("OpenAI 发布新模型")          # OpenAI 实体
    assert _inc("Anthropic 发布 Claude 安全报告")
    assert _inc("英伟达发布新显卡")            # 英伟达


def test_B_layer_concept() -> None:
    assert _inc("大模型推理优化实践")
    assert _inc("LLM 评测基准更新")
    assert _inc("具身智能机器人进展")


def test_E1_safety_hit_direct() -> None:
    assert _inc("AI安全红队测试结果")          # E1 命中即进
    assert _inc("超级对齐研究进展")
    assert _inc("可扩展监督方法论")


def test_E2_governance_needs_signal() -> None:
    # 治理词 但无重大信号 → 不展示
    assert not _inc("AI治理趋势分析")           # "治理" E2，无 T123
    assert not _inc("网信办召开行业座谈会")      # 网信办 E2，无 T123
    # 治理词 + 重大信号 → 展示
    assert _inc("网信办发布生成式AI服务管理办法")  # 发布 T123
    assert _inc("欧盟AI法案正式生效")            # 生效 T123
    assert _inc("某公司因未备案被处罚")           # 处罚 T123


def test_T4_sentiment_filtered() -> None:
    # 仅自律/共识类（无重大信号）→ 过滤
    assert not _inc("多家企业签署AI自律公约")
    assert not _inc("行业峰会发布倡议")


def test_english_boundary() -> None:
    # "email"/"brain" 不应命中 "ai"
    assert not _inc("email service update", "", ["none"])
    assert not _inc("brain research", "", ["none"])
    assert _inc("OpenAI alignment research", "", ["none"])  # OpenAI 实体命中


def test_match_keyword() -> None:
    assert match_keyword("DeepSeek 发布 V4", "", ["DeepSeek"]) == "DeepSeek"
    assert match_keyword("天气", "", ["DeepSeek"]) == ""
