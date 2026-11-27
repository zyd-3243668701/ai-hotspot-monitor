# -*- coding: utf-8 -*-
"""邮件通知：只对「重要热点」发——verdict=push 且 novelty≥N 且 timeliness≥T。

- dry_run=True（默认）：打印邮件全文，不连接 SMTP
- notify.enabled=False：即使配了 SMTP 也不真发
- SMTP 参数与阈值全部在 config/config.toml；密码走环境变量 SMTP_PASSWORD
"""
from __future__ import annotations

import smtplib
from email.header import Header
from email.mime.text import MIMEText

from app.config import Settings
from app.logger import logger


def important_hits(items: list[dict], settings: Settings) -> list[dict]:
    """从审核记录里筛出需要通知的重要热点。"""
    th = settings.thresholds()
    n_min = th.get("notify_novelty_min", 7)
    t_min = th.get("notify_timeliness_min", 6)
    hits = []
    for it in items:
        if it.get("verdict") != "push":
            continue
        scores = it.get("scores") or {}
        if scores.get("novelty", 0) >= n_min and scores.get("timeliness", 0) >= t_min:
            hits.append(it)
    return hits


def build_digest(hits: list[dict], run_id: str) -> str:
    lines = [f"AI 热点监控 · 重要热点（{len(hits)} 条）", f"轮次: {run_id}", ""]
    for it in hits:
        scores = it.get("scores") or {}
        lines.append(f"■ {it['title']}")
        lines.append(f"  来源: {it['source']} | 总分: {it.get('weighted_total')} | "
                     f"novelty {scores.get('novelty')}/10 | timeliness {scores.get('timeliness')}/10")
        lines.append(f"  理由: {it.get('reason')}")
        lines.append(f"  URL: {it.get('url')}")
        lines.append("")
    return "\n".join(lines)


def send_digest(hits: list[dict], settings: Settings, run_id: str,
                subject: str | None = None) -> tuple[int, bool]:
    """返回 (命中条数, 是否真实发送成功)。"""
    if not hits:
        logger.log(step="notify", action="skip", reason="no_important_hits", run_id=run_id)
        return 0, False
    body = build_digest(hits, run_id)

    if settings.get("notify.dry_run", True):
        print("\n" + "=" * 70)
        print("[DRY-RUN] 将发送邮件摘要如下（未真正发送）")
        print("-" * 70)
        print(body)
        print("=" * 70)
        logger.log(step="notify", action="dry_run", run_id=run_id, hits=len(hits))
        return len(hits), False

    if not settings.get("notify.enabled", False):
        logger.log(step="notify", action="disabled", run_id=run_id, hits=len(hits))
        return len(hits), False

    host = str(settings.get("notify.smtp_host", "") or "")
    port = int(settings.get("notify.smtp_port", 465) or 465)
    mail_from = str(settings.get("notify.smtp_from", "") or "")
    mail_to = list(settings.get("notify.mail_to") or [])
    password = settings.smtp_password()
    if not (host and mail_from and mail_to and password):
        logger.log(step="notify", action="error", reason="smtp_not_configured", run_id=run_id)
        return len(hits), False

    msg = MIMEText(body, "plain", "utf-8")
    msg["Subject"] = Header(subject or f"AI 热点：{len(hits)} 条重要热点", "utf-8")
    msg["From"] = mail_from
    msg["To"] = ", ".join(mail_to)
    try:
        if port == 465:
            server = smtplib.SMTP_SSL(host, port, timeout=20)
        else:
            server = smtplib.SMTP(host, port, timeout=20)
            server.starttls()
        server.login(mail_from, password)
        server.sendmail(mail_from, mail_to, msg.as_string())
        server.quit()
        logger.log(step="notify", action="sent", run_id=run_id, hits=len(hits), to=len(mail_to))
        return len(hits), True
    except Exception as exc:  # noqa: BLE001 SMTP 失败只记日志不阻塞
        logger.log(step="notify", action="error", run_id=run_id, error=str(exc))
        return len(hits), False
