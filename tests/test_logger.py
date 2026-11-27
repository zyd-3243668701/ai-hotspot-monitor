# -*- coding: utf-8 -*-
"""logger 模块测试：JSON 行、ts 字段、按天文件、缺 step 报错。"""
from __future__ import annotations

import json

from app.logger import JsonlLogger


def test_log_writes_one_json_line(tmp_path) -> None:
    lg = JsonlLogger(log_dir=tmp_path)
    event = lg.log(step="test", ok=True, value=42)
    lg.close()
    files = list(tmp_path.glob("events-*.jsonl"))
    assert len(files) == 1
    lines = files[0].read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 1
    parsed = json.loads(lines[0])
    assert parsed["step"] == "test"
    assert parsed["ok"] is True
    assert parsed["value"] == 42
    assert "ts" in parsed
    assert event["ts"] == parsed["ts"]


def test_log_requires_step(tmp_path) -> None:
    lg = JsonlLogger(log_dir=tmp_path)
    try:
        lg.log(ok=True)  # type: ignore[call-arg]
        raised = False
    except ValueError:
        raised = True
    finally:
        lg.close()
    assert raised


def test_multiple_events_append(tmp_path) -> None:
    lg = JsonlLogger(log_dir=tmp_path)
    for i in range(3):
        lg.log(step="s", i=i)
    lg.close()
    files = list(tmp_path.glob("events-*.jsonl"))
    assert len(files[0].read_text(encoding="utf-8").strip().splitlines()) == 3
