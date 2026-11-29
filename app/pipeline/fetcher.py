# -*- coding: utf-8 -*-
"""正文抓取：urllib 拉 HTML + trafilatura 提取正文。

规则：超时、重试、单条失败降级（不拖垮整批）；并发抓取。
"""
from __future__ import annotations

import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed

import trafilatura

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (ai-hotspot-monitor)"


class DeadLinkError(Exception):
    """链接已失效（404/410/403），应直接丢弃不审核。"""


def fetch_url_html(url: str, timeout: int = 10) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        if exc.code in (404, 410, 403):
            raise DeadLinkError(f"HTTP {exc.code}") from exc
        raise


def extract_text(html: str) -> str:
    text = trafilatura.extract(html, output_format="txt", include_comments=False, favor_recall=True)
    return (text or "").strip()


def fetch_one(url: str, timeout: int = 10, retries: int = 2) -> str:
    """抓取单页正文。重试 retries 次（退避），全部失败抛最后一个异常。"""
    last: Exception | None = None
    for attempt in range(retries + 1):
        try:
            html = fetch_url_html(url, timeout)
            text = extract_text(html)
            if text:
                return text
            last = ValueError("正文为空")
        except DeadLinkError:
            raise  # 死链不重试
        except Exception as exc:  # noqa: BLE001 网络/解析异常统一重试
            last = exc
        time.sleep(0.5 * (attempt + 1))
    raise last if last is not None else RuntimeError("fetch failed")


def fetch_many(
    items: list,
    timeout: int = 10,
    retries: int = 2,
    workers: int = 4,
) -> dict[str, tuple[str, str]]:
    """并发抓取。返回 {url: (content, status)}，status ∈ ok | failed。单条失败不中断。"""
    results: dict[str, tuple[str, str]] = {}

    def work(item) -> tuple[str, tuple[str, str]]:
        try:
            text = fetch_one(item.url, timeout, retries)
            return item.url, (text, "ok")
        except DeadLinkError:
            return item.url, ("", "dead")
        except Exception:  # noqa: BLE001
            return item.url, ("", "failed")

    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(work, it) for it in items]
        for fut in as_completed(futures):
            url, res = fut.result()
            results[url] = res
    return results
