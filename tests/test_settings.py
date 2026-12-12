import contextlib
import http.client
import json
import sys
import tempfile
import threading
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import codex_rpc
import engine as E
import handler as H
import panel


class SettingsTest(unittest.TestCase):
    def setUp(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.multiple(E, DATA=folder, SETTINGS=folder / "settings.json"))
        self.c = dict(E.config(), engine="local")
        self.c.update(
            platforms={"codex": "codex"},
            overrides={
                "codex": {"limit": 10, "model": "gpt-6-luna", "language": "English", "style": "短句"}
            },
        )
        E.save(self.c)

    def test_scope(self):
        with patch.object(E, "sol", return_value="Map-Fix zoom") as sol:
            self.assertEqual(E.generate(E.config(), "codex", "调地图缩放"), "Map-Fix zoom")
            self.assertEqual(sol.call_args.args[0]["model"], "gpt-6-luna")
            self.assertIn("English", sol.call_args.args[1])
            self.assertEqual(E.generate(E.config(), "zcode", "《导航》调地图缩放"), "导航-调地图缩放")
            sol.assert_called_once()
        with self.assertRaises(ValueError):
            E.validate(dict(self.c, overrides={"codex": {"limit": 0}}))

    def test_dynamic(self):
        t = {"name": "initial", "createdAt": 9999999999}
        calls = []

        @contextlib.contextmanager
        def server():
            def rpc(method, **args):
                if method == "thread/read":
                    return {"thread": dict(t)}
                t["name"] = args["name"]
                calls.append(args["name"])

            yield rpc

        ev = dict(session_id=str(uuid.uuid4()), prompt="《地图》调整样式", turn_id="a")
        E.save(dict(E.DEFAULT, engine="local", frequency="dynamic"))
        with patch.object(codex_rpc, "server", server):
            H.hook("codex", ev, 0)
            H.hook("codex", ev, 0)
            H.hook("codex", dict(ev, turn_id="b", prompt="《地图》调整配色"), 0)
            t["name"] = "手动命名"
            H.hook("codex", dict(ev, turn_id="c"), 0)
            self.assertEqual(t["name"], "手动命名")
            self.assertEqual(calls, ["地图-调整样式", "地图-调整配色"])
            E.save(dict(E.DEFAULT, enabled=False))
            H.hook("codex", dict(ev, session_id=str(uuid.uuid4())), 0)
            self.assertEqual(len(calls), 2)

    def test_endpoint(self):
        with panel.Panel() as s:
            thread = threading.Thread(target=s.serve_forever, daemon=True)
            thread.start()

            def post(path, body, **headers):
                conn = http.client.HTTPConnection("127.0.0.1", s.server_port, timeout=3)
                try:
                    conn.request(
                        "POST",
                        path,
                        json.dumps(body),
                        {
                            "Origin": s.origin,
                            "X-ASN": s.token,
                            "Content-Type": "application/json",
                            **headers,
                        },
                    )
                    r = conn.getresponse()
                    return r.status, json.loads(r.read())
                finally:
                    conn.close()

            try:
                self.assertEqual(post("/load", {}, Origin="https://example.invalid")[0], 403)
                self.assertEqual(post("/load", {}, **{"X-ASN": "invalid"})[0], 403)
                self.assertEqual(post("/load", {}, Host="example.invalid")[0], 403)
                status, data = post("/load", {})
                self.assertEqual(status, 200)
                self.assertEqual(
                    post("/preview", dict(settings=data["settings"], prompt="sample", app="codex"))[0],
                    400,
                )
                data["settings"]["limit"] = 16
                self.assertEqual(post("/save", data)[0], 200)
                self.assertEqual(post("/save", data)[0], 409)
                self.assertEqual(E.config()["limit"], 16)
                self.assertEqual(
                    json.loads((E.DATA / "settings.previous.json").read_text("utf8"))["limit"], 18
                )
            finally:
                s.shutdown()
                thread.join(2)
