import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import engine as E
import handler as H


class HostTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.multiple(E, DATA=root, SETTINGS=root / "settings.json"))
        for name in ("sol", "api", "generate"):
            self.enterContext(
                patch.object(E, name, side_effect=AssertionError("unexpected independent generation"))
            )
        self.event = dict(session_id="session", prompt="星河改进地图拖动功能", turn_id="turn")
        self.config = dict(
            E.DEFAULT, aliases={"星河": "星河游记"}, overrides={"codex": {"extra": "codex only"}}
        )
        E.save(self.config)

    def test_context_only(self):
        for app in E.PLATFORMS:
            with self.subTest(app=app):
                agy = app == "antigravity"
                ev = (
                    dict(conversationId="session", lastUserInput=self.event["prompt"])
                    if agy
                    else self.event
                )
                reply = H.hook(app, ev)
                context = (
                    reply["injectSteps"][0]["systemMessage"]["systemMessage"]
                    if agy
                    else reply["hookSpecificOutput"]["additionalContext"]
                )
                self.assertIn("星河游记", context)
                self.assertNotIn(self.event["prompt"], context)
                self.assertEqual("codex only" in context, app == "codex")
                marker = json.loads(H.path_for(app, "session").read_text("utf8"))
                self.assertEqual(marker["status"], "requested")
                self.assertNotIn("title", marker)
                self.assertEqual(H.hook(app, ev), {})

    def test_routes_and_guards(self):
        for app in E.PLATFORMS:
            self.assertEqual(
                E.effective(dict(self.config, engine="codex"), app)["engine"],
                "codex" if app == "codex" else "host",
            )
        self.assertEqual(H.hook("workbuddy", dict(self.event, prompt="你好")), {})
        self.assertEqual(H.hook("workbuddy", dict(self.event, agent_id="child")), {})
        E.save(dict(self.config, disabled=["workbuddy"], frequency="dynamic"))
        self.assertEqual(H.hook("workbuddy", self.event), {})
        self.assertTrue(H.hook("minimax", self.event))
        self.assertFalse(H.hook("minimax", self.event))
        self.assertTrue(H.hook("minimax", dict(self.event, turn_id="next")))

    def test_packaged_commands(self):
        for app in ("codex", "workbuddy", "zcode", "minimax", "minimax-cli", "antigravity"):
            with self.subTest(app=app):
                path = (
                    Path(__file__).resolve().parents[1]
                    / "plugins"
                    / ("agent-session-namer" if app == "minimax" else app)
                )
                target = app.split("-")[0]
                ev = dict(
                    self.event, session_id=app, conversationId=app, lastUserInput=self.event["prompt"]
                )
                env = dict(os.environ, ASN_HOME=str(E.DATA))
                env.pop("ASN_GENERATING", None)
                r = subprocess.run(
                    [sys.executable, "-I", str(path / "handler.py"), target],
                    input=json.dumps(ev).encode(),
                    env=env,
                    capture_output=True,
                    timeout=8,
                    check=True,
                )
                self.assertIn("星河游记", r.stdout.decode("utf8"))
                self.assertNotIn("__HOST__", (path / "skills/session-title/SKILL.md").read_text("utf8"))
                if app in ("minimax", "codex"):
                    h = json.loads((path / "hooks/hooks.json").read_text("utf8"))["hooks"][
                        "UserPromptSubmit"
                    ][0]["hooks"][0]
                    self.assertFalse(h.get("async"))
                    self.assertIn("handler.py", h["command"])
