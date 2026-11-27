# -*- coding: utf-8 -*-
"""信息源协议：每个源必须把结果归一化为 RawItem。"""
from __future__ import annotations

from abc import ABC, abstractmethod

from app.models import RawItem


class Source(ABC):
    """信息源抽象。子类实现 search()；异常向上抛，由调用方记录日志并跳过该源。"""

    name: str = "base"
    display_name: str = "Base"

    @abstractmethod
    def search(self, keyword: str, limit: int = 20) -> list[RawItem]:
        """按关键词搜索，返回统一字段条目。失败抛异常。"""
        raise NotImplementedError
