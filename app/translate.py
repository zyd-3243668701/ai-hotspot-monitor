# -*- coding: utf-8 -*-
"""英文内容批量翻译（OpenAI 兼容接口）。

在审核前把 lang=en 的条目标题+摘要翻译成中文：AI 审核中文版、Web 展示中文标题。
翻译失败回退原文，不阻塞管道。
"""
from __future__ import annotations

import json

SYSTEM_PROMPT = """你是专业技术翻译。把英文技术新闻的标题与摘要翻译成简体中文。
要求：
- 保留专有名词：模型名（GPT-5/Claude/Llama）、机构名（OpenAI/Anthropic/DeepSeek）、版本号、公司名
- 术语用中文社区常见译法（LLM→大语言模型、Agent→智能体、benchmark→基准测试）
- 忠实原文，不添加不删减信息
只输出 JSON：{"items":[{"title":"中文标题","summary":"中文摘要"}]}，不要任何其它文字。"""


def translate_batch(entries: list[dict], chat_fn=None, base_url: str = "",
                    api_key: str = "", model: str = "", timeout: int = 90) -> dict:
    """entries: [{"url","title","summary"}] → {url: {"title_zh","summary_zh"}}。

    chat_fn 可注入（测试用）；缺省用 app.pipeline.audit.ai.chat。
    """
    if not entries:
        return {}
    if chat_fn is None:
        from app.pipeline.audit.ai import chat

        chat_fn = chat
    batch = [{"title": e["title"], "summary": (e.get("summary") or "")[:300]} for e in entries]
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": json.dumps({"items": batch}, ensure_ascii=False)},
    ]
    parsed, _usage = chat_fn(messages, base_url, api_key, model, timeout=timeout)
    items = parsed.get("items") or []
    out: dict = {}
    for i, e in enumerate(entries):
        if i < len(items) and isinstance(items[i], dict):
            t = (items[i].get("title") or "").strip()
            s = (items[i].get("summary") or "").strip()
            if t:
                out[e["url"]] = {"title_zh": t, "summary_zh": s}
    return out
