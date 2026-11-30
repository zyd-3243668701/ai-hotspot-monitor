# -*- coding: utf-8 -*-
"""命令行入口：python -m app.cli <command>

命令：
    doctor       打印配置摘要（密钥打码）并写一条 JSONL 日志
    search       多源搜索（M1 实现）
    audit-batch  对原始数据批量审核（M3 实现）
    run          跑一轮完整管道（M5 实现）
    why <id>     解释某条记录的判定依据（M4 实现）
"""
from __future__ import annotations

import argparse
import sys
from typing import Callable


def cmd_doctor(_args: argparse.Namespace) -> int:
    from app import models
    from app.config import mask_secret, settings
    from app.logger import logger

    s = settings
    api_key = s.ai_api_key()
    smtp_pw = s.smtp_password()
    print("=" * 60)
    print("AI 热点监控 · 配置摘要")
    print("=" * 60)
    print(f"server      : http://{s.get('server.host', '127.0.0.1')}:{s.get('server.port', 8010)}")
    print(f"scan        : enabled={s.get('scan.enabled')}  interval={s.get('scan.interval_hours')}h"
          f"  run_on_startup={s.get('scan.run_on_startup')}")
    print("sources     : " + "  ".join(
        f"{k}={'on' if v else 'off'}" for k, v in (s.get('sources') or {}).items()))
    weights = s.weights()
    print("weights     : " + "  ".join(f"{k}={weights.get(k, 0):.2f}" for k in models.DIMS))
    th = s.thresholds()
    print(f"thresholds  : push>={th.get('push_min', 7.0)}  review>={th.get('review_min', 4.0)}"
          f"  notify(novelty>={th.get('notify_novelty_min', 7)}, timeliness>={th.get('notify_timeliness_min', 6)})")
    print(f"audit       : engine={s.get('ai.engine')}  model={s.ai_model()}  few_shot={s.get('ai.few_shot')}"
          f"  fallback={s.get('ai.fallback')}  base_url={s.ai_base_url()}")
    print(f"notify      : dry_run={s.get('notify.dry_run')}  enabled={s.get('notify.enabled')}"
          f"  smtp={s.get('notify.smtp_host')}:{s.get('notify.smtp_port')}  to={s.get('notify.mail_to')}")
    print(f"secrets     : AI_API_KEY={'set(' + mask_secret(api_key) + ')' if api_key else 'NOT SET'}"
          f"  SMTP_PASSWORD={'set' if smtp_pw else 'NOT SET'}")
    print(f"keywords    : {s.get('keywords.initial')}")
    print("=" * 60)
    event = logger.log(step="doctor", command="doctor", ok=True, log_dir=str(logger.log_dir))
    print(f"已写一条测试日志 -> {logger.log_dir / ('events-' + event['ts'][:10].replace('-', '') + '.jsonl')}")
    return 0


def cmd_search(args: argparse.Namespace) -> int:
    import time

    from app.config import settings
    from app.logger import logger
    from app.sources.registry import build_sources

    keywords = [args.keyword] if args.keyword else list(settings.get("keywords.initial") or [])
    sources = build_sources(settings)
    if not sources:
        print("没有启用的信息源（请检查 config/config.toml [sources]）", file=sys.stderr)
        return 1
    logger.log(step="search.start", keywords=keywords, sources=[s.name for s in sources])
    all_items = []
    for kw in keywords:
        for src in sources:
            t0 = time.perf_counter()
            try:
                items = src.search(kw)
                ms = round((time.perf_counter() - t0) * 1000)
                logger.log(step="source.search", keyword=kw, source=src.name, ok=True, count=len(items), ms=ms)
                print(f"[{kw}] {src.display_name}: {len(items)} 条（{ms}ms）")
                all_items.extend(items)
            except Exception as exc:  # 单源失败不拖垮整批
                ms = round((time.perf_counter() - t0) * 1000)
                logger.log(step="source.search", keyword=kw, source=src.name, ok=False, error=str(exc), ms=ms)
                print(f"[{kw}] {src.display_name}: 失败 - {exc}", file=sys.stderr)
    print("\n" + "=" * 78)
    print(f"{'SOURCE':<14}{'TITLE':<40}{'PUBLISHED'}")
    print("-" * 78)
    for it in all_items:
        print(f"{it.source:<14}{it.title[:38]:<40}{it.published_at}")
        print(f"{'':<14}{it.url}")
        if it.summary:
            print(f"{'':<14}{it.summary[:100]}")
    print("=" * 78)
    logger.log(step="search.summary", total=len(all_items))
    print(f"共 {len(all_items)} 条（日志已写入 data/events-*.jsonl）")
    return 0


