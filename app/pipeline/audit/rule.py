# -*- coding: utf-8 -*-
"""规则版审核：迁移自 演练/audit.py（词表与 score_* 保持同构，断网可跑）。

唯一差异：时效打分不再写死"现在"，改为调用时注入（默认当前时间），
保证跑管道时分数反映真实时效，测试时可固定 now 复现。
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from app.models import AuditResult, DIM_NAMES, RawItem
from app.pipeline.audit.base import Auditor

TZ = timezone(timedelta(hours=8))

AI_TERMS = [
    "模型", "大模型", "LLM", "推理", "训练", "开源", "权重", "Agent", "智能体",
    "算力", "copilot", "deepseek", "gpt", "多模态", "微调", "RAG", "向量",
    "代码", "漏洞", "算法", "芯片", "github", "pr",
]
JUNK_TERMS = ["明星", "代言", "官宣", "粉丝", "震惊", "取代", "转行", "还敢", "看完", "吃瓜", "联名款"]
MARKETING_TERMS = ["震撼", "颠覆", "引领", "里程碑", "重磅", "刷屏", "历史性", "拉满"]
ACTIONABLE_TERMS = ["开源", "权重", "文档", "免费", "教程", "可用", "API", "基准", "修复", "PR", "下载", "试用", "建议"]
SOURCE_SCORE = {
    "github": 8,
    "hackernews": 8,
    "google_news": 6,
    "arxiv": 8,
    "official_blog": 8,
    "公司新闻稿": 4,
    "某自媒体": 2,
    "娱乐头条": 1,
}


def _payload(item: RawItem, content: str) -> dict:
    return {
        "title": item.title,
        "content": content or item.summary,
        "source": item.source,
        "published": item.published_at,
        "meta": item.source_meta or {},
    }


def score_relevance(item: dict) -> tuple[int, str]:
    text = (item["title"] + item["content"]).lower()
    hits = [t for t in AI_TERMS if t.lower() in text]
    junk = [t for t in JUNK_TERMS if t in text]
    score = max(0, min(10, len(hits) * 2 - len(junk) * 3))
    detail = f"命中AI词 {len(hits)} 个" + (f"，蹭概念词 {len(junk)} 个" if junk else "")
    return score, detail


def score_novelty(item: dict) -> tuple[int, str]:
    text = item["title"] + item["content"]
    score = 4
    reasons = []
    if any(ch.isdigit() for ch in text):
        score += 2
        reasons.append("含具体数字")
    if any(w in text for w in ["发布", "开源", "上线", "更新", "新增"]):
        score += 2
        reasons.append("有新动态")
    junk = sum(1 for w in JUNK_TERMS if w in text)
    if junk:
        score -= junk
        reasons.append(f"标题党词 {junk} 个")
    score -= 2 * sum(1 for w in MARKETING_TERMS if w in text)
    return max(0, min(10, score)), "，".join(reasons) if reasons else "无新增信息"


def score_value(item: dict) -> tuple[int, str]:
    text = item["title"] + item["content"]
    actions = [w for w in ACTIONABLE_TERMS if w in text]
    score = 2 + min(6, 2 * len(actions))
    score -= 3 * sum(1 for w in JUNK_TERMS if w in text)
    score -= 2 * sum(1 for w in MARKETING_TERMS if w in text)
    detail = f"可行动信息 {len(actions)} 处" if actions else "无可直接使用的信息"
    return max(0, min(10, score)), detail


def score_timeliness(item: dict, now: datetime) -> tuple[int, str]:
    try:
        published = datetime.fromisoformat(item["published"])
        if published.tzinfo is None:
            published = published.replace(tzinfo=TZ)
    except (ValueError, TypeError):
        return 3, "发布时间缺失（偏旧）"
    hours = (now - published).total_seconds() / 3600
    if hours <= 6:
        return 10, f"{hours:.1f} 小时内"
    if hours <= 24:
        return 8, f"{hours:.1f} 小时前"
    if hours <= 72:
        return 5, f"{hours:.0f} 小时前"
    return 3, f"{hours:.0f} 小时前（偏旧）"


def score_credibility(item: dict) -> tuple[int, str]:
    key = item["source"].lower()
    score = SOURCE_SCORE.get(key, 5)
    detail = f"信源「{item['source']}」"
    if key == "github":
        stars = int(item.get("meta", {}).get("stars") or 0)
        if stars >= 1000:
            score = 9
        elif stars >= 100:
            score = 8
        elif stars >= 10:
            score = 7
        elif stars >= 5:
            score = 6
        else:
            score = 3  # 玩具项目/低热度
        detail += f"，stars={stars}"
    return score, detail


def explain(scores: dict, verdict: str) -> str:
    ranked = sorted(scores.items(), key=lambda kv: kv[1])
    if verdict == "push":
        top = ranked[-2:][::-1]
        return "高价值原因：" + "、".join(f"{DIM_NAMES[k]} {v}/10" for k, v in top)
    low = [f"{DIM_NAMES[k]} {v}/10" for k, v in ranked[:2]]
    prefix = "边界情况：" if verdict == "review" else "低价值原因："
    return prefix + "、".join(low)


class RuleAuditor(Auditor):
    name = "rule"

    def __init__(self, now: datetime | None = None) -> None:
        # 固定 now 供测试/复现；None 时每次用当前时间
        self._now = now

    def audit(self, item: RawItem, content: str) -> AuditResult:
        payload = _payload(item, content)
        now = self._now or datetime.now(TZ)
        scorers = {
            "relevance": score_relevance,
            "novelty": score_novelty,
            "value": score_value,
            "timeliness": lambda it: score_timeliness(it, now),
            "credibility": score_credibility,
        }
        scores, details = {}, {}
        for name, fn in scorers.items():
            scores[name], details[name] = fn(payload)
        # GitHub 低热度项目降权（规则版与 AI 版口径对齐：stars<10 玩具项目不吹高）
        if item.source.lower() == "github":
            stars = int((item.source_meta or {}).get("stars") or 0)
            if stars < 10:
                scores["relevance"] = min(scores["relevance"], 6)
                scores["value"] = min(scores["value"], 5)
                details["credibility"] += f"（低热度项目降权 stars={stars}）"
        from app.models import weighted_total, verdict_of

        total = weighted_total(scores, {"relevance": 0.30, "novelty": 0.25, "value": 0.25, "timeliness": 0.10, "credibility": 0.10})
        verdict = verdict_of(total)
        return AuditResult(
            scores=scores,
            reason=explain(scores, verdict) + f"（{details['novelty']}；{details['credibility']}）",
            auditor=self.name,
        )
