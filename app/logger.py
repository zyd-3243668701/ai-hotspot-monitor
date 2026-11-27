# -*- coding: utf-8 -*-
"""JSONL 结构化事件日志（按天滚动到 data/events-YYYYMMDD.jsonl）。

每行一条事件：{"ts": "...", "step": "...", ...自定义字段}
与演练/trace.jsonl 同构，可逐行还原每步做了什么、成功还是失败。
"""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_LOG_DIR = BASE_DIR / "data"


class JsonlLogger:
    def __init__(self, log_dir: Path | str | None = None) -> None:
        self.log_dir = Path(log_dir) if log_dir is not None else DEFAULT_LOG_DIR
        self.log_dir.mkdir(parents=True, exist_ok=True)
        self._today: str | None = None
        self._fh: object | None = None

    # -- 内部 --
    def _file_for(self, day: str) -> Path:
        return self.log_dir / f"events-{day}.jsonl"

    def _open_today(self) -> None:
        day = datetime.now().strftime("%Y%m%d")
        if self._today != day:
            self._close()
            self._today = day
            self._fh = self._file_for(day).open("a", encoding="utf-8")

    def _close(self) -> None:
        if self._fh is not None:
            try:
                self._fh.close()
            finally:
                self._fh = None

    # -- 公共 --
    def log(self, **fields) -> dict:
        """记一条事件。step 必填（由调用方传入）。"""
        if "step" not in fields:
            raise ValueError("log() requires step=...")
        event = {"ts": datetime.now().astimezone().isoformat(timespec="milliseconds"), **fields}
        self._open_today()
        assert self._fh is not None
        self._fh.write(json.dumps(event, ensure_ascii=False) + "\n")
        self._fh.flush()
        return event

    def close(self) -> None:
        self._close()


logger = JsonlLogger()  # 模块级默认实例
