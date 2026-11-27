# -*- coding: utf-8 -*-
"""
演练：规则版 AI 热点审核（未来把 score_* 换成真正的 AI 调用，其余结构不用动）

设计要点：
1. 五个维度独立打分（0-10），加权求和 —— 这就是 rubric
2. 三分类：push / review / drop —— 不用脆弱的二分类
3. 全过程写入 trace.jsonl（结构化日志），每条记录都带理由
4. 不调用任何 API，断网可跑，结果可复现
"""

from __future__ import annotations

import json
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DATA_FILE = BASE_DIR / "data.jsonl"
TRACE_FILE = BASE_DIR / "trace.jsonl"

# 固定"现在"，让时效分可复现
NOW = datetime(2026, 11, 20, 20, 30, tzinfo=timezone(timedelta(hours=8)))
TZ = timezone(timedelta(hours=8))

WEIGHTS = {
    "relevance": 0.30,
    "novelty": 0.25,
    "value": 0.25,
    "timeliness": 0.10,
    "credibility": 0.10,
}
DIM_NAMES = {
    "relevance": "相关性",
    "novelty": "信息增量",
    "value": "受众价值",
    "timeliness": "时效",
    "credibility": "信源",
}

AI_TERMS = [
    "模型", "大模型", "LLM", "推理", "训练", "开源", "权重", "Agent", "智能体",
    "算力", "copilot", "deepseek", "gpt", "多模态", "微调", "RAG", "向量",
    "代码", "漏洞", "算法", "芯片", "github", "pr",
]
JUNK_TERMS = ["明星", "代言", "官宣", "粉丝", "震惊", "取代", "转行", "还敢", "看完", "吃瓜", "联名款"]
MARKETING_TERMS = ["震撼", "颠覆", "引领", "里程碑", "重磅", "刷屏", "历史性", "拉满"]
ACTIONABLE_TERMS = ["开源", "权重", "文档", "免费", "教程", "可用", "API", "基准", "修复", "PR", "下载", "试用", "建议"]
SOURCE_SCORE = {
    "github trending": 9,
    "github blog": 9,
    "arxiv": 8,
    "官方博客": 8,
    "公司新闻稿": 4,
    "某自媒体": 2,
    "娱乐头条": 1,
}

_events: list[dict] = []


def log(**fields) -> dict:
    """记一条结构化事件（同时进内存列表和 stdout）。"""
    event = {"ts": datetime.now(TZ).isoformat(timespec="milliseconds"), **fields}
    _events.append(event)
    return event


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


def score_timeliness(item: dict) -> tuple[int, str]:
    published = datetime.fromisoformat(item["published"])
    hours = (NOW - published).total_seconds() / 3600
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
    return score, f"信源「{item['source']}」"


def verdict_of(total: float) -> str:
    if total >= 7.0:
        return "push"
    if total >= 4.0:
        return "review"
    return "drop"


def explain(scores: dict, verdict: str) -> str:
    ranked = sorted(scores.items(), key=lambda kv: kv[1])
    if verdict == "push":
        top = ranked[-2:][::-1]
        return "高价值原因：" + "、".join(f"{DIM_NAMES[k]} {v}/10" for k, v in top)
    low = [f"{DIM_NAMES[k]} {v}/10" for k, v in ranked[:2]]
    prefix = "边界情况：" if verdict == "review" else "低价值原因："
    return prefix + "、".join(low)


def main() -> None:
    t0 = time.perf_counter()
    log(step="start", data_file=str(DATA_FILE))

    items = []
    with DATA_FILE.open(encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line:
                items.append(json.loads(line))
    log(step="load", count=len(items), ms=round((time.perf_counter() - t0) * 1000))

    results = []
    for item in items:
        t1 = time.perf_counter()
        scorers = {
            "relevance": score_relevance,
            "novelty": score_novelty,
            "value": score_value,
            "timeliness": score_timeliness,
            "credibility": score_credibility,
        }
        scores, details = {}, {}
        for name, fn in scorers.items():
            scores[name], details[name] = fn(item)
        total = round(sum(scores[k] * WEIGHTS[k] for k in WEIGHTS), 2)
        verdict = verdict_of(total)
        reason = explain(scores, verdict)
        ms = round((time.perf_counter() - t1) * 1000)

        log(
            step="audit",
            id=item["id"],
            title=item["title"],
            scores=scores,
            details=details,
            total=total,
            verdict=verdict,
            reason=reason,
            ms=ms,
        )
        results.append({**item, "scores": scores, "total": total, "verdict": verdict, "reason": reason})

    counts = {v: sum(1 for r in results if r["verdict"] == v) for v in ("push", "review", "drop")}
    log(step="summary", **counts, total_ms=round((time.perf_counter() - t0) * 1000))

    TRACE_FILE.write_text(
        "\n".join(json.dumps(e, ensure_ascii=False) for e in _events) + "\n",
        encoding="utf-8",
    )

    print("\n" + "=" * 78)
    print(f"{'ID':<7}{'总分':<7}{'结论':<9}{'理由'}")
    print("-" * 78)
    for r in results:
        print(f"{r['id']:<7}{r['total']:<7}{r['verdict']:<9}{r['reason']}")
        print(f"       {r['title']}")
        print(f"       维度: " + "  ".join(f"{DIM_NAMES[k]}={v}" for k, v in r["scores"].items()))
        print()
    print("=" * 78)
    print(f"结果: push={counts['push']}  review={counts['review']}  drop={counts['drop']}")
    print(f"日志: {TRACE_FILE}（共 {len(_events)} 条事件）")


if __name__ == "__main__":
    main()
