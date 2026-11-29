# -*- coding: utf-8 -*-
"""抓取测试：本地 HTTP 服务提取正文、不可达 URL 抛错。"""
from __future__ import annotations

import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from app.pipeline.fetcher import fetch_one


class _Handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:  # noqa: N802
        body = (
            "<html><head><title>t</title></head><body><article>"
            "这是测试正文内容。AI 热点监控工具抓取验证。具体数字 42。"
            "</article></body></html>"
        ).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args) -> None:  # noqa: N802
        pass


@pytest.fixture()
def local_server():
    server = HTTPServer(("127.0.0.1", 0), _Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_address[1]}/"
    server.shutdown()


def test_fetch_local_html(local_server: str) -> None:
    text = fetch_one(local_server, timeout=5, retries=0)
    assert "测试正文" in text
    assert "42" in text


def test_fetch_unreachable_raises() -> None:
    with pytest.raises(Exception):
        fetch_one("http://127.0.0.1:9/not-there", timeout=2, retries=0)


class _NotFoundHandler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:  # noqa: N802
        body = b"not found"
        self.send_response(404)
        self.send_header("Content-Type", "text/plain")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args) -> None:  # noqa: N802
        pass


@pytest.fixture()
def not_found_server():
    server = HTTPServer(("127.0.0.1", 0), _NotFoundHandler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}/gone"
    server.shutdown()


def test_fetch_dead_link_raises_deadlink(not_found_server: str) -> None:
    from app.pipeline.fetcher import DeadLinkError

    with pytest.raises(DeadLinkError):
        fetch_one(not_found_server, timeout=3, retries=2)
