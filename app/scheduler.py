# -*- coding: utf-8 -*-
"""定时扫描：APScheduler 3.x BackgroundScheduler。

- 周期默认 48 小时（config scan.interval_hours）
- scan.enabled=false 时不排程
- run_on_startup=true 时启动即跑一轮
- max_instances=1：上一轮未结束则跳过本轮
"""
from __future__ import annotations

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.interval import IntervalTrigger

from app.config import Settings
from app.logger import logger
from app.pipeline.runner import run_pipeline


class ScanScheduler:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._sched: BackgroundScheduler | None = None

    def start(self) -> None:
        if not self.settings.get("scan.enabled", True):
            logger.log(step="schedule", action="disabled", reason="scan.enabled=false")
            return
        interval = self.settings.get("scan.interval_hours", 48) or 48
        self._sched = BackgroundScheduler(timezone="Asia/Shanghai")
        self._sched.add_job(
            self._job,
            IntervalTrigger(hours=interval),
            id="scan",
            max_instances=1,
            coalesce=True,
            misfire_grace_time=3600,
        )
        self._sched.start()
        if self.settings.get("scan.run_on_startup", False):
            logger.log(step="schedule", action="run_on_startup")
            self._job()
        logger.log(step="schedule", action="started", interval_hours=interval)

    def _job(self) -> None:
        try:
            run_pipeline(trigger="schedule", settings=self.settings)
        except Exception as exc:  # noqa: BLE001
            logger.log(step="schedule.job.error", error=str(exc))

    def stop(self) -> None:
        if self._sched is not None:
            self._sched.shutdown(wait=False)
            self._sched = None
            logger.log(step="schedule", action="stopped")
