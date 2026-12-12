import contextlib
import json
import os
import sys
import tempfile
import threading
import unittest
import uuid
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import engine as E
import handler as H


class Test(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        p = patch.multiple(
            E, DATA=self.root, SETTINGS=self.root / "settings.json", CODEX=self.root / "codex"
        )
        p.start()
        self.addCleanup(p.stop)
        self.c = dict(E.config(), engine="local")
        self.c.update(aliases={"tour": "旅行手记"}, limit=12)
        E.save(self.c)

    def test_local(self):
        self.assertEqual(E.generate(self.c, "codex", "请给《旅行手记》优化地图"), "旅行手记-优化地图")
        self.assertEqual(E.generate(self.c, "codex", "启动预览", "tour"), "旅行手记-启动预览")
        self.assertEqual(E.generate(self.c, "codex", "你好"), "")
        self.assertEqual(E.generate(self.c, "codex", "调试 token=example"), "")
        self.assertEqual(E.generate(self.c, "codex", "启动预览", "test-3-0-my-name"), "通用-启动预览")

    def test_guard(self):
        for k, v in [
            ("endpoint", "http://example.com"),
            ("template", "{task.__class__}"),
            ("model", "--help"),
            ("limit", -4),
        ]:
            with self.assertRaises(ValueError):
                E.validate(dict(self.c, **{k: v}))

    def test_cli_provider(self):
        E.CODEX.mkdir()
        (E.CODEX / "config.toml").write_text(
            'model_provider="example"\n[model_providers.example]\nname="Sample"\nbase_url="http://localhost"'
        )
        with (
            patch.object(E, "codex_exe", return_value="codex"),
            patch.object(E.subprocess, "run") as run,
        ):
            run.return_value.returncode = 0
            run.return_value.stdout = "旅行手记-启动预览".encode()
            self.assertEqual(
                E.generate(dict(self.c, engine="codex"), "codex", "启动预览"), "旅行手记-启动预览"
            )
            args = run.call_args.args[0]
            for s in ["--ephemeral", "read-only", "hooks", "gpt-6.2-sol"]:
                self.assertIn(s, args)
            self.assertNotIn("启动预览", str(args))

    def test_api(self):
        class Server(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                self.server.body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                self.send_response(200)
                self.end_headers()
                self.wfile.write(
                    json.dumps({"choices": [{"message": {"content": "旅行手记-界面优化"}}]}).encode()
                )

        with HTTPServer(("127.0.0.1", 0), Server) as http:
            t = threading.Thread(target=http.handle_request, daemon=True)
            t.start()
            cfg = dict(
                self.c,
                engine="api",
                template="{app} / {task}",
                endpoint=f"http://127.0.0.1:{http.server_port}/v1",
                key_env="MOCK_ASN_KEY",
            )
            self.assertEqual(E.generate(cfg, "zcode", "优化界面"), "zcode / 界面优化")
            t.join(2)
            self.assertEqual(http.body["model"], cfg["model"])

    def test_host_events(self):
        for app in ("workbuddy", "minimax", "zcode"):
            with self.subTest(app=app):
                e = {"session_id": "demo", "prompt": "《旅行手记》调整地图缩放"}
                self.assertEqual(H.hook(app, dict(e, prompt="你好")), {})
                response = H.hook(app, e)
                self.assertIn("hookSpecificOutput" if app == "zcode" else "systemMessage", response)
                self.assertEqual(H.hook(app, e), {})
                saved = json.loads(H.path_for(app, "demo").read_text("utf8"))
                self.assertEqual(saved, {"status": "suggested", "title": "旅行手记-调整地图缩放"})
                self.assertEqual(
                    json.loads((H.path_for(app, "demo").parent / "latest.json").read_text("utf8")), saved
                )

    def test_inert(self):
        with patch.dict(os.environ, {"ASN_GENERATING": "1"}):
            self.assertEqual(H.hook("codex", dict(session_id="demo", prompt="test")), {})
        self.assertEqual(H.hook("workbuddy", dict(session_id="123", prompt="/session-title")), {})
        E.save(dict(self.c, disabled=["zcode"]))
        self.assertEqual(H.hook("zcode", dict(session_id="123", prompt="hello world")), {})
        self.assertFalse((self.root / "sessions").exists())

    def test_codex(self):
        import codex_rpc

        t = {"createdAt": 9999999999, "name": "initial"}
        renamed = []

        @contextlib.contextmanager
        def server():
            def rpc(method, **kw):
                if method == "thread/read":
                    return {"thread": t.copy()}
                self.assertEqual(method, "thread/name/set")
                t["name"] = kw["name"]
                renamed.append(t["name"])

            yield rpc

        ev = dict(session_id=str(uuid.uuid4()), prompt="《旅行手记》优化地图")
        with patch.object(codex_rpc, "server", server):
            H.hook("codex", dict(ev, agent_id="worker"), 0)
            H.hook("codex", ev, 0)
            t["name"] = "manual"
            H.hook("codex", ev, 0)
            self.assertEqual(renamed, ["旅行手记-优化地图"])
            self.assertEqual(t["name"], "manual")

            def changed(*args):
                t["name"] = "edited"
                return "其他-示例"

            with patch.object(E, "generate", changed):
                H.hook("codex", dict(ev, session_id=str(uuid.uuid4())), 0)
            self.assertEqual(t["name"], "edited")
            self.assertEqual(len(renamed), 1)

    def test_plugin_entry(self):
        import subprocess

        root = Path(__file__).resolve().parents[1]
        for host in ["workbuddy", "zcode", "minimax"]:
            folder = root / "plugins" / ("minimax-cli" if host == "minimax" else host)
            data = json.dumps({"session_id": "fresh", "prompt": "《旅行手记》测试插件"}).encode()
            result = subprocess.run(
                [sys.executable, "-I", str(folder / "handler.py"), host],
                input=data,
                env={**os.environ, "ASN_HOME": str(self.root)},
                capture_output=True,
                check=True,
                timeout=10,
            )
            self.assertTrue(json.loads(result.stdout))
            self.assertTrue(H.path_for(host, "fresh").is_file())
