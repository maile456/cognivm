"""Loopback-only, single-owner HTTP adapter for the memory desk."""

import json
import secrets
import sqlite3
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from importlib.resources import files

from .desk import DeskInputError, StaleMemory


def make_server(desk, port=8766, *, html=None):
    """Serve a fixed local page. Only the embedding application chooses it."""
    if html is None:
        html = files("cognivm").joinpath("desk.html").read_text(encoding="utf8")
    token = secrets.token_urlsafe(32)

    class Handler(BaseHTTPRequestHandler):
        timeout = 5

        def log_message(self, *args):
            pass

        def send(self, data, kind="application/json; charset=utf-8", status=200):
            if not isinstance(data, bytes):
                data = json.dumps(data, ensure_ascii=False).encode()
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Cache-Control", "no-store")
            self.send_header(
                "Content-Security-Policy",
                "default-src 'none'; connect-src 'self'; style-src 'unsafe-inline'; script-src 'nonce-"
                + token
                + "'; frame-ancestors 'none'; base-uri 'none'",
            )
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def allowed(self):
            return self.headers.get("Host") == f"127.0.0.1:{self.server.server_port}"

        def do_GET(self):
            if not self.allowed() or self.path != "/":
                return self.send({}, status=404)
            self.send(
                html.replace("__NONCE__", token)
                .replace("__INITIAL_CONTEXT__", desk.context)
                .encode(),
                "text/html; charset=utf-8",
            )

        def do_POST(self):
            if (
                not self.allowed()
                or self.path != "/api"
                or self.headers.get("X-Desk") != token
                or self.headers.get("Origin") != "http://" + self.headers["Host"]
            ):
                # On Windows, closing with a pending POST body can reset the TCP
                # connection before the browser sees 403. Never parse this data.
                try:
                    remaining = int(self.headers.get("Content-Length", "0"))
                    deadline = time.monotonic() + 0.5
                    while 0 < remaining <= 32768:
                        wait = deadline - time.monotonic()
                        if wait <= 0:
                            break
                        self.connection.settimeout(wait)
                        chunk = self.rfile.read1(remaining)
                        if not chunk:
                            break
                        remaining -= len(chunk)
                except (OSError, ValueError):
                    pass
                finally:
                    self.connection.settimeout(self.timeout)
                return self.send({}, status=403)
            try:
                n = int(self.headers["Content-Length"])
                if not 0 < n <= 32768:
                    raise ValueError("请求过长")
                body = json.loads(self.rfile.read(n))
                if not isinstance(body, dict):
                    raise TypeError("请求格式错误")
                op = body.get("op", "state")
                # HTTPServer processes one request at a time. A tab may explicitly
                # switch, but a stale tab must never read a more permissive view.
                if op == "state" and "expected_context" not in body:
                    # Retain the original connectivity probe without returning private cards.
                    return self.send(
                        {
                            "context": desk.context,
                            "model": bool(desk.model),
                            "cards": [],
                        }
                    )
                if op == "switch" and "context" not in body:
                    raise ValueError("请选择展示场景")
                if op != "switch" and body.get("expected_context") != desk.context:
                    return self.send(
                        {"error": "其他页面已切换场景。请重新选择当前展示场景。"},
                        status=409,
                    )
                if (
                    op == "consent"
                    and not {"draft", "draft_domain", "id"} <= body.keys()
                ):
                    raise ValueError("缺少待保存内容")
                result = desk.dispatch(body)
            except StaleMemory as exc:
                return self.send({"error": str(exc), "stale_card": True}, status=400)
            except DeskInputError as exc:
                return self.send({"error": str(exc)}, status=400)
            except (ValueError, KeyError, TypeError, AttributeError):
                return self.send({"error": "请检查输入或重新确认操作。"}, status=400)
            except sqlite3.Error:
                return self.send(
                    {"error": "本地数据库暂不可用，请稍后重新查询。"}, status=503
                )
            self.send(result)

    return HTTPServer(("127.0.0.1", port), Handler)
