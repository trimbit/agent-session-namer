"""Command line, Codex bridge and Windows launcher."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import engine as E
import service as S
from stores import PATHS, Store


def command_for(action):
    if getattr(sys, "frozen", False):
        binary = "asn.exe" if action == "hook" else "AgentSessionNamer.exe"
        return [str(Path(sys.executable).with_name(binary)), action]
    py = Path(sys.executable)
    if os.name == "nt":
        py = py.with_name("python.exe" if action == "hook" else "pythonw.exe")
    return [str(py), "-I", str(ROOT / "app.py"), action]


def codex_hooks(enable):
    S.initialize()
    f = E.CODEX / "hooks.json"
    if not f.parent.is_dir():
        raise FileNotFoundError("请先安装并启动 Codex")
    data = json.loads(f.read_text("utf-8-sig")) if f.exists() else {}
    items = data.setdefault("hooks", {}).setdefault("UserPromptSubmit", [])
    before = json.dumps(data)
    legacy = E.DATA / "legacy-user-prompt.json"
    old = [x for x in items if any("luna-title" in h.get("command", "") for h in x.get("hooks", []))]
    if enable and old:
        if (
            len(old) != 1
            or len(old[0]["hooks"]) != 1
            or not old[0]["hooks"][0]["command"]
            .replace(chr(92), "/")
            .rstrip(chr(34))
            .endswith("/luna-title/namer.py")
        ):
            raise RuntimeError("存在无法识别的旧版入口，未改动")
        legacy.write_text(json.dumps([items.index(old[0]), old[0]]), "utf8")
        items.remove(old[0])
    if not enable and not old and legacy.exists():
        idx, entry = json.loads(legacy.read_text("utf8"))
        items.insert(idx, entry)
    command = subprocess.list2cmdline(command_for("hook"))
    if enable and any(
        "AgentSessionNamer" in h.get("command", "") and command != h.get("command")
        for item in items
        for h in item.get("hooks", [])
    ):
        raise RuntimeError("已有另一位置的安装，请先在原位置移除 Hook")
    items[:] = [
        x
        for x in items
        if not (len(x.get("hooks", [])) == 1 and x["hooks"][0].get("command") == command)
    ]
    if enable:
        items.append({"hooks": [{"type": "command", "command": command, "async": True, "timeout": 100}]})
    if before == json.dumps(data):
        return
    if f.exists():
        shutil.copy2(f, E.DATA / ("hooks-" + str(time.time_ns()) + ".bak"))
    tmp = f.with_name("hooks." + str(time.time_ns()) + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), "utf8")
    os.replace(tmp, f)
    if not enable:
        legacy.unlink(missing_ok=True)
    if enable:
        (E.DATA / "since").write_text(str(int(time.time())), "ascii")


def background(start):
    S.initialize()
    flag = E.DATA / "watch.enabled"
    if not start:
        flag.unlink(missing_ok=True)
        return
    if os.name != "nt":
        raise RuntimeError("后台存储适配仅支持 Windows")
    c = E.config()
    if not c["watch"]:
        raise ValueError("请先勾选并保存需要监听的客户端")
    if not flag.exists():
        for key in PATHS:
            if key == "zcli":
                continue
            s = Store(key)
            if s.kind in c["watch"] and s.path.is_file():
                S.baseline(s)
    flag.touch()
    subprocess.Popen(
        command_for("watch"),
        cwd=E.DATA,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=E.FLAGS,
    )


def startup(on):
    p = (
        Path(os.environ["APPDATA"])
        / "Microsoft/Windows/Start Menu/Programs/Startup/AgentSessionNamer.vbs"
    )
    if not on:
        if p.exists() and p.read_text("utf16").startswith("' Agent Session Namer"):
            p.unlink()
        return
    if p.exists() and not p.read_text("utf16").startswith("' Agent Session Namer"):
        raise FileExistsError()
    cmd = subprocess.list2cmdline(command_for("watch"))
    p.write_text(
        '\' Agent Session Namer\nCreateObject("WScript.Shell").Run "'
        + cmd.replace('"', '""')
        + '", 0, False\n',
        "utf16",
    )


def doctor():
    data = []
    try:
        data.append(("codex", "找到 CLI" if E.codex_exe() else "未安装"))
    except Exception:
        data.append(("codex", "未找到 CLI"))
    for key in PATHS:
        if key == "zcli":
            continue
        s = Store(key)
        try:
            msg = "未发现本地库"
            if s.path.exists():
                s.entries()
                msg = "已识别 · " + str(len(s.ids())) + " 条索引"
        except Exception as ex:
            msg = "不兼容或占用 " + type(ex).__name__
        data.append((key, msg))
    return data


def main():
    if sys.stdout:
        sys.stdout.reconfigure(encoding="utf8")
    parser = argparse.ArgumentParser(description="Agent Session Namer")
    parser.add_argument(
        "action",
        nargs="?",
        default="gui",
        choices=[
            "gui",
            "doctor",
            "hook",
            "enable-codex",
            "disable-codex",
            "watch",
            "start",
            "stop",
            "preview",
        ],
    )
    parser.add_argument("--app", choices=E.PLATFORMS, default="codex")
    opt = parser.parse_args()
    if opt.action == "hook":
        try:
            S.hook(json.load(sys.stdin.buffer))
        except Exception as ex:
            S.initialize()
            (E.DATA / "last-hook-error.txt").write_text(
                time.strftime("%Y-%m-%d %H:%M:%S") + " " + type(ex).__name__, "utf8"
            )
        print("{}")
    elif opt.action == "doctor":
        for k, msg in doctor():
            print(k, msg)
    elif opt.action in ("enable-codex", "disable-codex"):
        codex_hooks(opt.action == "enable-codex")
        print("请在 Codex 设置 → Hooks 中检查并信任该定义。")
    elif opt.action in ("start", "stop"):
        background(opt.action == "start")
    elif opt.action == "watch":
        S.watcher()
    elif opt.action == "preview":
        print(E.generate(E.config(), opt.app, sys.stdin.read()) or "WAIT")
    else:
        S.initialize()
        import gui

        gui.show()


if __name__ == "__main__":
    main()
