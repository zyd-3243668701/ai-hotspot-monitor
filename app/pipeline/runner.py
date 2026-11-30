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

    # 增量复用预判（在抓取与审核之前，省网络与 token；坑1/2/3 在审核段处理）
    from datetime import datetime as _dt, timezone as _tz

    reuse_hits: dict[tuple[str, str], dict] = {}
    reuse_max_age = int(settings.get("reuse.max_age_days", 7) or 7)
    if settings.get("reuse.enabled", True):
        def _reuse_ok(row: dict) -> bool:
            auditor = row.get("auditor") or ""
            if "→rule" in auditor or "->rule" in auditor:
                return False  # 降级审核过的条目给 AI 重审机会
            try:
                created = _dt.fromisoformat(row.get("created_at") or "")
                if created.tzinfo is None:
                    created = created.replace(tzinfo=_tz.utc)
            except ValueError:
                return False
            return (_dt.now(_tz.utc) - created).days <= reuse_max_age

        index = storage.get_reuse_index()
        for it in kept:
            row = index.get((it.url, it.keyword))
            if row and _reuse_ok(row):
                reuse_hits[(it.url, it.keyword)] = row
    to_fetch = [it for it in kept if (it.url, it.keyword) not in reuse_hits]
    logger.log(step="reuse.precheck", run_id=run_id, total=len(kept),
               reuse=len(reuse_hits), fetch=len(to_fetch))

    # 抓正文（只抓需要新审核的条目）
    fetched = fetch_many(
        to_fetch,
        timeout=settings.get("fetch.timeout", 10) or 10,
        retries=settings.get("fetch.retries", 2) or 2,
        workers=settings.get("fetch.workers", 4) or 4,
    )
    degraded = sum(1 for _, st in fetched.values() if st == "failed")
    logger.log(step="fetch", run_id=run_id, total=len(to_fetch), degraded=degraded)

    # 关键词专属审核层（AI 生成，懒加载并缓存到 keywords 表）
    engine = settings.get("ai.engine", "ai")
    layers: dict[str, dict] = {}
    if settings.get("audit_layer.enabled", True) and engine == "ai":
        from app.audit_layer import generate_layer

        for kw in keywords:
            try:
                layer = storage.get_keyword_layer(kw)
                if not layer:
                    layer = generate_layer(kw, base_url=settings.ai_base_url(),
                                           api_key=settings.ai_api_key(),
                                           model=settings.ai_model(),
                                           timeout=int(settings.get("ai.request_timeout", 90) or 90))
                    storage.set_keyword_layer(kw, layer)
                    logger.log(step="audit_layer.generated", run_id=run_id, keyword=kw)
                layers[kw] = layer
            except Exception as exc:  # noqa: BLE001 生成失败用默认审核层
                logger.log(step="audit_layer.error", run_id=run_id, keyword=kw, error=str(exc))

    # F 英文翻译（审核前，失败回退原文）
    translations: dict[str, dict] = {}
    if settings.get("translate.enabled", True):
        en_items = [it for it in kept
                    if (it.source_meta or {}).get("lang") == "en"
                    and it.source not in ("hf-mirror", "openrouter")]
        if en_items:
            try:
                from app.translate import translate_batch

                entries = [{"url": it.url, "title": it.title, "summary": it.summary} for it in en_items]
                batch_size = int(settings.get("translate.batch_size", 10) or 10)
                for i in range(0, len(entries), batch_size):
                    res = translate_batch(entries[i : i + batch_size],
                                          base_url=settings.ai_base_url(),
                                          api_key=settings.ai_api_key(),
                                          model=settings.ai_model(),
                                          timeout=int(settings.get("ai.request_timeout", 90) or 90))
                    translations.update(res)
                logger.log(step="translate", run_id=run_id, total=len(en_items), ok=len(translations))
            except Exception as exc:  # noqa: BLE001 翻译失败不影响管道
                logger.log(step="translate.error", run_id=run_id, error=str(exc))

    # 审核
    from app.pipeline.audit.ai import AIAuditor
    from app.pipeline.audit.rule import RuleAuditor

    ai = AIAuditor(settings, few_shot=settings.get("ai.few_shot", True),
                   timeout=settings.get("ai.request_timeout", 90) or 90)
    rule = RuleAuditor()
    weights = settings.weights()
    th = settings.thresholds()
    counts = {"push": 0, "review": 0, "drop": 0, "failed": 0, "dead": 0, "reuse": 0}
    import threading
    from concurrent.futures import ThreadPoolExecutor

    counts_lock = threading.Lock()
    new_push: list[dict] = []

    # 增量复用处理（坑1：只重算 timeliness；坑2：不进待通知集合；坑3：UPDATE 既有行）
    from app.pipeline.audit.rule import TZ as RULE_TZ, score_timeliness

    for it in kept:
        row = reuse_hits.get((it.url, it.keyword))
        if not row:
            continue
        scores = dict(row.get("scores") or {})
        t_score, _detail = score_timeliness({"published": it.published_at}, _dt.now(RULE_TZ))
        scores["timeliness"] = t_score
        total, verdict = compute(scores, weights, th.get("push_min", 7.0), th.get("review_min", 4.0))
        storage.update_reused_item(row["item_id"], run_id, now_iso(), scores, total, verdict)
        with counts_lock:
            counts["reuse"] += 1
        logger.log(step="audit.reuse", run_id=run_id, item_id=row["item_id"],
                   title=it.title[:60], scores=scores, total=total, verdict=verdict)

    audit_workers = int(settings.get("ai.audit_workers", 2) or 2)

    def audit_one(it) -> None:
        content, fstatus = fetched.get(it.url, ("", "failed"))
        if fstatus == "dead":
            # 死链：直接丢弃，不审核不入库（省 token）
            with counts_lock:
                counts["dead"] += 1
            logger.log(step="audit.skipped", run_id=run_id, title=it.title[:60], reason="dead_link")
            return
        if fstatus == "failed":
            if it.summary:
                content, fstatus = it.summary, "summary_only"
            else:
                fstatus = "failed"
        try:
            # 翻译版标题/摘要（回退原文）
            zh = translations.get(it.url)
            if zh:
                t_title = zh.get("title_zh") or it.title
                t_summary = zh.get("summary_zh") or it.summary
                meta = {**it.source_meta, "original_title": it.title,
                        "original_summary": it.summary, "translated": True}
                audit_item = RawItem(keyword=it.keyword, source=it.source, title=t_title,
                                     summary=t_summary, url=it.url, published_at=it.published_at,
                                     source_meta=meta)
            else:
                t_title, t_summary = it.title, it.summary
                meta = dict(it.source_meta)
                audit_item = it
            if engine == "ai":
                res = None
                for attempt in range(3):
                    try:
                        res = ai.audit(audit_item, content, layer=layers.get(audit_item.keyword))
                        break
                    except Exception as exc:  # noqa: BLE001 AI 失败：退避重试，最终降级规则版
                        if settings.get("ai.fallback", "rule") != "rule":
                            raise
                        if attempt == 2:
                            logger.log(step="audit.fallback", run_id=run_id, title=it.title[:60], error=str(exc))
                            res = rule.audit(audit_item, content)
                            res.auditor = "ai→rule"
                        else:
                            time.sleep(1.0 * (attempt + 1))
            else:
                res = rule.audit(audit_item, content)
            total, verdict = compute(res.scores, weights, th.get("push_min", 7.0), th.get("review_min", 4.0))
            item = AuditedItem(
                item_id=item_id_of(it.keyword, it.url),
                run_id=run_id, keyword=it.keyword, source=it.source, title=t_title,
                summary=t_summary, content=content, url=it.url, published_at=it.published_at,
                fetched_at=now_iso(), fetch_status=fstatus, dedup_of=dedup_map.get(it.url),
                scores=res.scores, weighted_total=total, verdict=verdict, reason=res.reason,
                auditor=res.auditor, model=res.model,
                prompt_tokens=res.prompt_tokens, completion_tokens=res.completion_tokens,
                audit_ms=res.audit_ms, created_at=now_iso(), source_meta=meta,
            )
            storage.insert_item(item)
            with counts_lock:
                counts[verdict] += 1
                if verdict == "push":
                    new_push.append(item.to_dict())
            logger.log(step="audit", run_id=run_id, item_id=item.item_id, verdict=verdict,
                       total=total, title=it.title[:60], auditor=res.auditor,
                       entry_reason=meta.get("entry_reason", ""))
        except Exception as exc:  # noqa: BLE001
            with counts_lock:
                counts["failed"] += 1
            logger.log(step="audit.error", run_id=run_id, title=it.title[:60], error=str(exc))

    with ThreadPoolExecutor(max_workers=audit_workers) as pool:
        list(pool.map(audit_one, to_fetch))
    logger.log(step="audit.concurrent", run_id=run_id, workers=audit_workers, total=len(to_fetch))

    total_ms = round((time.perf_counter() - t0) * 1000)
    # M6 邮件通知：只对重要热点（push 且 novelty/timeliness 达阈值），默认 dry-run
    notify_n = 0
    try:
        from app.notifier import important_hits, send_digest

        # 坑2：通知只针对本轮「新审核」的 push，复用条目不进入待通知集合
        hits = important_hits(new_push, settings)
        notify_n, _ = send_digest(hits, settings, run_id)
    except Exception as exc:  # noqa: BLE001 通知失败不影响本轮结果
        logger.log(step="notify.error", run_id=run_id, error=str(exc))
    storage.finish_run(run_id, "ok" if counts["failed"] == 0 else "partial",
                       fetched_n=len(kept), push_n=counts["push"], review_n=counts["review"],
                       drop_n=counts["drop"], notify_n=notify_n,
                       reuse_n=counts["reuse"], error=None)
    # 轮次保留策略：只保留最近 N 轮
    try:
        keep_runs = int(settings.get("retention.keep_runs", 3) or 3)
        pruned = storage.prune_runs(keep_runs)
        if pruned:
            logger.log(step="prune", run_id=run_id, removed_runs=pruned)
    except Exception as exc:  # noqa: BLE001
        logger.log(step="prune.error", run_id=run_id, error=str(exc))
    logger.log(step="run.summary", run_id=run_id, trigger=trigger, total_ms=total_ms,
               fetched=len(kept), degraded=degraded, **counts)
    return {
        "run_id": run_id, "total_ms": total_ms, "keywords": keywords,
        "raw": len(raw_items), "kept": len(kept), "degraded": degraded,
        "dead": counts.get("dead", 0), **counts,
    }
