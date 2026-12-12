import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import engine as E
import models as M


class CatalogTests(unittest.TestCase):
    def test_no_implicit_read(self):
        with patch.object(M, "catalog", side_effect=AssertionError("unexpected refresh")):
            for client in E.PLATFORMS:
                self.assertEqual(E.effective(E.DEFAULT, client)["engine"], "host")
            c = dict(
                E.DEFAULT,
                platforms={"workbuddy": "native"},
                overrides={"workbuddy": {"model": "chosen-id"}},
            )
            with patch.object(M, "run", return_value="示例-简化排版") as client:
                E.generate(c, "workbuddy", "简化页面排版")
                self.assertIn("chosen-id", client.call_args.args[1])
                self.assertNotIn("简化页面排版", str(client.call_args.args[1]))
                self.assertEqual(E.effective(c, "antigravity")["engine"], "host")

    def test_cli_formats(self):
        with patch.object(
            M, "run", return_value="Fetching available models...\nmodel-a\tModel A\nmodel-b\tModel B"
        ):
            self.assertEqual(
                [m["id"] for m in M.catalog("antigravity")["models"]], ["model-a", "model-b"]
            )
        with patch.object(
            M,
            "run",
            return_value="  --model <model>   Currently supported: (auto, test:one, test:one, invalid value)",
        ):
            self.assertEqual([m["id"] for m in M.catalog("workbuddy")["models"]], ["auto", "test:one"])
        with patch.object(M, "run", return_value="unknown format"):
            with self.assertRaises(ValueError):
                M.catalog("workbuddy")

    def test_minimax_allowlist(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(M, "H", Path(folder)):
            p = M.H / ".minimax/config.yaml"
            p.parent.mkdir()
            p.write_text(
                "provider:\n  minimax:\n    options:\n      ignored: private\n    models:\n      Model-A:\n        name: another\nother:\n  models:\n      NotAModel:\n",
                "utf8",
            )
            raw = {
                "providers": [
                    {
                        "providerId": "minimax_oauth",
                        "enabled": True,
                        "active": True,
                        "models": [],
                        "other": "private",
                    }
                ]
            }
            with patch.object(M, "run", return_value=json.dumps(raw)):
                self.assertEqual(
                    M.catalog("minimax")["models"], [dict(id="minimax_oauth/Model-A", name="Model-A")]
                )

    def test_zcode_plan(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(M, "Z_HOME", Path(folder)):
            (M.Z_HOME / "setting.json").write_text(
                json.dumps(
                    dict(
                        providerFamilyDomain="test",
                        providerFamilyConnectionSelections={"test": {"kind": "plan"}},
                    )
                )
            )
            p = M.Z_HOME / "runtime/provider/os/ver/env/zcode-builtin.json"
            p.parent.mkdir(parents=True)
            cfg = {
                "providerConfigRules": {
                    "providerRules": [
                        {
                            "providerId": "account:test-plan",
                            "config": {"builtinModelIds": ["one", "two"]},
                        },
                        {"providerId": "other", "config": {"builtinModelIds": ["three"]}},
                    ]
                },
                "modelConfigRules": {
                    "builtinProviderModelRules": [
                        {
                            "providerId": "account:test-plan",
                            "modelId": "two",
                            "config": {"enabled": False},
                        }
                    ]
                },
            }
            p.write_text(json.dumps({"config": cfg}))
            self.assertEqual(list(M.z_models()), [("account:test-plan/one", "one")])

    def test_native_routing(self):
        for app in E.PLATFORMS:
            if app == "codex":
                continue
            cfg = dict(
                E.DEFAULT, platforms={app: "native"}, overrides={app: {"model": "provider/chosen"}}
            )
            with (
                patch.object(M, "run", return_value="地图-颜色优化") as cli,
                patch.object(M, "z_generate", return_value="地图-颜色优化") as z,
                patch.object(E, "api", side_effect=AssertionError),
                patch.object(E, "sol", side_effect=AssertionError),
            ):
                self.assertEqual(E.generate(cfg, app, "调整颜色"), "地图-颜色优化")
                if app == "zcode":
                    self.assertEqual(z.call_args.args[0], "provider/chosen")
                else:
                    self.assertEqual(cli.call_args.args[0], app)
                    opts = cli.call_args.args[1]
                    self.assertEqual(opts[opts.index("--model") + 1], "provider/chosen")
