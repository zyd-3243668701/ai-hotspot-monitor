# -*- coding: utf-8 -*-
"""配置加载：TOML + .env。

顺序（越靠后优先级越高）：
1. config/config.toml        —— 非敏感默认值
2. config/.env、演练/.env    —— setdefault 注入环境变量（不覆盖已存在的变量）
3. 进程环境变量              —— 最高优先级

密钥（AI_API_KEY / SMTP_PASSWORD 等）只存在于环境变量 / .env，
本模块负责读取与打码输出，绝不落日志。
"""
from __future__ import annotations

import os
import tomllib
from pathlib import Path
from types import SimpleNamespace

BASE_DIR = Path(__file__).resolve().parent.parent


def mask_secret(value: str) -> str:
    """密钥打码：sk-abc... → sk-***xy。空值返回空串。"""
    if not value:
        return ""
    if len(value) <= 8:
        return "*" * len(value)
    return value[:4] + "***" + value[-2:]


def _load_dotenv(path: Path) -> None:
    if not path.exists():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def load_dotenv() -> None:
    for p in (BASE_DIR / "config" / ".env", BASE_DIR / "演练" / ".env"):
        _load_dotenv(p)


def _to_simple(data: dict) -> SimpleNamespace:
    out: dict = {}
    for key, value in data.items():
        if isinstance(value, dict):
            out[key] = _to_simple(value)
        else:
            out[key] = value
    return SimpleNamespace(**out)


class Settings:
    """配置对象。toml 参数用于测试注入；None 时读 config/config.toml。"""

    def __init__(self, toml: dict | None = None) -> None:
        load_dotenv()
        self._raw = toml if toml is not None else self._read_toml()
        self._ns = _to_simple(self._raw)

    @staticmethod
    def _read_toml() -> dict:
        path = BASE_DIR / "config" / "config.toml"
        with path.open("rb") as fh:
            return tomllib.load(fh)

    # ---- 属性访问 ----
    @property
    def ns(self) -> SimpleNamespace:
        return self._ns

    @property
    def raw(self) -> dict:
        return self._raw

    def get(self, dotted: str, default=None):
        """a.b.c 取值。"""
        node: dict = self._raw
        for part in dotted.split("."):
            if not isinstance(node, dict) or part not in node:
                return default
            node = node[part]
        return node

    # ---- 环境变量 ----
    def env(self, key: str, default: str = "") -> str:
        return os.environ.get(key, default)

    def ai_api_key(self) -> str:
        return self.env("AI_API_KEY")

    def ai_base_url(self) -> str:
        return self.env("AI_BASE_URL") or str(self.get("ai.base_url", "https://api.deepseek.com/v1"))

    def ai_model(self) -> str:
        return self.env("AI_MODEL") or str(self.get("ai.model", "deepseek-chat"))

    def smtp_password(self) -> str:
        return self.env("SMTP_PASSWORD")

    # ---- 便捷默认值（config 缺省段回退到 models 默认，保证部分注入配置也能跑） ----
    def weights(self) -> dict:
        from app.models import WEIGHTS_DEFAULT

        return {**WEIGHTS_DEFAULT, **(self.get("weights", {}) or {})}

    def thresholds(self) -> dict:
        from app.models import THRESHOLDS_DEFAULT

        return {**THRESHOLDS_DEFAULT, **(self.get("thresholds", {}) or {})}


settings = Settings()  # 模块级默认实例
