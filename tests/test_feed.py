# -*- coding: utf-8 -*-
"""RSS 流式源本地解析与过滤测试（本地 HTTP 服务提供 feed）。"""
from __future__ import annotations

import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from app.sources.feed import FeedSource

FEED_XML = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel>
  <title>test</title>
  <item>
    <title>DeepSeek 开源发布 V4 模型，推理速度提升 40%</title>
    <link>https://example.com/v4</link>
    <description>权重、文档与基准测试同步放出</description>
    <pubDate>Thu, 26 Nov 2026 10:00:00 GMT</pubDate>
  </item>
  <item>
    <title>今日天气预报</title>
    <link>https://example.com/weather</link>
    <description>晴转多云</description>
    <pubDate>Thu, 26 Nov 2026 09:00:00 GMT</pubDate>
  </item>
</channel></rss>
"""


class _Handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:  # noqa: N802
        body = FEED_XML.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/rss+xml; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args) -> None:  # noqa: N802
        pass


@pytest.fixture()
def local_feed():
    server = HTTPServer(("127.0.0.1", 0), _Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}/feed.xml"
    server.shutdown()


def test_feed_stream_filters_by_keywords(local_feed: str) -> None:
    src = FeedSource(name="t", display_name="T", url=local_feed, max_items=10)
    items = src.fetch_stream(["大模型"], limit=5)
    assert len(items) == 1
    assert items[0].title.startswith("DeepSeek")
    assert items[0].published_at  # 真实发布时间


def test_feed_stream_whitelist_not_keyword(local_feed: str) -> None:
    # 关键词无关时：命中词表（DeepSeek/模型）的条目仍进入，keyword 为空；无关条目被过滤
    src = FeedSource(name="t", display_name="T", url=local_feed, max_items=10)
    items = src.fetch_stream(["无关词"], limit=5)
    assert len(items) == 1
    assert items[0].keyword == ""
    assert "天气预报" not in items[0].title