def cmd_audit_batch(args: argparse.Namespace) -> int:
    import json as _json
    import time as _time
    from pathlib import Path

    from app.config import settings
    from app.logger import logger
    from app.models import DIM_NAMES, RawItem
    from app.pipeline.audit.ai import AIAuditor, SYSTEM_PROMPT
    from app.pipeline.audit.rule import RuleAuditor
    from app.pipeline.scorer import compute

    path = Path(args.input)
    if not path.exists():
        print(f"输入文件不存在: {path}", file=sys.stderr)
        return 1
    items = [RawItem(**_json.loads(line)) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    weights = settings.weights()
    th = settings.thresholds()

    if args.dry_run:
        print("=== system prompt ===")
        print(SYSTEM_PROMPT)
        from app.pipeline.audit.ai import FEW_SHOT_FILE

        if args.few_shot:
            from app.pipeline.audit.ai import read_jsonl

            ex = read_jsonl(FEW_SHOT_FILE)
            print(f"\n=== few-shot（{len(ex)} 条）===")
            for e in ex:
                print(_json.dumps(e, ensure_ascii=False))
        print(f"\n=== 将审核 {len(items)} 条（engine={args.engine}, few_shot={args.few_shot}）===")
        for it in items:
            print(_json.dumps(it.to_dict(), ensure_ascii=False))
        return 0

    if args.engine == "ai":
        if not settings.ai_api_key():
            print("缺少 AI_API_KEY（config/.env 或环境变量），可用 --dry-run 预览 prompt", file=sys.stderr)
            return 2
        auditor = AIAuditor(settings, few_shot=args.few_shot)
    else:
        auditor = RuleAuditor()

    logger.log(step="audit-batch.start", engine=args.engine, few_shot=args.few_shot, count=len(items))
    results = []
    for it in items:
        t0 = _time.perf_counter()
        try:
            res = auditor.audit(it, content=it.summary)
            total, verdict = compute(res.scores, weights, th.get("push_min", 7.0), th.get("review_min", 4.0))
            ms = round((_time.perf_counter() - t0) * 1000)
            logger.log(step="audit", id=it.url[:24], title=it.title[:40], engine=args.engine,
                       scores=res.scores, total=total, verdict=verdict, reason=res.reason[:120], ms=ms)
            results.append({"item": it.to_dict(), "audit": {
                "scores": res.scores, "total": total, "verdict": verdict,
                "reason": res.reason, "auditor": res.auditor,
                "prompt_tokens": res.prompt_tokens, "completion_tokens": res.completion_tokens, "audit_ms": ms,
            }})
        except Exception as exc:  # noqa: BLE001 单条失败跳过，不拖垮整批
            logger.log(step="audit.error", id=it.url[:24], engine=args.engine, error=str(exc))
            print(f"[失败] {it.title[:40]}: {exc}", file=sys.stderr)

    out_path = Path(f"data/audit-{args.engine}.jsonl")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", encoding="utf-8") as fh:
        for r in results:
            fh.write(_json.dumps(r, ensure_ascii=False) + "\n")
    counts = {"push": 0, "review": 0, "drop": 0}
    for r in results:
        counts[r["audit"]["verdict"]] += 1
    logger.log(step="audit-batch.summary", engine=args.engine, ok=len(results), failed=len(items) - len(results), **counts)
    print("\n" + "=" * 78)
    print(f"{'TITLE':<40}{'TOTAL':<7}{'VERDICT':<9}REASON")
    print("-" * 78)
    for r in results:
        a = r["audit"]
        print(f"{r['item']['title'][:38]:<40}{a['total']:<7}{a['verdict']:<9}{a['reason'][:60]}")
    print("=" * 78)
    print(f"结果: push={counts['push']} review={counts['review']} drop={counts['drop']}（失败 {len(items) - len(results)}）")
    print(f"已写: {out_path}")
    return 0


def cmd_export_eval(args: argparse.Namespace) -> int:
    """导出人工标注样本 CSV（用于审核质量评估）。"""
    import csv
    import random
    from pathlib import Path

    from app.storage import Storage

    st = Storage()
    items = st.list_items(limit=args.limit or 100, order="recent")
    if not items:
        print("库里没有条目", file=sys.stderr)
        st.close()
        return 1
    random.shuffle(items)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(["item_id", "title", "source", "verdict", "weighted_total", "reason",
                         "human_label", "human_note"])
        for it in items:
            writer.writerow([it["item_id"], it["title"], it["source"], it["verdict"],
                             it["weighted_total"], (it.get("reason") or "")[:150], "", ""])
    print(f"已导出 {len(items)} 条待标注样本 -> {out}")
    print("标注方法：human_label 填 push/review/drop（你認為正确的人工判定），human_note 可写备注")
    st.close()
    return 0


def cmd_eval_report(args: argparse.Namespace) -> int:
    """读取人工标注 CSV，计算 AI 判定与人工判定的一致率/混淆矩阵。"""
    import csv
    from collections import Counter
    from pathlib import Path

    path = Path(args.csv)
    if not path.exists():
        print(f"文件不存在: {path}", file=sys.stderr)
        return 1
    rows = []
    with path.open(encoding="utf-8-sig") as fh:
        for row in csv.DictReader(fh):
            label = (row.get("human_label") or "").strip().lower()
            if label in ("push", "review", "drop"):
                rows.append((row.get("verdict", ""), label))
    if not rows:
        print("没有已标注样本（human_label 需填 push/review/drop）", file=sys.stderr)
        return 1
    total = len(rows)
    correct = sum(1 for ai, human in rows if ai == human)
    matrix = Counter((ai, human) for ai, human in rows)
    print("=" * 60)
    print(f"样本数: {total}   一致率: {correct}/{total} = {correct / total:.1%}")
    print("-" * 60)
    print("混淆矩阵（行=AI，列=人工）:")
    labels = ["push", "review", "drop"]
    print(f"{'':<8}" + "".join(f"{lb:<10}" for lb in labels))
    for ai in labels:
        print(f"{ai:<8}" + "".join(f"{matrix.get((ai, lb), 0):<10}" for lb in labels))
    print("=" * 60)
    return 0


def cmd_cleanup(args: argparse.Namespace) -> int:
    """清理指定轮次数据（演示/验证轮、旧数据），让列表回到真实结果。"""
    from app.logger import logger
    from app.storage import Storage

    st = Storage()
    if args.run:
        runs = [r.strip() for r in args.run.split(",") if r.strip()]
    elif args.keep:
        all_runs = [r["run_id"] for r in st.list_runs(500)]
        runs = all_runs[int(args.keep):]
    else:
        print("需要 --run <id1,id2> 或 --keep <N>", file=sys.stderr)
        st.close()
        return 1
    if not runs:
        print("没有要清理的轮次")
        st.close()
        return 0
    deleted = 0
    with st._lock:
        for rid in runs:
            cur = st._conn.execute("DELETE FROM items WHERE run_id=?", (rid,))
            deleted += cur.rowcount
            st._conn.execute("DELETE FROM runs WHERE run_id=?", (rid,))
        st._conn.commit()
    logger.log(step="cleanup", runs=runs, items_deleted=deleted)
    print(f"已清理 {len(runs)} 个轮次，删除 {deleted} 条记录")
    st.close()
    return 0


def cmd_compare(args: argparse.Namespace) -> int:
    """对比两份审核结果（换 prompt / 样例 / 引擎后，同批数据结论变化）。"""
    import json as _json
    from pathlib import Path

    def load(path: str) -> dict:
        out = {}
        for line in Path(path).read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            r = _json.loads(line)
            key = r["item"]["url"]
            out[key] = r
        return out

    a = load(args.a)
    b = load(args.b)
    common = sorted(set(a) & set(b))
    if not common:
        print("两份结果没有共同的条目（按 URL 对齐）", file=sys.stderr)
        return 1
    print("=" * 78)
    print(f"A={args.a}（{len(a)} 条）  B={args.b}（{len(b)} 条）  共同 {len(common)} 条")
    print("-" * 78)
    changed = 0
    for key in common:
        ra, rb = a[key]["audit"], b[key]["audit"]
        title = a[key]["item"]["title"]
        if ra["verdict"] != rb["verdict"]:
            changed += 1
            print(f"变化  {ra['verdict']:>6} → {rb['verdict']:<6} {title[:40]}")
            print(f"      A: {ra['total']}  {ra['reason'][:60]}")
            print(f"      B: {rb['total']}  {rb['reason'][:60]}")
        else:
            delta = round(rb["total"] - ra["total"], 2)
            flag = f"（分数差 {delta:+}）" if delta else ""
            print(f"一致  {ra['verdict']:>6}        {title[:40]}{flag}")
    print("-" * 78)
    print(f"结论变化 {changed}/{len(common)} 条")
    print("=" * 78)
    return 0


def cmd_run(args: argparse.Namespace) -> int:
    import time as _t

    from app.config import settings
    from app.logger import logger

    if args.once:
        from app.pipeline.runner import run_pipeline

        result = run_pipeline(trigger="cli", settings=settings)
        logger.log(step="cli.run.done", run_id=result["run_id"], total_ms=result["total_ms"],
                   raw=result["raw"], kept=result["kept"], degraded=result["degraded"],
                   push=result["push"], review=result["review"], drop=result["drop"], failed=result["failed"])
        print("\n" + "=" * 60)
        print(f"RUN {result['run_id']}  耗时 {result['total_ms']}ms")
        print(f"关键词 {result['keywords']}  原始 {result['raw']} 条 → 去重后 {result['kept']} 条（降级 {result['degraded']}）")
        print(f"push={result['push']} review={result['review']} drop={result['drop']} failed={result['failed']}")
        print("=" * 60)
        return 0

    from app.scheduler import ScanScheduler

    sched = ScanScheduler(settings)
    sched.start()
    print("定时扫描已启动（Ctrl+C 退出）。scan.enabled =", settings.get("scan.enabled"))
    try:
        while True:
            _t.sleep(3600)
    except KeyboardInterrupt:
        sched.stop()
        print("已停止")
    return 0


def cmd_why(args: argparse.Namespace) -> int:
    from app.logger import logger
    from app.models import DIM_NAMES, WEIGHTS_DEFAULT
    from app.storage import Storage

    st = Storage()
    rec = st.get_item(args.item_id)
    if not rec:
        print(f"未找到记录: {args.item_id}", file=sys.stderr)
        st.close()
        return 1
    weights = WEIGHTS_DEFAULT
    print("=" * 70)
    print(f"标题     : {rec['title']}")
    print(f"URL      : {rec['url']}")
    print(f"关键词   : {rec['keyword']}  来源: {rec['source']}  发布时间: {rec['published_at']}")
    print(f"抓取     : status={rec['fetch_status']}  fetched_at={rec['fetched_at']}")
    print(f"去重     : " + (f"重复自 {rec['dedup_of']}" if rec.get("dedup_of") else "独立条目"))
    print("-" * 70)
    scores = rec.get("scores") or {}
    for dim in ("relevance", "novelty", "value", "timeliness", "credibility"):
        print(f"  {DIM_NAMES[dim]:<6} {scores.get(dim, 0)}/10  × 权重 {weights.get(dim, 0):.2f}")
    total = rec["weighted_total"]
    print(f"  加权总分 {total}  →  verdict: {rec['verdict'].upper()}")
    print(f"  理由: {rec['reason']}")
    print("-" * 70)
    print(f"auditor={rec['auditor']}  model={rec.get('model') or '-'}  "
          f"tokens in={rec.get('prompt_tokens', 0)} out={rec.get('completion_tokens', 0)}  "
          f"audit_ms={rec.get('audit_ms', 0)}  created={rec['created_at']}")
    print(f"摘要: {rec.get('summary') or ''}")
    print(f"正文: {(rec.get('content') or '')[:300]}")
    print("=" * 70)
    logger.log(step="why", item_id=rec["item_id"], verdict=rec["verdict"], total=total)
    st.close()
    return 0


def cmd_todo(name: str, milestone: str) -> Callable[[argparse.Namespace], int]:
    def run(_args: argparse.Namespace) -> int:
        print(f"[{name}] 将在里程碑 {milestone} 实现")
        return 0

    return run


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="ai-monitor", description="AI 热点监控工具")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("doctor", help="配置摘要 + 测试日志")
    p_search = sub.add_parser("search", help="多源搜索")
    p_search.add_argument("--keyword", default=None, help="关键词（缺省用配置的 initial）")
    p_ab = sub.add_parser("audit-batch", help="批量审核（规则版/AI 版，输出同构 JSON）")
    p_ab.add_argument("--input", default="data/raw-items.jsonl", help="RawItem JSONL 文件")
    p_ab.add_argument("--engine", choices=["rule", "ai"], default="ai")
    p_ab.add_argument("--few-shot", dest="few_shot", action="store_true", default=True)
    p_ab.add_argument("--no-few-shot", dest="few_shot", action="store_false")
    p_ab.add_argument("--dry-run", action="store_true", help="只打印 prompt，不调用 API")
    p_run = sub.add_parser("run", help="跑一轮完整管道")
    p_run.add_argument("--once", action="store_true", help="立即执行一轮（非调度）")
    p_why = sub.add_parser("why", help="解释一条记录的判定依据")
    p_why.add_argument("item_id", help="记录 id（item_id 或 url 片段）")
    p_cmp = sub.add_parser("compare", help="对比两份 audit-batch 结果（标准 4）")
    p_cmp.add_argument("a", help="结果 A（如 data/audit-rule.jsonl）")
    p_cmp.add_argument("b", help="结果 B（如 data/audit-ai.jsonl）")
    p_clean = sub.add_parser("cleanup", help="清理指定轮次数据")
    p_clean.add_argument("--run", default="", help="run_id（逗号分隔）")
    p_clean.add_argument("--keep", type=int, default=0, help="只保留最近 N 轮")
    p_ee = sub.add_parser("export-eval", help="导出人工标注样本 CSV")
    p_ee.add_argument("--out", default="data/eval-sample.csv")
    p_ee.add_argument("--limit", type=int, default=100)
    p_er = sub.add_parser("eval-report", help="读取标注 CSV 计算一致率与混淆矩阵")
    p_er.add_argument("--csv", default="data/eval-sample.csv")

    args = parser.parse_args(argv)
    handlers: dict[str, Callable[[argparse.Namespace], int]] = {
        "doctor": cmd_doctor,
        "search": cmd_search,
        "audit-batch": cmd_audit_batch,
        "run": cmd_run,
        "why": cmd_why,
        "compare": cmd_compare,
        "cleanup": cmd_cleanup,
        "export-eval": cmd_export_eval,
        "eval-report": cmd_eval_report,
    }
    return handlers[args.command](args)


if __name__ == "__main__":
    sys.exit(main())
