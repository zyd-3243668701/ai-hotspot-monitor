#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""演练：AI 版热点审核（zero-shot 基线，可切换 few-shot）

用法：
    python 演练/audit_ai.py --dry-run     # 只打印将要发送的 prompt，不需要 key
    python 演练/audit_ai.py               # zero-shot 审核
    python 演练/audit_ai.py --few-shot    # 带 few-shot 样例的审核

配置（环境变量，或写在 演练/.env 里，一行一个 KEY=VALUE）：
    AI_API_KEY   必填，你的 API Key
    AI_BASE_URL  可选，默认 https://api.deepseek.com/v1（任何 OpenAI 兼容接口都行）
    AI_MODEL     可选，默认 deepseek-chat

输出：
    trace_ai.jsonl  结构化日志（和规则版的 trace.jsonl 同构，可直接对比）
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DATA_FILE = BASE_DIR / "data.jsonl"
FEW_SHOT_FILE = BASE_DIR / "few_shot.jsonl"
TRACE_FILE = BASE_DIR / "trace_ai.jsonl"
RULE_TRACE_FILE = BASE_DIR / "trace.jsonl"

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

SYSTEM_PROMPT = """你是一名技术内容评审员，负责给 AI 领域热点打分。
目标读者：程序员，以及正在读 AI 相关专业的大学生。对他们“有价值”= 能指导学习、工作或职业判断。

评分维度（每项 0-10 的整数）：
- relevance  相关性：是否真的与 AI 技术/产业相关，还是强行蹭概念
- novelty    信息增量：有没有新事实、新数据、新观点，还是通稿、复述、标题党
- value      受众价值：对上述读者有没有实际用处
- timeliness 时效：按发布时间判断，越新越高
- credibility 信源：官方/一手高，营销号/自媒体低

判断口径：
- 明星代言、娱乐八卦、纯标题党：relevance、novelty、value 都给低分
- 厂商通稿，有数字但没有产品信息：value 低
- 有具体数字、可立即使用（开源/文档/API/教程/修复）：给高分
- 拿不准就如实给中间分，不要为了显得果断而硬给极端分

只输出 JSON，不要任何其他文字：
{"scores":{"relevance":0,"novelty":0,"value":0,"timeliness":0,"credibility":0},"reason":"一句话，必须引用内容里的具体依据"}"""


def load_env_file() -> None:
    env_path = BASE_DIR / ".env"
    if not env_path.exists():
        return
    for raw in env_path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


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
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        },
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        body = json.loads(response.read().decode("utf-8"))
    content = body["choices"][0]["message"]["content"]
    return parse_json(content), body.get("usage", {})


def total_of(scores: dict) -> float:
    return round(sum(float(scores.get(k, 0)) * w for k, w in WEIGHTS.items()), 2)


def verdict_of(total: float) -> str:
    if total >= 7.0:
        return "push"
    if total >= 4.0:
        return "review"
    return "drop"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--few-shot", action="store_true", help="带上 few_shot.jsonl 里的样例")
    parser.add_argument("--dry-run", action="store_true", help="只打印 prompt，不调用 API")
    parser.add_argument("--limit", type=int, default=0, help="只跑前 N 条")
    args = parser.parse_args()

    load_env_file()
    base_url = os.environ.get("AI_BASE_URL", "https://api.deepseek.com/v1")
    model = os.environ.get("AI_MODEL", "deepseek-chat")
    api_key = os.environ.get("AI_API_KEY", "")

    items = read_jsonl(DATA_FILE)
    if args.limit:
        items = items[: args.limit]
    examples = read_jsonl(FEW_SHOT_FILE) if args.few_shot else []

    events: list[dict] = []

    def log(**fields) -> None:
        events.append({"ts": datetime.now(TZ).isoformat(timespec="milliseconds"), **fields})

    if args.dry_run:
        print("=== system ===")
        print(SYSTEM_PROMPT)
        if examples:
            print(f"\n=== few-shot（{len(examples)} 条）===")
            for example in examples:
                print(json.dumps(example, ensure_ascii=False))
        print(f"\n=== 将审核 {len(items)} 条 ===")
        for item in items:
            print(json.dumps(item, ensure_ascii=False))
        return 0

    if not api_key:
        print("缺少 AI_API_KEY。", file=sys.stderr)
        print("在 演练/.env 里写一行：AI_API_KEY=你的key", file=sys.stderr)
        print("或先运行：python 演练/audit_ai.py --dry-run 看要发什么", file=sys.stderr)
        return 2

    t0 = time.perf_counter()
    log(step="start", model=model, base_url=base_url, few_shot=len(examples))

    results = []
    totals = {"prompt_tokens": 0, "completion_tokens": 0}
    for item in items:
        started = time.perf_counter()
        try:
            parsed, usage = chat(build_messages(item, examples), base_url, api_key, model)
        except (urllib.error.URLError, urllib.error.HTTPError, KeyError, ValueError) as exc:
            log(step="error", id=item["id"], error=str(exc))
            print(f"[失败] {item['id']}: {exc}", file=sys.stderr)
            continue
        scores = {k: int(parsed.get("scores", {}).get(k, 0)) for k in WEIGHTS}
        total = total_of(scores)
        verdict = verdict_of(total)
        latency = round((time.perf_counter() - started) * 1000)
        for key in totals:
            totals[key] += int(usage.get(key, 0))
        log(
            step="audit",
            id=item["id"],
            title=item["title"],
            scores=scores,
            total=total,
            verdict=verdict,
            reason=parsed.get("reason", ""),
            latency_ms=latency,
            usage=usage,
        )
        results.append({"id": item["id"], "title": item["title"], "scores": scores, "total": total, "verdict": verdict, "reason": parsed.get("reason", "")})

    counts = {v: sum(1 for r in results if r["verdict"] == v) for v in ("push", "review", "drop")}
    log(step="summary", **counts, total_ms=round((time.perf_counter() - t0) * 1000), usage=totals)
    TRACE_FILE.write_text("\n".join(json.dumps(e, ensure_ascii=False) for e in events) + "\n", encoding="utf-8")

    print(f"\n{'ID':<7}{'总分':<7}{'结论':<9}{'理由'}")
    print("-" * 78)
    for r in results:
        print(f"{r['id']:<7}{r['total']:<7}{r['verdict']:<9}{r['reason']}")
        print("       " + "  ".join(f"{DIM_NAMES[k]}={v}" for k, v in r["scores"].items()))
    print("-" * 78)
    print(f"结果: push={counts['push']}  review={counts['review']}  drop={counts['drop']}")
    print(f"token: 输入 {totals['prompt_tokens']} / 输出 {totals['completion_tokens']}")

    rule = {r["id"]: r["verdict"] for r in read_jsonl(RULE_TRACE_FILE) if r.get("step") == "audit"}
    if rule:
        print("\n与规则版对比：")
        changed = 0
        for r in results:
            before = rule.get(r["id"])
            if before and before != r["verdict"]:
                changed += 1
                print(f"  {r['id']}: {before} -> {r['verdict']}  （{r['reason']}）")
        if not changed:
            print("  结论完全一致")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
