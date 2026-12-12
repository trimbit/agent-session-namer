"""Client model catalogs. Discovery runs only on an explicit settings request."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
from pathlib import Path

import engine as E

MODEL = re.compile(r"[\w][\w./:-]{0,119}")
H = Path.home()
PROGRAMS = Path(os.environ.get("LOCALAPPDATA", H / "AppData/Local")) / "Programs"
MM = H / ".minimax-code"
Z_HOME = H / ".zcode/v2"
Z_RES = PROGRAMS / "ZCode/resources"


def read(path):
    return json.loads(path.read_text("utf-8-sig"))


def program(name):
    cmd = shutil.which(name)
    if not cmd and name == "agy":
        default = PROGRAMS.parent / "agy/bin/agy.exe"
        if default.is_file():
            cmd = str(default)
    if not cmd:
        raise ValueError(f"未找到 {name}，请先安装对应客户端或 CLI。")
    return cmd


def client(app):
    if app == "antigravity":
        return [program("agy")]
    if app == "workbuddy":
        files = list(
            (PROGRAMS / "WorkBuddyAI/versions").glob(
                "*/resources/app.asar.unpacked/cli/dist/codebuddy-lite-wb.mjs"
            )
        )
        if files:
            return [program("node"), str(max(files, key=lambda p: p.stat().st_mtime))]
        return [program("codebuddy")]
    if app == "minimax":
        if (MM / "current").is_file():
            version = (MM / "current").read_text().strip()
            if re.fullmatch(r"[A-Za-z0-9][\w.-]*", version):
                script = MM / "releases" / version / "node_modules/@minimax-ai/code/cli.js"
                if script.is_file():
                    return [program("node"), str(script)]
        return [program("mcode")]
    if app == "zcode":
        script = Z_RES / "glm/zcode.cjs"
        if script.is_file():
            return [program("node"), str(script)]
        return [program("zcode")]
    raise ValueError("请选择客户端")


def run(app, args, stdin="", timeout=15):
    with tempfile.TemporaryDirectory(prefix="namer-") as tmp:
        p = subprocess.run(
            client(app) + args,
            input=stdin.encode(),
            cwd=tmp,
            capture_output=True,
            timeout=timeout,
            env={**os.environ, "ASN_GENERATING": "1", "NO_COLOR": "1"},
            creationflags=E.FLAGS,
        )
        if p.returncode:
            raise ValueError("客户端未完成操作，请检查 CLI 登录、版本及模型权限。")
        return (
            (p.stdout if stdin or app == "minimax" else p.stdout + b"\n" + p.stderr)
            .decode("utf8", "replace")
            .strip()
        )


def desktop_models(path):
    # Read model identifiers only. Never include provider options in the response.
    if not path.is_file():
        return
    provider = None
    models = False
    active = False
    for line in path.read_text("utf-8-sig").splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if not line.startswith(" "):
            active = line.strip() == "provider:"
            provider = None
            models = False
        if not active:
            continue
        m = re.fullmatch(r"  ([\w.-]+):\s*", line)
        if m:
            provider = m[1]
            models = False
        if provider and re.match(r"^    \S", line):
            models = line.strip() == "models:"
        m = re.fullmatch(r'      [\'"]?([\w./:-]+?)[\'"]?:\s*', line)
        if models and m:
            yield provider, m[1]


def z_paths():
    files = list((Z_HOME / "runtime/provider").glob("*/*/*/zcode-builtin.json"))
    builtin = (
        max(files, key=lambda p: p.stat().st_mtime)
        if files
        else Z_RES / "config/provider/zcode-builtin.json"
    )
    return builtin, Z_HOME / "provider_config.json"


def z_models():
    builtin, personal = z_paths()
    settings = read(Z_HOME / "setting.json") if (Z_HOME / "setting.json").is_file() else {}
    family = settings.get("providerFamilyDomain")
    kind = settings.get("providerFamilyConnectionSelections", {}).get(family, {}).get("kind")
    preferred = f"account:{family}-{kind}" if family and kind else None
    for path in [builtin, personal]:
        if not path.is_file():
            continue
        cfg = read(path)["config"]
        providers = cfg["providerConfigRules"]["providerRules"]
        allowed = {
            p["providerId"]
            for p in providers
            if p.get("config", {}).get("enabled", True)
            and (path != builtin or not preferred or p["providerId"] == preferred)
        }
        rules = cfg["modelConfigRules"]
        pairs = {}
        for p in providers:
            for model in p["config"].get("builtinModelIds", []):
                pairs[p["providerId"], model] = True
        for key in ("builtinProviderModelRules", "providerModelRules", "manualProviderModelRules"):
            for r in rules.get(key, []):
                if r.get("providerId") and r.get("modelId"):
                    pairs[r["providerId"], r["modelId"]] = r.get("config", {}).get("enabled", True)
        for (p, m), enabled in pairs.items():
            if p in allowed and enabled:
                yield f"{p}/{m}", m


def catalog(app):
    rows = {}

    def add(ident, label=None):
        if isinstance(ident, str) and MODEL.fullmatch(ident):
            name = (
                label
                if isinstance(label, str) and re.fullmatch(r"[\w .():/＋+-]{1,120}", label)
                else ident
            )
            rows[ident] = {"id": ident, "name": name}

    if app == "codex":
        from codex_rpc import server

        E.DATA.mkdir(exist_ok=True, parents=True)
        with server() as rpc:
            cursor = None
            for _ in range(5):
                page = rpc(
                    "model/list",
                    limit=100,
                    includeHidden=False,
                    **({"cursor": cursor} if cursor else {}),
                )
                for m in page["data"]:
                    if not m.get("hidden"):
                        add(m.get("id"), m.get("displayName"))
                cursor = page.get("nextCursor")
                if not cursor:
                    break
        source = "Codex · model/list"
    elif app == "antigravity":
        for line in run(app, ["models"]).splitlines():
            ident, sep, label = line.partition("\t")
            if sep:
                add(ident.strip(), label.strip())
        source = "Antigravity · agy models"
    elif app == "workbuddy":
        text = run(app, ["--help"])
        line = re.search(r"--model <model>[^\n]*?supported:\s*\(([^)]*)\)", text)
        if line:
            for model in line[1].split(","):
                add(model.strip())
        source = "WorkBuddy · 内置 CLI（含自定义模型）"
    elif app == "minimax":
        providers = json.loads(run(app, ["provider", "list", "--json"]))["providers"]
        official = None
        for p in providers:
            if not p.get("enabled", True):
                continue
            key = p["providerId"]
            if p.get("active") and key in ("minimax_oauth", "minimax_api"):
                official = key
            for m in p.get("models", []):
                model = m if isinstance(m, str) else m.get("modelId") or m.get("id")
                if model:
                    add(key + "/" + model, model)
        for key, m in desktop_models(H / ".minimax/config.yaml"):
            if key == "minimax" and official:
                key = official
            add(key + "/" + m, m)
        source = "MiniMax · CLI 提供商与桌面配置"
    elif app == "zcode":
        client(app)
        for ident, label in z_models():
            add(ident, label)
        source = "ZCode · 本地套餐与模型目录"
    else:
        raise ValueError("请选择客户端")
    if not rows:
        raise ValueError("没有读到可选模型，请检查客户端登录状态和版本。")
    return {"models": list(rows.values()), "source": source}


def z_generate(model, prompt):
    provider, mid = model.split("/", 1)
    builtin, personal = z_paths()
    env = {**os.environ, "ASN_GENERATING": "1"}
    if builtin.is_file() and personal.is_file():
        env.update(
            ZCODE_BUILTIN_PROVIDER_CONFIG_FILE=str(builtin),
            ZCODE_PERSONAL_PROVIDER_CONFIG_FILE=str(personal),
        )
    with tempfile.TemporaryDirectory(prefix="namer-") as tmp:
        req = dict(
            id=1,
            method="workspace/generateText",
            params=dict(
                workspace=dict(workspacePath=tmp, workspaceKey=tmp),
                selection=dict(providerId=provider, modelId=mid),
                prompt=prompt,
                querySource="session-title",
                maxOutputTokens=256,
            ),
        )
        with subprocess.Popen(
            client("zcode") + ["app-server"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            cwd=tmp,
            env=env,
            creationflags=E.FLAGS,
        ) as proc:
            timer = threading.Timer(48, proc.kill)
            timer.start()
            try:
                proc.stdin.write((json.dumps(req) + "\n").encode())
                proc.stdin.flush()
                for line in proc.stdout:
                    msg = json.loads(line)
                    if msg.get("id") != 1:
                        continue
                    result = msg.get("result", {})
                    selection = result.get("selection", {})
                    if selection.get("modelId") != mid or selection.get("providerId") != provider:
                        break
                    return result["text"].strip()
            finally:
                timer.cancel()
                proc.stdin.close()
                try:
                    proc.wait(2)
                except subprocess.TimeoutExpired:
                    proc.kill()
    raise ValueError("ZCode 未返回所选模型的标题，请检查账号权限。")


def generate(app, c, rule, payload):
    model = c["model"]
    if not MODEL.fullmatch(model):
        raise ValueError("无效的模型名称")
    prompt = rule + "\n" + payload
    if app == "zcode":
        return z_generate(model, prompt)
    if app == "workbuddy":
        opts = [
            "--print",
            "--model",
            model,
            "--tools",
            "",
            "--no-session-persistence",
            "--strict-mcp-config",
            "--system-prompt",
            rule,
        ]
        return run(app, opts, payload, 48)
    if app == "antigravity":
        opts = [
            "--print",
            "--model",
            model,
            "--mode",
            "plan",
            "--sandbox",
            "--disable-slash-commands",
            "--print-timeout",
            "40s",
        ]
        return run(app, opts, prompt, 48)
    if app == "minimax":
        opts = [
            "exec",
            "--input",
            "-",
            "--model",
            model,
            "--mode",
            "lightweight",
            "--max-steps",
            "1",
            "--system-prompt",
            rule,
            "--timeout",
            "40s",
        ]
        return run(app, opts, payload, 48)
    raise ValueError("请选择对应客户端的模型")
