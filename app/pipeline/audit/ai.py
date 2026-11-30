# -*- coding: utf-8 -*-
"""AI 版审核：迁移自 演练/audit_ai.py（urllib 直连 OpenAI 兼容接口，零第三方依赖）。

模型只输出 scores + reason；verdict 由系统按权重/阈值统一计算（口径已确认）。
novelty 口径已按需求补充：不判断"是否史上首次"，重复由去重负责。
"""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from pathlib import Path

from app.config import Settings
from app.models import AuditResult, RawItem
from app.pipeline.audit.base import Auditor

FEW_SHOT_FILE = Path(__file__).resolve().parent / "few_shot.jsonl"

SYSTEM_PROMPT = """你是一名技术内容评审员，负责给 AI 领域热点打分。
目标读者：程序员，以及正在读 AI 相关专业的大学生。对他们"有价值"= 能指导学习、工作或职业判断。

评分维度（每项 0-10 的整数）：
- relevance  相关性：是否真的与 AI 技术/产业相关，还是强行蹭概念
- novelty    信息增量：文本自身有没有新事实、新数据、新观点，还是通稿、复述、标题党
             高分：版本号、具体数字、日期、机构/人名、可验证事件
             低分：抽象词堆砌（赋能/引领/重磅）、无数字无日期、复述已知共识、标题党
             注意：不要判断"是否史上首次"——是否重复由去重环节负责，novelty 只看本文信息密度
- value      受众价值：对上述读者有没有实际用处（开源/文档/API/教程/修复/政策 = 有用）
- timeliness 时效：按发布时间判断，越新越高
- credibility 信源：官方/一手高，营销号/自媒体低

判断口径：
- 明星代言、娱乐八卦、纯标题党：relevance、novelty、value 都给低分
- 厂商通稿，有数字但没有产品信息：value 低
- 有具体数字、可立即使用（开源/文档/API/教程/修复）：给高分
- GitHub 仓库类条目：meta.created_at 是仓库创建时间——近 7 天创建 = 新项目（信号强）；
  创建超过 1 年的老仓库只是日常更新，novelty 不因近期 push 给高分；meta.channel=new-project 表示新项目通道
- meta 字段是热度指标（GitHub stars/forks、B站 play、掘金 view_count、HN points）：
  * GitHub stars 小于 10 的个人/玩具项目，即使描述诱人，credibility 给 ≤4，value 给低分
  * GitHub published_at/updated 只是仓库最近活跃时间，不是新闻发布时间，不要因此给 timeliness 高分
  * 高播放量/浏览量的口水视频或营销内容，value 仍按内容本身判断
- published_at 为空（时间未知）时 timeliness 给 4-6 中间分，不要给高分
- 拿不准就如实给中间分，不要为了显得果断而硬给极端分

只输出 JSON，不要任何其他文字：
{"scores":{"relevance":0,"novelty":0,"value":0,"timeliness":0,"credibility":0},"reason":"一句话，必须引用内容里的具体依据"}"""


def read_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()]


def parse_json(text: str) -> dict:
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        start, end = text.find("{"), text.rfind("}")
        if start >= 0 and end > start:
            return json.loads(text[start : end + 1])
        raise


def build_messages(item: dict, examples: list[dict]) -> list[dict]:
    messages = [{"role": "system", "content": SYSTEM_PROMPT}]
    for example in examples:
        messages.append({"role": "user", "content": json.dumps(example["item"], ensure_ascii=False)})
        messages.append({"role": "assistant", "content": json.dumps(example["expected"], ensure_ascii=False)})
    messages.append({"role": "user", "content": json.dumps(item, ensure_ascii=False)})
    return messages


def chat(messages: list[dict], base_url: str, api_key: str, model: str, timeout: int = 90) -> tuple[dict, dict]:
    payload = {
        "model": model,
        "messages": messages,
        "temperature": 0,
        "response_format": {"type": "json_object"},
    }
    request = urllib.request.Request(
        base_url.rstrip("/") + "/chat/completions",
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {api_key}"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        body = json.loads(response.read().decode("utf-8"))
    content = body["choices"][0]["message"]["content"]
    return parse_json(content), body.get("usage", {})


def _ai_payload(item: RawItem, content: str) -> dict:
    body = (content or item.summary or "").strip()
    meta = item.source_meta or {}
    return {
        "keyword": item.keyword,
        "title": item.title,
        "content": body[:2500],
        "source": item.source,
        "published_at": item.published_at,
        "meta": {
            "stars": meta.get("stars"),
            "forks": meta.get("forks"),
            "play": meta.get("play"),
            "view_count": meta.get("view_count"),
            "points": meta.get("points"),
            "num_comments": meta.get("num_comments"),
            "downloads": meta.get("downloads"),
            "likes": meta.get("likes"),
            "created_at": meta.get("created_at"),
            "channel": meta.get("channel"),
        },
    }


class AIAuditor(Auditor):
    name = "ai"

    def __init__(self, settings: Settings, few_shot: bool = True, timeout: int = 90) -> None:
        self.settings = settings
        self.few_shot = few_shot
        self.timeout = timeout

    def audit(self, item: RawItem, content: str, layer: dict | None = None) -> AuditResult:
        api_key = self.settings.ai_api_key()
        if not api_key:
            raise RuntimeError("缺少 AI_API_KEY（请配置 config/.env 或环境变量）")
        base_url = self.settings.ai_base_url()
        model = self.settings.ai_model()
        examples = read_jsonl(FEW_SHOT_FILE) if self.few_shot else []
        payload = _ai_payload(item, content)
        messages = build_messages(payload, examples)
        if layer:
            # 关键词专属审核层：优先遵循（追加在 system prompt 之后）
            messages[0] = {
                **messages[0],
                "content": messages[0]["content"]
                + "\n\n本关键词专属审核层（优先遵循）：\n"
                + json.dumps(layer, ensure_ascii=False),
            }
        started = time.perf_counter()
        parsed, usage = chat(messages, base_url, api_key, model, timeout=self.timeout)
        scores = {k: int(parsed.get("scores", {}).get(k, 0)) for k in ("relevance", "novelty", "value", "timeliness", "credibility")}
        ms = round((time.perf_counter() - started) * 1000)
        return AuditResult(
            scores=scores,
            reason=str(parsed.get("reason", "")),
            auditor=f"ai:{model}",
            model=model,
            prompt_tokens=int(usage.get("prompt_tokens", 0)),
            completion_tokens=int(usage.get("completion_tokens", 0)),
            audit_ms=ms,
        )
