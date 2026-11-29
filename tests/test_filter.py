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


def test_E1_safety_hit_direct_in_gov_mode() -> None:
    # E1 是治理模式的专门优化：治理关键词下命中即进
    gov = ["AI安全"]
    assert should_include("AI安全红队测试结果", "", gov, WORDS)
    assert should_include("超级对齐研究进展", "", gov, WORDS)
    assert should_include("可扩展监督方法论", "", gov, WORDS)
    # 治理模式下 E1 命中不要求重大信号
    assert should_include("模型越狱漏洞被公开利用", "", ["AI治理"], WORDS)


def test_E1_not_triggered_in_normal_mode() -> None:
    # 普通关键词（大模型）：E1 安全词不触发专门筛选（无 A/B 命中则不进）
    norm = ["大模型"]
    assert not should_include("AI安全红队测试结果", "", norm, WORDS)
    assert not should_include("红队测试结果公布", "", norm, WORDS)
    # 但命中 A/B 仍进入（B 层「模型」、A 层 OpenAI 都是默认词表）
    assert should_include("模型越狱漏洞被公开利用", "", norm, WORDS)
    assert should_include("OpenAI 发布越狱防御研究", "", norm, WORDS)


def test_E2_governance_needs_signal() -> None:
    # 治理模式下（关键词含 AI治理）：治理词无重大信号 → 不展示；有信号 → 展示
    gov = ["AI治理"]
    assert not should_include("AI治理趋势分析", "", gov, WORDS)          # 无 T123
    assert not should_include("网信办召开行业座谈会", "", gov, WORDS)      # 无 T123
    assert should_include("网信办发布生成式AI服务管理办法", "", gov, WORDS)  # 发布 T123
    assert should_include("欧盟AI法案正式生效", "", gov, WORDS)            # 生效 T123
    assert should_include("某公司因未备案被处罚", "", gov, WORDS)           # 处罚 T123


def test_E1_safety_hit_in_governance_mode() -> None:
    # 治理模式下 E1 安全词仍命中即进（AI 安全不用重大）
    gov = ["AI治理"]
    assert should_include("模型越狱漏洞被公开利用", "", gov, WORDS)  # 越狱 E1
    assert should_include("超级对齐新方法论文", "", gov, WORDS)       # 对齐 E1


def test_governance_not_applied_to_normal_keywords() -> None:
    # 普通关键词（大模型）：治理词不触发专门筛选（既不设门也不额外放行）
    norm = ["大模型"]
    assert not should_include("AI治理趋势分析", "", norm, WORDS)
    # 但治理内容若命中 A/B/关键词 仍正常进入
    assert not should_include("欧盟AI法案正式生效", "", norm, WORDS)  # 无 A/B/关键词命中
    assert should_include("OpenAI 发布安全治理白皮书", "", norm, WORDS)  # OpenAI A 层


def test_gov_mode_ab_not_alone() -> None:
    # 治理模式下 A/B 单独不放行（避免泛 AI 新闻混入治理监控）
    gov = ["AI治理"]
    assert not should_include("OpenAI 发布新模型", "", gov, WORDS)
    assert not should_include("GitHub 新工具上线", "", gov, WORDS)
    assert not should_include("英伟达发布新显卡", "", gov, WORDS)
    # E1 安全内容可以进
    assert should_include("OpenAI 发布越狱防御研究", "", gov, WORDS)
    # 治理重大事件可以进（E2 治理词 + T123 信号词）
    assert should_include("OpenAI 因未备案被处罚", "", gov, WORDS)


def test_match_reason() -> None:
    from app.sources.filter import match_reason

    norm = ["大模型"]
    assert match_reason("大模型新版本发布", "", norm, WORDS) == "keyword"
    assert match_reason("OpenAI 发布新模型", "", norm, WORDS) == "A"
    assert match_reason("量子计算突破", "", norm, WORDS) == ""
    gov = ["AI治理"]
    assert match_reason("模型越狱漏洞", "", gov, WORDS) == "E1"
    assert match_reason("欧盟AI法案正式生效", "", gov, WORDS) == "E2+T123"


def test_T4_sentiment_filtered() -> None:
    # 治理模式下：仅自律/共识类（无重大信号）→ 过滤
    gov = ["AI治理"]
    assert not should_include("多家企业签署AI自律公约", "", gov, WORDS)
    assert not should_include("行业峰会发布倡议", "", gov, WORDS)


def test_english_boundary() -> None:
    # "email"/"brain" 不应命中 "ai"
    assert not _inc("email service update", "", ["none"])
    assert not _inc("brain research", "", ["none"])
    assert _inc("OpenAI alignment research", "", ["none"])  # OpenAI 实体命中


def test_match_keyword() -> None:
    assert match_keyword("DeepSeek 发布 V4", "", ["DeepSeek"]) == "DeepSeek"
    assert match_keyword("天气", "", ["DeepSeek"]) == ""
