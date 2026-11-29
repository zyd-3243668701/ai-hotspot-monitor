# -*- coding: utf-8 -*-
"""AI 生成关键词专属审核层（per-keyword dynamic rubric）。

用户添加关键词时，AI 根据关键词生成专属审核层（关注点 + 打分规则 + 治理分级配置），
审核该关键词条目时注入 prompt —— 不同关键词用不同的审核标准。
"""
from __future__ import annotations

import json

LAYER_SYSTEM_PROMPT = """你是审核体系设计专家。为监控关键词设计专属的「AI 热点审核层」。

基础五维评分（0-10 整数）：relevance 相关性 / novelty 信息密度 / value 受众价值 /
timeliness 时效 / credibility 信源；权重 0.30/0.25/0.25/0.10/0.10；
总分≥7.0 push、4.0-7.0 review、<4.0 drop。

只输出 JSON（不要任何其它文字）：
{
  "focus": "该关键词的审核关注点，一段话：什么内容算真正相关、什么算蹭概念",
  "rules": ["3-6 条具体打分规则，引用该关键词特有信号"],
  "governance": null
}

若关键词涉及 AI 安全/治理/监管（如：AI安全、AI治理、监管、法规、伦理、隐私、对齐），
governance 改为：
{
  "focus": "...",
  "rules": [...],
  "governance": {"major_signals": ["法规生效", "处罚", "重大事故"], "filter_words": ["自律", "公约", "倡议"]}
}"""


def generate_layer(keyword: str, chat_fn=None, base_url: str = "",
                   api_key: str = "", model: str = "", timeout: int = 90) -> dict:
    """调 AI 生成关键词审核层；校验结构后返回。失败抛异常（由调用方捕获降级）。"""
    if chat_fn is None:
        from app.pipeline.audit.ai import chat

        chat_fn = chat
    messages = [
        {"role": "system", "content": LAYER_SYSTEM_PROMPT},
        {"role": "user", "content": f"监控关键词：{keyword}"},
    ]
    parsed, _usage = chat_fn(messages, base_url, api_key, model, timeout=timeout)
    layer = {
        "focus": str(parsed.get("focus", "")).strip(),
        "rules": [str(r).strip() for r in parsed.get("rules", []) if str(r).strip()],
        "governance": parsed.get("governance"),
    }
    if not layer["focus"] and not layer["rules"]:
        raise ValueError("审核层生成结果为空")
    return layer
