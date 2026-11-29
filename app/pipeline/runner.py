# -*- coding: utf-8 -*-
"""全管道编排：关键词 → 多源搜索 → 去重 → 抓正文 → 审核 → 存储 → 汇总。

审核失败按 config 降级（ai → rule）；单条失败跳过不中断整批。
"""
from __future__ import annotations

import time
from datetime import datetime

from app.config import Settings, settings as default_settings
from app.logger import logger
from app.models import AuditedItem, RawItem, item_id_of, now_iso
from app.pipeline.dedup import dedup
from app.pipeline.fetcher import fetch_many
from app.pipeline.scorer import compute


def _load_keywords(settings: Settings, storage) -> list[str]:
    words = list(settings.get("keywords.initial") or [])
    for k in storage.list_keywords():
        if k["active"] and k["word"] not in words:
            words.append(k["word"])
    return words


def run_pipeline(trigger: str = "cli", settings: Settings | None = None, storage=None,
                 sources: list | None = None) -> dict:
    from app.storage import Storage

    settings = settings or default_settings
    storage = storage or Storage()
    t0 = time.perf_counter()
    run_id = "run-" + datetime.now().strftime("%Y%m%d-%H%M%S")
    logger.log(step="run.start", run_id=run_id, trigger=trigger)
    storage.start_run(run_id, 0)

    keywords = _load_keywords(settings, storage)
    storage.upsert_keywords(keywords)
    storage.start_run(run_id, len(keywords))
    logger.log(step="run.keywords", run_id=run_id, keywords=keywords)

    from app.sources.registry import build_sources

    source_list = sources if sources is not None else build_sources(settings)
    raw_items: list[RawItem] = []
    for src in source_list:
        if src.kind == "stream":
            # stream 源：拉全量 + 词表过滤（一次覆盖全部关键词）
            try:
                items = src.fetch_stream(keywords, limit=settings.get("feeds.max_per_feed", 10) or 10)
                logger.log(step="source.stream", run_id=run_id, source=src.name, ok=True, count=len(items))
                raw_items.extend(items)
            except Exception as exc:  # noqa: BLE001 单源失败不中断
                logger.log(step="source.stream", run_id=run_id, source=src.name, ok=False, error=str(exc))
        else:
            for kw in keywords:
                try:
                    items = src.search(kw)
                    logger.log(step="source.search", run_id=run_id, keyword=kw, source=src.name, ok=True, count=len(items))
                    raw_items.extend(items)
                except Exception as exc:  # noqa: BLE001 单源失败不中断
                    logger.log(step="source.search", run_id=run_id, keyword=kw, source=src.name, ok=False, error=str(exc))

    # 去重（按关键词分组，保留首个；keyword 为空的 stream 条目归入独立组，避免被丢弃）
    kept: list[RawItem] = []
    dedup_map: dict[str, str] = {}
    groups: dict[str, list[RawItem]] = {}
    for it in raw_items:
        groups.setdefault(it.keyword or "\u0000common", []).append(it)
    for kw, kw_items in groups.items():
        k, d = dedup(kw_items, title_threshold=settings.get("dedup.title_threshold", 0.85) or 0.85)
        kept.extend(k)
        dedup_map.update(d)
    logger.log(step="dedup", run_id=run_id, raw=len(raw_items), kept=len(kept),
               removed=len(raw_items) - len(kept))

    # 抓正文
    fetched = fetch_many(
        kept,
        timeout=settings.get("fetch.timeout", 10) or 10,
        retries=settings.get("fetch.retries", 2) or 2,
        workers=settings.get("fetch.workers", 4) or 4,
    )
    degraded = sum(1 for _, st in fetched.values() if st == "failed")
    logger.log(step="fetch", run_id=run_id, total=len(kept), degraded=degraded)

    # 审核
    from app.pipeline.audit.ai import AIAuditor
    from app.pipeline.audit.rule import RuleAuditor

    engine = settings.get("ai.engine", "ai")
    ai = AIAuditor(settings, few_shot=settings.get("ai.few_shot", True),
                   timeout=settings.get("ai.request_timeout", 90) or 90)
    rule = RuleAuditor()
    weights = settings.weights()
    th = settings.thresholds()
    counts = {"push": 0, "review": 0, "drop": 0, "failed": 0}

    for it in kept:
        content, fstatus = fetched.get(it.url, ("", "failed"))
        if fstatus == "failed":
            if it.summary:
                content, fstatus = it.summary, "summary_only"
            else:
                fstatus = "failed"
        try:
            if engine == "ai":
                try:
                    res = ai.audit(it, content)
                except Exception as exc:  # noqa: BLE001 AI 失败降级规则版
                    if settings.get("ai.fallback", "rule") == "rule":
                        logger.log(step="audit.fallback", run_id=run_id, title=it.title[:60], error=str(exc))
                        res = rule.audit(it, content)
                        res.auditor = "ai→rule"
                    else:
                        raise
            else:
                res = rule.audit(it, content)
            total, verdict = compute(res.scores, weights, th.get("push_min", 7.0), th.get("review_min", 4.0))
            counts[verdict] += 1
            item = AuditedItem(
                item_id=item_id_of(it.keyword, it.url),
                run_id=run_id, keyword=it.keyword, source=it.source, title=it.title,
                summary=it.summary, content=content, url=it.url, published_at=it.published_at,
                fetched_at=now_iso(), fetch_status=fstatus, dedup_of=dedup_map.get(it.url),
                scores=res.scores, weighted_total=total, verdict=verdict, reason=res.reason,
                auditor=res.auditor, model=res.model,
                prompt_tokens=res.prompt_tokens, completion_tokens=res.completion_tokens,
                audit_ms=res.audit_ms, created_at=now_iso(),
            )
            storage.insert_item(item)
            logger.log(step="audit", run_id=run_id, item_id=item.item_id, verdict=verdict,
                       total=total, title=it.title[:60], auditor=res.auditor)
        except Exception as exc:  # noqa: BLE001
            counts["failed"] += 1
            logger.log(step="audit.error", run_id=run_id, title=it.title[:60], error=str(exc))

    total_ms = round((time.perf_counter() - t0) * 1000)
    # M6 邮件通知：只对重要热点（push 且 novelty/timeliness 达阈值），默认 dry-run
    notify_n = 0
    try:
        from app.notifier import important_hits, send_digest

        hits = important_hits(storage.list_items(verdict="push", limit=200), settings)
        notify_n, _ = send_digest(hits, settings, run_id)
    except Exception as exc:  # noqa: BLE001 通知失败不影响本轮结果
        logger.log(step="notify.error", run_id=run_id, error=str(exc))
    storage.finish_run(run_id, "ok" if counts["failed"] == 0 else "partial",
                       fetched_n=len(kept), push_n=counts["push"], review_n=counts["review"],
                       drop_n=counts["drop"], notify_n=notify_n, error=None)
    logger.log(step="run.summary", run_id=run_id, trigger=trigger, total_ms=total_ms,
               fetched=len(kept), degraded=degraded, **counts)
    return {
        "run_id": run_id, "total_ms": total_ms, "keywords": keywords,
        "raw": len(raw_items), "kept": len(kept), "degraded": degraded, **counts,
    }
