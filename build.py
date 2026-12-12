"""Generate directly installable folders. No downloads, installers or background services."""

import json
import struct
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent
NAME = "agent-session-namer"
MARKET = "session-namer"
TITLE = "会话命名助手"


def put(path, obj):
    file = ROOT / path
    file.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(obj, bytes):
        file.write_bytes(obj)
        return
    if not isinstance(obj, str):
        obj = json.dumps(obj, indent=2, ensure_ascii=False)
    file.write_text(obj.rstrip() + "\n", encoding="utf8", newline="\n")


def badge():
    def chunk(key, data):
        return struct.pack(">I", len(data)) + key + data + struct.pack(">I", zlib.crc32(key + data))

    def pixel(x, y):
        if max(0, 12 - x, x - 51) ** 2 + max(0, 12 - y, y - 51) ** 2 > 144:
            return bytes(4)
        if 14 <= x < 50 and 16 <= y < 23 or 14 <= x < 42 and 30 <= y < 35:
            return bytes.fromhex("f5ffffff")
        if 14 <= x < 31 and 42 <= y < 47:
            return bytes.fromhex("77efcaff")
        return bytes.fromhex("0c4749ff")

    rows = b"".join(b"\0" + b"".join(pixel(x, y) for x in range(64)) for y in range(64))
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", 64, 64, 8, 6, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(rows))
        + chunk(b"IEND", b"")
    )


def build(exclude=()):
    for app in ["codex", "antigravity", "workbuddy", "zcode", "minimax-cli", "minimax"]:
        if app in exclude:
            continue
        path = Path("plugins") / (NAME if app == "minimax" else app)
        m = dict(
            name=NAME,
            version="2.3.0",
            description="自动设置 Codex 标题" if app == "codex" else "按自定义规则生成会话标题建议",
        )
        put(
            path / "skills/session-title/SKILL.md",
            (ROOT / "title-skill.md").read_text("utf8").replace("__HOST__", app.split("-")[0]),
        )
        for source, target in [
            ("settings-skill.md", "SKILL.md"),
            ("panel.py", "panel.py"),
            ("panel.html", "panel.html"),
        ]:
            put(
                path / "skills/session-settings" / target,
                (ROOT / source).read_text("utf8").replace("__HOST__", app.split("-")[0]),
            )
        for file in ("models.py", "codex_rpc.py"):
            put(path / file, (ROOT / file).read_text("utf8"))
        if app == "minimax":
            put(path / "engine.py", (ROOT / "engine.py").read_text("utf8"))
            put(path / "handler.py", (ROOT / "handler.py").read_text("utf8"))
            put(
                path / "hooks/hooks.json",
                {
                    "hooks": {
                        "UserPromptSubmit": [
                            {
                                "hooks": [
                                    {
                                        "type": "command",
                                        "command": 'python -I "$' + '{PLUGIN_ROOT}/handler.py" minimax',
                                        "timeout": 10,
                                    }
                                ]
                            }
                        ]
                    }
                },
            )
            put(path / "icon.png", badge())
            put(
                path / ".minimax-plugin/plugin.json",
                dict(
                    m,
                    schemaVersion=1,
                    hooks=["hooks/hooks.json"],
                    displayName=TITLE,
                    icon="icon.png",
                    author=NAME,
                    category="Productivity",
                    exampleQueries=["给当前对话起个简洁标题"],
                    apps=[],
                    mcpServers=[],
                    skills=["skills/session-title/SKILL.md", "skills/session-settings/SKILL.md"],
                ),
            )
            put(
                ".minimax-plugin/marketplace.json",
                dict(
                    schemaVersion=1,
                    plugins=[dict(name=NAME, path=path.as_posix(), deliveryTargets=["desktop"])],
                ),
            )
            continue
        for file in ("engine.py", "handler.py"):
            put(path / file, (ROOT / file).read_text("utf8"))
        if app == "antigravity":
            put(path / "plugin.json", dict(m, displayName=TITLE, author=NAME, logo="icon.png"))
            put(path / "icon.png", badge())
            put(
                path / "hooks.json",
                {
                    NAME: {
                        "PreInvocation": [
                            {
                                "type": "command",
                                "command": "python -I ./handler.py antigravity",
                                "timeout": 70,
                            }
                        ]
                    }
                },
            )
            continue
        host = app.split("-")[0]
        var = {
            "codex": "PLUGIN_ROOT",
            "workbuddy": "CODEBUDDY_PLUGIN_ROOT",
            "zcode": "ZCODE_PLUGIN_ROOT",
            "minimax": "CLAUDE_PLUGIN_ROOT",
        }[host]
        entry = "$" + "{" + var + "}/handler.py"
        h = {"type": "command", "command": 'python -I "' + entry + '" ' + host, "timeout": 100}
        if app == "zcode":
            h = {"type": "process", "command": "python", "args": ["-I", entry, host], "timeoutMs": 70000}
        hooks = {"UserPromptSubmit": [{"hooks": [h]}]}
        if host != "minimax":
            put(path / "hooks/hooks.json", dict(hooks=hooks))
        source = "./" + path.as_posix()
        if app == "codex":
            put(
                path / "plugin.json", dict(m, extensions={"com.openai": {"hooks": "./hooks/hooks.json"}})
            )
            put(
                ".agents/plugins/marketplace.json",
                dict(
                    name=MARKET,
                    interface={"displayName": TITLE},
                    plugins=[
                        dict(
                            name=NAME,
                            source=dict(source="local", path=source),
                            policy=dict(installation="AVAILABLE", authentication="ON_INSTALL"),
                            category="Productivity",
                        )
                    ],
                ),
            )
        else:
            sub = Path(
                "." + {"workbuddy": "codebuddy", "zcode": "zcode", "minimax": "claude"}[host] + "-plugin"
            )
            put(path / sub / "plugin.json", dict(m, hooks=hooks) if host == "minimax" else m)
            put(
                sub / "marketplace.json",
                dict(name=MARKET, owner={"name": NAME}, plugins=[dict(m, source=source)]),
            )


if __name__ == "__main__":
    build()
