import contextlib
import json
import sqlite3
import sys
import tempfile
import threading
import unittest
import uuid
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import app
import engine as E
import service as S
import stores


class Test(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.enterContext(patch.object(stores, "HOME", self.root))
        connect = sqlite3.connect

        def guard(path, *args, **kwargs):
            if not (
                str(path).startswith(self.root.as_uri() + "/")
                or Path(path).resolve().is_relative_to(self.root)
            ):
                raise AssertionError("Non-test database blocked")
            return connect(path, *args, **kwargs)

        self.enterContext(patch.object(sqlite3, "connect", guard))
        p = patch.multiple(
            E, DATA=self.root, SETTINGS=self.root / "settings.json", CODEX=self.root / "codex"
        )
        p.start()
        self.addCleanup(p.stop)
        self.c = E.config()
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

    def test_hook_merge_and_restore(self):
        E.CODEX.mkdir()
        f = E.CODEX / "hooks.json"
        initial = {
            "hooks": {
                "UserPromptSubmit": [{"hooks": [{"command": "python /luna-title/namer.py"}]}],
                "Stop": [{"other": 1}],
            }
        }
        f.write_text(json.dumps(initial))
        app.codex_hooks(True)
        app.codex_hooks(True)
        self.assertEqual(len(json.loads(f.read_text())["hooks"]["UserPromptSubmit"]), 1)
        app.codex_hooks(False)
        self.assertEqual(json.loads(f.read_text("utf8")), initial)

    def test_codex(self):
        @contextlib.contextmanager
        def server():
            def rpc(method, **kw):
                if method == "thread/read":
                    return {"thread": thread}
                thread["name"] = kw["name"]

            yield rpc

        thread = {"name": "initial", "createdAt": 9999999999}
        d = dict(session_id=str(uuid.uuid4()), prompt="《旅行手记》优化界面")
        with patch.object(S, "server", server):
            S.hook(dict(d, prompt="你好"), 0)
            self.assertEqual(thread["name"], "initial")
            S.hook(d, 0)
            self.assertEqual(thread["name"], "旅行手记-优化界面")
            thread["name"] = "manual"
            S.hook(d, 0)
            self.assertEqual(thread["name"], "manual")
            S.hook(dict(d, session_id=str(uuid.uuid4()), agent_id="child"), 0)
            self.assertEqual(thread["name"], "manual")

    def store(self, name):
        s = stores.Store(name, self.root)
        s.path.parent.mkdir(parents=True, exist_ok=True)

        def setup(path, sql):
            with contextlib.closing(sqlite3.connect(path)) as d:
                d.executescript(sql)

        if name == "antigravity":
            setup(
                s.path,
                """create table conversation_summaries(conversation_id,title,workspace_uris,nesting_depth,parent_conversation_id,killed,status,preview,raw_summary);
            insert into conversation_summaries values('one','old','',0,'',0,'CASCADE_RUN_STATUS_IDLE','old',X'0A036F6C641001');
            create table conversations_fts(conversation_id,chunk_index,title,user_body,user_step_byte_offsets,archived);
            insert into conversations_fts values('one',0,'old','taskextra','[[0,0],[2,4]]',0);""",
            )
        elif name == "minimax":
            setup(
                s.path,
                """create table local_runtime_sessions(session_id,title,workspace_dir,columnar_version,visibility,session_kind,archived,parent_session_id,origin_cron_id,status,record_json);
            insert into local_runtime_sessions values('one','old','',3,'visible','conversation',0,null,null,'idle','{}');
            create table local_runtime_message_rows(session_id,role,created_at_ms,data_json);
            insert into local_runtime_message_rows values('one','user',1,'{"msg_content":"task"}');""",
            )
        elif name == "zcode":
            setup(
                s.path,
                """create table tasks(task_id,title,workspace_path,deleted,archived,cron_automation_id,forked_from_task_id,cli_title_source,title_overridden,cli_title);
            insert into tasks values('one','old','',0,0,null,null,'generated',0,'old');""",
            )
            s.peer.parent.mkdir(parents=True, exist_ok=True)
            setup(
                s.peer,
                """create table session(id,parent_id,time_deleted,time_archived,title_source,title);
            insert into session values('one',null,null,null,'generated','old');
            create table message(id,session_id,time_created,data);
            insert into message values(1,'one',1,'{"role":"user"}');
            create table part(session_id,message_id,time_created,data);
            insert into part values('one',1,1,'{"type":"text","text":"task"}');""",
            )
        else:
            setup(
                s.path,
                """create table sessions(id,title,cwd,custom_title,deleted_at,is_background_automation,status);
            insert into sessions values('one','old','',null,null,0,'completed');""",
            )
            path = s.path.parent / "projects" / "folder"
            path.mkdir(parents=True)
            (path / "one.jsonl").write_text(
                '{"sessionId":"one","role":"user","content":[{"type":"input_text","text":"task"}]}'
            )
        return s

    def test_roundtrips(self):
        with patch.object(stores, "available", return_value=True):
            for k in ["workbuddy", "workbuddy-ai", "minimax", "zcode", "antigravity"]:
                with self.subTest(k=k):
                    s = self.store(k)
                    self.assertEqual(s.prompt("one"), "task")
                    p = s.plan("one", "old", "示例-" + "汉" * 49)
                    s.change(p)
                    self.assertEqual(s.entries()[0]["title"], p["new"])
                    with self.assertRaises(stores.Conflict):
                        s.change(p)
                    s.change(p, True)
                    self.assertEqual(s.entries()[0]["title"], "old")

    def test_baseline_and_lock(self):
        s = self.store("minimax")
        S.baseline(s)
        self.assertEqual(list(S.proposals(s, self.c, True)), [])
        p = next(S.proposals(s, self.c))
        with patch.object(stores, "available", return_value=False), self.assertRaises(stores.Conflict):
            s.change(p)

    def test_recheck_on_change(self):
        s = self.store("workbuddy")
        p = next(S.proposals(s, self.c))
        with contextlib.closing(sqlite3.connect(s.path)) as d:
            d.execute("update sessions set custom_title='manual'")
            d.commit()
        with patch.object(stores, "available", return_value=True), self.assertRaises(stores.Conflict):
            s.change(p)
        self.assertEqual(s.entries()[0]["title"], "old")

    def test_auto(self):
        s = self.store("workbuddy")
        with S.journal() as d:
            d.execute("insert into jobs values('workbuddy','','baseline',0,null,null)")
        self.assertEqual(list(S.proposals(s, self.c, True)), [])
        with (
            patch.object(stores, "available", return_value=True),
            patch.object(S, "available", return_value=True),
            patch.object(S.time, "time", return_value=9999999999),
        ):
            S.apply(next(S.proposals(s, self.c, True)))
            self.assertEqual(s.entries()[0]["title"], "通用-task")
            self.assertEqual(list(S.proposals(s, self.c, True)), [])
            self.assertEqual(S.history()[0]["status"], "done")
