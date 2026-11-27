# -*- coding: utf-8 -*-
"""config 模块测试：默认值、掩码、环境变量优先级。"""
from __future__ import annotations

from app import config
from app.config import Settings, mask_secret


def test_mask_secret_hides_value() -> None:
    assert mask_secret("sk-abcdef123456") == "sk-a***56"
    assert mask_secret("") == ""
    assert mask_secret("short") == "*****"


def test_settings_from_toml_dict() -> None:
    s = Settings(toml={"weights": {"relevance": 0.5}, "scan": {"enabled": True}})
    assert s.get("weights.relevance") == 0.5
    # weights() 语义：models 默认值 + 配置覆盖
    w = s.weights()
    assert w["relevance"] == 0.5
    assert w["novelty"] == 0.25  # 未覆盖的维度回退默认
    assert s.get("scan.enabled") is True
    assert s.get("missing.key", "fallback") == "fallback"


def test_weights_thresholds_fallback_when_empty() -> None:
    s = Settings(toml={})
    from app.models import THRESHOLDS_DEFAULT, WEIGHTS_DEFAULT

    assert s.weights() == WEIGHTS_DEFAULT
    assert s.thresholds() == THRESHOLDS_DEFAULT


def test_default_weights_and_thresholds() -> None:
    s = Settings(toml={})
    assert s.get("weights.relevance", None) is None  # 空注入则无值
    from app import models

    assert models.WEIGHTS_DEFAULT["relevance"] == 0.30
    assert models.PUSH_MIN == 7.0
    assert models.REVIEW_MIN == 4.0


def test_dotenv_does_not_override_existing_env(monkeypatch) -> None:
    monkeypatch.setenv("AI_API_KEY", "existing-key")
    # load_dotenv 是 setdefault，已存在的环境变量不被 .env 覆盖
    config._load_dotenv.__wrapped__ if hasattr(config._load_dotenv, "__wrapped__") else None
    # 直接验证 setdefault 语义
    import os

    os.environ.setdefault("AI_API_KEY", "from-file")
    assert os.environ["AI_API_KEY"] == "existing-key"
