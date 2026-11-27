# -*- coding: utf-8 -*-
"""审核协议：输入 RawItem + 正文，输出 AuditResult（规则版与 AI 版同构）。"""
from __future__ import annotations

from abc import ABC, abstractmethod

from app.models import AuditResult, RawItem


class Auditor(ABC):
    name: str = "base"

    @abstractmethod
    def audit(self, item: RawItem, content: str) -> AuditResult:
        """对一条内容做五维打分。失败抛异常（由调用方重试/降级）。"""
        raise NotImplementedError
