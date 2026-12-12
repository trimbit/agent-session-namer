"""On-demand local settings for the session-title plugin. Standard library only."""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
import subprocess
import sys
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE if (HERE / "engine.py").is_file() else HERE.parents[1]))
import engine as E

HOST = "antigravity"
if HOST not in E.PLATFORMS:
    HOST = "codex"


def revision():
    return hashlib.sha256(E.SETTINGS.read_bytes() if E.SETTINGS.exists() else b"").hexdigest()


def snapshot():
    c = E.config()
    return dict(
        settings={k: c[k] for k in E.DEFAULT},
        defaults=E.DEFAULT,
        host=HOST,
        revision=revision(),
        scope=E.SCOPED,
    )


class Panel(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False

    def __init__(self):
        super().__init__(("127.0.0.1", 0), Request)
        self.origin = "http://127.0.0.1:" + str(self.server_port)
        self.token = secrets.token_urlsafe(32)
        self.url = self.origin + "/#" + self.token
        self.started = self.last = time.monotonic()
        self.deadline = None
        self.connection_id = 0
        self.lock = threading.Lock()
        self.preview = threading.Lock()
        self.readers = {a: threading.Lock() for a in E.PLATFORMS}
        self.timeout = 0.5

    def listen(self):
        while True:
            self.handle_request()
            now = time.monotonic()
            if (
                now - self.last > 150
                or now - self.started > 3600
                or (self.deadline and now > self.deadline)
            ):
                return


class Request(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def setup(self):
        super().setup()
        self.connection.settimeout(8)

    def send(self, status, obj):
        html = isinstance(obj, bytes)
        data = obj if html else json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header(
            "Content-Type", ("text/html" if html else "application/json") + "; charset=utf-8"
        )
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; img-src data:; frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
        )
        self.end_headers()
        self.wfile.write(data)

    def local(self):
        return self.headers.get("Host") == self.server.origin[7:]

    def do_GET(self):
        if not self.local() or self.path != "/":
            return self.send(404, {})
        self.send(200, (HERE / "panel.html").read_bytes())

    def do_POST(self):
        s = self.server
        if (
            not self.local()
            or self.headers.get("Origin") != s.origin
            or not hmac.compare_digest(self.headers.get("X-ASN", "").encode(), s.token.encode())
            or self.headers.get_content_type() != "application/json"
        ):
            return self.send(403, {"error": "请从插件重新打开设置。"})
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 98304:
                return self.send(413, {"error": "内容过长，请精简后再试。"})
            body = json.loads(self.rfile.read(size))
            s.last = time.monotonic()
            if self.path == "/close":
                s.deadline = s.last + 3
                return self.send(200, {})
            if self.path == "/live":
                with s.lock:
                    s.connection_id += 1
                    number = s.connection_id
                    s.deadline = None
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                try:
                    while number == s.connection_id and not s.deadline:
                        self.wfile.write(b": local\n\n")
                        self.wfile.flush()
                        s.last = time.monotonic()
                        time.sleep(1)
                except OSError:
                    with s.lock:
                        if number == s.connection_id and not s.deadline:
                            s.deadline = time.monotonic() + 2
                return
            if self.path == "/ping":
                return self.send(200, {})
            if self.path == "/load":
                return self.send(200, snapshot())
            if self.path == "/models":
                import models

                app = body.get("app")
                if app not in E.PLATFORMS:
                    return self.send(400, {"error": "请选择客户端。"})
                gate = s.readers[app]
                if not gate.acquire(False):
                    return self.send(429, {"error": "正在读取，请稍候。"})
                try:
                    result = models.catalog(app)
                except Exception:
                    return self.send(
                        422, {"error": "未读到可选模型，请检查该客户端是否已安装并登录，或稍后重试。"}
                    )
                finally:
                    gate.release()
                return self.send(200, result)
            if self.path not in ("/preview", "/save"):
                return self.send(404, {})
            c = body["settings"]
            if set(c) != set(E.DEFAULT):
                raise ValueError("设置项不完整，请重新打开面板")
            E.validate(c)
            if self.path == "/save":
                with s.lock:
                    if body.get("revision") != revision():
                        return self.send(409, {"error": "配置已在另一处更改，请重新载入后再编辑。"})
                    current = E.config()
                    if E.SETTINGS.is_file():
                        old = E.SETTINGS.read_bytes()
                        dest = E.SETTINGS.with_suffix(".previous.json")
                        E.DATA.mkdir(parents=True, exist_ok=True)
                        dest.write_bytes(old)
                    E.save({**current, **c})
                    return self.send(200, snapshot())
            app = body["app"]
            active = E.effective(c, app)
            if active["engine"] == "host":
                return self.send(400, {"error": "请在对应客户端使用 session-title 试写。"})
            if active["engine"] != "local" and not body.get("approved"):
                return self.send(400, {"error": "请确认试写使用的模型服务。"})
            if not s.preview.acquire(False):
                return self.send(429, {"error": "上一条试写还在运行。"})
            try:
                title = E.generate(c, app, body["prompt"][:6000])
                return self.send(200, {"title": title})
            finally:
                s.preview.release()
        except (ValueError, KeyError, TypeError, AttributeError) as ex:
            self.send(400, {"error": str(ex)[:100] if isinstance(ex, ValueError) else "请检查设置项。"})
        except Exception as ex:
            self.send(500, {"error": "操作未完成，请检查模型、接口或本机文件权限。" + type(ex).__name__})


def launch():
    # The child only serves this page. No scheduled job or login entry.
    args = [sys.executable, "-I", str(Path(__file__).resolve()), "--serve"]
    flags = E.FLAGS if os.name == "nt" else 0
    p = subprocess.Popen(
        args,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        cwd=HERE,
        creationflags=flags,
        start_new_session=os.name != "nt",
    )
    url = p.stdout.readline().decode().strip()
    p.stdout.close()
    if not url.startswith("http://127.0.0.1:"):
        raise RuntimeError("无法启动设置页")
    return url


if __name__ == "__main__":
    if "--serve" in sys.argv:
        with Panel() as server:
            print(server.url, flush=True)
            server.listen()
    else:
        url = launch()
        if "--link" in sys.argv or not webbrowser.open(url, new=2):
            print(url)
        else:
            print("设置已在本机浏览器打开。")
