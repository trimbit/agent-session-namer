/**
 * Cross-platform (macOS & Windows) adapters for Codex, Antigravity, and OpenCode.
 * Zero third-party dependencies. Discovery runs only on explicit request.
 */

import { spawn } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import readline from "node:readline";

import { MODEL_RE, VERSION, clean, codexHome, dataDir, isSensitive } from "./core.mjs";

const IS_WIN = process.platform === "win32";
const IS_MAC = process.platform === "darwin";
const LABEL_RE = /^[\w .():/＋+\-]{1,120}$/;

function isFile(p) {
  try {
    return Boolean(p) && fs.statSync(p).isFile();
  } catch {
    return false;
  }
}

export function which(name) {
  const pathEnv = process.env.PATH || "";
  const rawExts = IS_WIN
    ? (process.env.PATHEXT || ".EXE;.CMD;.BAT").split(";").filter(Boolean)
    : [""];
  const hasExt = IS_WIN && rawExts.some((ext) => name.toLowerCase().endsWith(ext.toLowerCase()));
  const exts = hasExt ? [""] : rawExts;
  for (const dir of pathEnv.split(path.delimiter)) {
    if (!dir) continue;
    for (const ext of exts) {
      const candidate = path.join(dir, name + ext);
      if (isFile(candidate)) return candidate;
    }
  }
  return null;
}

export function findCodex() {
  if (IS_WIN && process.env.LOCALAPPDATA) {
    const base = path.join(process.env.LOCALAPPDATA, "OpenAI", "Codex", "bin");
    try {
      const entries = fs
        .readdirSync(base, { withFileTypes: true })
        .filter((d) => d.isDirectory())
        .map((d) => ({
          exe: path.join(base, d.name, "codex.exe"),
          mtime: fs.statSync(path.join(base, d.name)).mtimeMs,
        }))
        .filter((x) => isFile(x.exe))
        .sort((a, b) => b.mtime - a.mtime);
      if (entries.length) return entries[0].exe;
    } catch {
      // ignore missing dir
    }
  }
  const fromPath = which("codex");
  if (fromPath) return fromPath;

  const extra = IS_MAC
    ? [
        "/opt/homebrew/bin/codex",
        "/usr/local/bin/codex",
        path.join(os.homedir(), ".local/bin/codex"),
      ]
    : [path.join(os.homedir(), ".local/bin/codex")];
  for (const p of extra) {
    if (isFile(p)) return p;
  }
  throw new Error("未找到 Codex CLI，请先安装或将其加入 PATH。");
}

export function findAgy() {
  const fromPath = which("agy");
  if (fromPath) return fromPath;

  const extra = IS_WIN
    ? [
        process.env.LOCALAPPDATA && path.join(process.env.LOCALAPPDATA, "agy", "bin", "agy.exe"),
        path.join(os.homedir(), ".local", "bin", "agy.exe"),
      ]
    : IS_MAC
      ? [
          path.join(os.homedir(), ".local/bin/agy"),
          "/opt/homebrew/bin/agy",
          "/usr/local/bin/agy",
          "/Applications/Antigravity.app/Contents/MacOS/agy",
        ]
      : [path.join(os.homedir(), ".local/bin/agy"), "/usr/local/bin/agy"];

  for (const p of extra) {
    if (isFile(p)) return p;
  }
  throw new Error("未找到 agy，请先安装 Antigravity CLI 或将其加入 PATH。");
}

export function findOpencode() {
  const fromPath = which("opencode");
  if (fromPath) return fromPath;

  const extra = IS_WIN
    ? [
        process.env.LOCALAPPDATA && path.join(process.env.LOCALAPPDATA, "opencode", "opencode.exe"),
        path.join(os.homedir(), ".opencode", "bin", "opencode.exe"),
        path.join(os.homedir(), ".local", "bin", "opencode.exe"),
      ]
    : IS_MAC
      ? [
          "/opt/homebrew/bin/opencode",
          "/usr/local/bin/opencode",
          path.join(os.homedir(), ".opencode/bin/opencode"),
          path.join(os.homedir(), ".local/bin/opencode"),
        ]
      : [
          path.join(os.homedir(), ".opencode/bin/opencode"),
          path.join(os.homedir(), ".local/bin/opencode"),
          "/usr/local/bin/opencode",
        ];

  for (const p of extra) {
    if (isFile(p)) return p;
  }
  throw new Error("未找到 opencode，请先安装 OpenCode CLI 或将其加入 PATH。");
}

function runCommand(cmd, args, { stdin = "", cwd, timeoutMs = 45_000, env = process.env } = {}) {
  return new Promise((resolve, reject) => {
    const child = spawn(cmd, args, {
      cwd,
      env,
      stdio: ["pipe", "pipe", "pipe"],
      windowsHide: true,
    });

    let stdout = "";
    let stderr = "";
    let done = false;
    const timer = setTimeout(() => {
      if (done) return;
      done = true;
      child.kill("SIGKILL");
      reject(new Error(`命令超时（${Math.round(timeoutMs / 1000)}s）`));
    }, timeoutMs);

    child.stdout.setEncoding("utf8");
    child.stderr.setEncoding("utf8");
    child.stdout.on("data", (chunk) => {
      if (stdout.length < 1024 * 1024) stdout += chunk;
    });
    child.stderr.on("data", (chunk) => {
      if (stderr.length < 256 * 1024) stderr += chunk;
    });
    child.on("error", (err) => {
      if (done) return;
      done = true;
      clearTimeout(timer);
      reject(err);
    });
    child.on("close", (code) => {
      if (done) return;
      done = true;
      clearTimeout(timer);
      if (code !== 0) {
        reject(new Error(`客户端命令失败（退出码 ${code}），请检查登录状态与模型权限。`));
        return;
      }
      resolve({ stdout: stdout.trim(), stderr: stderr.trim() });
    });

    if (stdin) child.stdin.write(stdin, "utf8");
    child.stdin.end();
  });
}

/**
 * Minimal TOML parser tailored to ~/.codex/config.toml provider extraction.
 * Parses top-level `model_provider` and `[model_providers.<k>]` / `.http_headers` / `.env_http_headers`.
 */
export function parseCodexProviderToml(text) {
  let provider = "openai";
  let section = "";
  const providers = {};

  function parseScalar(raw) {
    const s = raw.trim();
    if (s === "true") return true;
    if (s === "false") return false;
    if (/^-?\d+$/.test(s)) return Number(s);
    if ((s.startsWith('"') && s.endsWith('"')) || (s.startsWith("'") && s.endsWith("'"))) {
      if (s.startsWith('"')) {
        try {
          return JSON.parse(s);
        } catch {
          return s.slice(1, -1);
        }
      }
      return s.slice(1, -1);
    }
    return s;
  }

  for (const rawLine of text.split(/\r?\n/)) {
    const line = rawLine.trim();
    if (!line || line.startsWith("#")) continue;
    const sec = line.match(/^\[([^\]]+)\]$/);
    if (sec) {
      section = sec[1].trim();
      continue;
    }
    const kv = line.match(/^([A-Za-z0-9_."-]+)\s*=\s*(.+)$/);
    if (!kv) continue;
    const key = kv[1].replace(/^["']|["']$/g, "");
    // Strip trailing unquoted comment
    let valPart = kv[2].trim();
    if (!valPart.startsWith('"') && !valPart.startsWith("'")) {
      valPart = valPart.replace(/\s+#.*$/, "").trim();
    }
    const val = parseScalar(valPart);

    if (!section && key === "model_provider" && typeof val === "string") {
      provider = val;
      continue;
    }
    const pm = section.match(/^model_providers\.([A-Za-z0-9_-]+)(?:\.(http_headers|env_http_headers))?$/);
    if (!pm) continue;
    const [, name, sub] = pm;
    providers[name] ||= { fields: {}, http_headers: {}, env_http_headers: {} };
    if (sub) {
      providers[name][sub][key] = String(val);
    } else {
      providers[name].fields[key] = val;
    }
  }

  return { provider, config: providers[provider] || null };
}

/**
 * Open a scoped JSON-RPC session against `codex app-server`.
 */
export async function withCodexRpc(fn, { timeoutMs = 45_000, codexBin } = {}) {
  const dir = dataDir();
  fs.mkdirSync(dir, { recursive: true, mode: 0o700 });
  const exe = codexBin || findCodex();

  const proc = spawn(exe, ["app-server"], {
    cwd: dir,
    stdio: ["pipe", "pipe", "ignore"],
    windowsHide: true,
  });

  const rl = readline.createInterface({ input: proc.stdout });
  let nextId = 1;
  const pending = new Map();
  let closed = false;

  const failAll = (err) => {
    for (const { reject } of pending.values()) reject(err);
    pending.clear();
  };

  rl.on("line", (line) => {
    let msg;
    try {
      msg = JSON.parse(line);
    } catch {
      return; // tolerate non-JSON noise on stdout
    }
    if (msg && msg.id != null && !("method" in msg) && pending.has(msg.id)) {
      const { resolve, reject } = pending.get(msg.id);
      pending.delete(msg.id);
      if (msg.error) reject(new Error(msg.error.message || "Codex RPC error"));
      else resolve(msg.result);
    }
  });

  proc.on("error", (err) => failAll(err));
  proc.on("close", () => {
    closed = true;
    failAll(new Error("Codex app-server 已关闭"));
  });

  const timer = setTimeout(() => {
    proc.kill("SIGKILL");
    failAll(new Error("Codex app-server 响应超时"));
  }, timeoutMs);

  const rpc = (method, params = {}, notify = false) =>
    new Promise((resolve, reject) => {
      if (closed) return reject(new Error("Codex app-server 已关闭"));
      const msg = { method, params };
      if (!notify) {
        msg.id = nextId++;
        pending.set(msg.id, { resolve, reject });
      }
      proc.stdin.write(JSON.stringify(msg) + "\n");
      if (notify) resolve();
    });

  try {
    await rpc("initialize", {
      clientInfo: { name: "agent_session_namer", version: VERSION },
      capabilities: { experimentalApi: true },
    });
    await rpc("initialized", {}, true);
    return await fn(rpc);
  } finally {
    clearTimeout(timer);
    rl.close();
    try {
      proc.stdin.end();
    } catch {
      // ignore
    }
    if (!closed) {
      await new Promise((r) => {
        const killTimer = setTimeout(() => {
          try {
            proc.kill("SIGKILL");
          } catch {
            // ignore
          }
          r();
        }, 1500);
        proc.once("close", () => {
          clearTimeout(killTimer);
          r();
        });
      });
    }
  }
}

function tomlValue(val) {
  if (typeof val === "boolean" || typeof val === "number") return String(val);
  return JSON.stringify(String(val));
}

export function needsTempCodexHome(parsed) {
  return Boolean(
    parsed &&
      parsed.provider !== "openai" &&
      parsed.config &&
      (Object.keys(parsed.config.http_headers || {}).length > 0 ||
        Object.keys(parsed.config.env_http_headers || {}).length > 0 ||
        Boolean(parsed.config.fields?.experimental_bearer_token))
  );
}

export function buildAgyPrintArgs(c, instructions, payload) {
  return [
    "--model",
    c.model,
    "--mode",
    "plan",
    "--sandbox",
    "--disable-slash-commands",
    "--print-timeout",
    "40s",
    `--print=${instructions}\n${payload}`,
  ];
}

export async function runCodexExec(c, instructions, payload) {
  const exe = findCodex();
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "namer-codex-"));
  try {
    const instFile = path.join(tmp, "instructions.txt");
    fs.writeFileSync(instFile, instructions, { encoding: "utf8", mode: 0o600 });

    const cfgFile = path.join(codexHome(), "config.toml");
    const parsed = isFile(cfgFile)
      ? parseCodexProviderToml(fs.readFileSync(cfgFile, "utf8").replace(/^\uFEFF/, ""))
      : { provider: "openai", config: null };

    const env = { ...process.env, ASN_GENERATING: "1", NO_COLOR: "1" };
    const args = [
      "exec",
      "--ephemeral",
      "--skip-git-repo-check",
      "--disable",
      "hooks",
      "-s",
      "read-only",
      "-m",
      c.model,
    ];

    if (needsTempCodexHome(parsed)) {
      if (!/^[\w-]+$/.test(parsed.provider)) throw new Error("无效的 Codex provider");
      // Keep provider secrets (http_headers / experimental_bearer_token) in a 0600 temp CODEX_HOME
      // instead of exposing them via CLI -c flags.
      const homeTmp = path.join(tmp, "codex-home");
      fs.mkdirSync(homeTmp, { mode: 0o700 });
      const lines = [
        `model_provider = ${tomlValue(parsed.provider)}`,
        `project_doc_max_bytes = 0`,
        `model_reasoning_effort = ${tomlValue(c.effort)}`,
        `model_instructions_file = ${tomlValue(instFile.replace(/\\/g, "/"))}`,
        "",
        `[model_providers.${parsed.provider}]`,
      ];
      for (const key of [
        "name",
        "base_url",
        "wire_api",
        "requires_openai_auth",
        "supports_websockets",
        "env_key",
        "experimental_bearer_token",
      ]) {
        if (key in parsed.config.fields) {
          lines.push(`${key} = ${tomlValue(parsed.config.fields[key])}`);
        }
      }
      if (Object.keys(parsed.config.http_headers).length) {
        lines.push("", `[model_providers.${parsed.provider}.http_headers]`);
        for (const [hk, hv] of Object.entries(parsed.config.http_headers)) {
          lines.push(`${JSON.stringify(hk)} = ${tomlValue(hv)}`);
        }
      }
      if (Object.keys(parsed.config.env_http_headers).length) {
        lines.push("", `[model_providers.${parsed.provider}.env_http_headers]`);
        for (const [hk, hv] of Object.entries(parsed.config.env_http_headers)) {
          lines.push(`${JSON.stringify(hk)} = ${tomlValue(hv)}`);
        }
      }
      fs.writeFileSync(path.join(homeTmp, "config.toml"), lines.join("\n") + "\n", {
        encoding: "utf8",
        mode: 0o600,
      });
      const authSrc = path.join(codexHome(), "auth.json");
      if (isFile(authSrc)) {
        try {
          fs.symlinkSync(authSrc, path.join(homeTmp, "auth.json"));
        } catch {
          fs.copyFileSync(authSrc, path.join(homeTmp, "auth.json"));
        }
      }
      env.CODEX_HOME = homeTmp;
    } else {
      args.push("--ignore-user-config");
      const opts = {
        project_doc_max_bytes: 0,
        model_reasoning_effort: c.effort,
        model_instructions_file: instFile.replace(/\\/g, "/"),
      };
      if (parsed.provider !== "openai" && parsed.config) {
        if (!/^[\w-]+$/.test(parsed.provider)) throw new Error("无效的 Codex provider");
        opts.model_provider = parsed.provider;
        for (const key of [
          "name",
          "base_url",
          "wire_api",
          "requires_openai_auth",
          "supports_websockets",
          "env_key",
        ]) {
          if (key in parsed.config.fields) {
            opts[`model_providers.${parsed.provider}.${key}`] = parsed.config.fields[key];
          }
        }
      }
      for (const [k, v] of Object.entries(opts)) {
        args.push("-c", `${k}=${JSON.stringify(v)}`);
      }
    }

    args.push("-");
    const { stdout } = await runCommand(exe, args, {
      stdin: payload,
      cwd: tmp,
      timeoutMs: 50_000,
      env,
    });
    return stdout;
  } finally {
    fs.rmSync(tmp, { recursive: true, force: true });
  }
}

export async function runAgyPrint(c, instructions, payload) {
  const exe = findAgy();
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "namer-agy-"));
  try {
    const { stdout } = await runCommand(exe, buildAgyPrintArgs(c, instructions, payload), {
      cwd: tmp,
      timeoutMs: 48_000,
      env: { ...process.env, ASN_GENERATING: "1", NO_COLOR: "1" },
    });
    return stdout;
  } finally {
    fs.rmSync(tmp, { recursive: true, force: true });
  }
}

export function parseOpencodeNdjson(output) {
  const texts = [];
  let sawJson = false;
  for (const rawLine of String(output || "").split(/\r?\n/)) {
    const line = rawLine.trim();
    if (!line) continue;
    try {
      const msg = JSON.parse(line);
      sawJson = true;
      if (msg?.type === "text" && typeof msg.part?.text === "string") {
        texts.push(msg.part.text);
      }
    } catch {
      // ignore non-JSON lines when NDJSON is present
    }
  }
  if (sawJson) return texts.join("").trim();
  return String(output || "")
    .split(/\r?\n/)
    .map((l) => l.trim())
    .filter((l) => l && !l.startsWith(">"))
    .join("\n")
    .trim();
}

export async function runOpencodeRun(c, instructions, payload) {
  const exe = findOpencode();
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "namer-opencode-"));
  try {
    const { stdout } = await runCommand(
      exe,
      ["run", "--archived", "--format", "json", "--model", c.model, `${instructions}\n${payload}`],
      {
        cwd: tmp,
        timeoutMs: 48_000,
        env: { ...process.env, ASN_GENERATING: "1", NO_COLOR: "1" },
      }
    );
    return parseOpencodeNdjson(stdout);
  } finally {
    fs.rmSync(tmp, { recursive: true, force: true });
  }
}

export async function runClientGenerator(app, c, instructions, payload) {
  if (app === "codex") return runCodexExec(c, instructions, payload);
  if (app === "antigravity") return runAgyPrint(c, instructions, payload);
  if (app === "opencode") return runOpencodeRun(c, instructions, payload);
  throw new Error("不支持的客户端");
}

function addModelRow(rows, id, label) {
  if (typeof id !== "string" || !MODEL_RE.test(id)) return;
  const name = typeof label === "string" && LABEL_RE.test(label) ? label : id;
  rows.set(id, { id, name });
}

export async function listModels(app) {
  const rows = new Map();
  let source = "";

  if (app === "codex") {
    await withCodexRpc(async (rpc) => {
      let cursor = null;
      for (let i = 0; i < 5; i++) {
        const params = { limit: 100, includeHidden: false };
        if (cursor) params.cursor = cursor;
        const page = await rpc("model/list", params);
        for (const m of page.data || []) {
          if (!m.hidden) addModelRow(rows, m.id, m.displayName);
        }
        cursor = page.nextCursor;
        if (!cursor) break;
      }
    });
    source = "Codex · model/list";
  } else if (app === "antigravity") {
    const exe = findAgy();
    const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "namer-agy-"));
    try {
      const { stdout, stderr } = await runCommand(exe, ["models"], {
        cwd: tmp,
        timeoutMs: 15_000,
        env: { ...process.env, ASN_GENERATING: "1", NO_COLOR: "1" },
      });
      for (const line of `${stdout}\n${stderr}`.split(/\r?\n/)) {
        const idx = line.indexOf("\t");
        if (idx === -1) continue;
        addModelRow(rows, line.slice(0, idx).trim(), line.slice(idx + 1).trim());
      }
    } finally {
      fs.rmSync(tmp, { recursive: true, force: true });
    }
    source = "Antigravity · agy models";
  } else if (app === "opencode") {
    const exe = findOpencode();
    const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "namer-opencode-"));
    try {
      const { stdout } = await runCommand(exe, ["models"], {
        cwd: tmp,
        timeoutMs: 15_000,
        env: { ...process.env, ASN_GENERATING: "1", NO_COLOR: "1" },
      });
      for (const rawLine of stdout.split(/\r?\n/)) {
        const id = rawLine.trim();
        if (!id || id.includes(" ")) continue;
        const shortName = id.includes("/") ? id.slice(id.lastIndexOf("/") + 1) : id;
        addModelRow(rows, id, shortName);
      }
    } finally {
      fs.rmSync(tmp, { recursive: true, force: true });
    }
    source = "OpenCode · opencode models";
  } else {
    throw new Error("未知客户端");
  }

  if (!rows.size) {
    throw new Error("没有读到可选模型，请检查客户端登录状态和版本。");
  }
  return { models: [...rows.values()], source };
}

// --- Antigravity local ConversationService (HTTP+JSON) ---

function parseLocalAddress(addr) {
  if (!addr || typeof addr !== "string") return null;
  let u;
  try {
    u = new URL(addr.includes("://") ? addr : `http://${addr}`);
  } catch {
    return null;
  }
  const host = u.hostname.replace(/^\[|\]$/g, "");
  if (u.protocol !== "http:" || !["127.0.0.1", "localhost", "::1"].includes(host) || !u.port) {
    return null;
  }
  return u.origin;
}

export function getAgyApiConfig(env = process.env) {
  const origin = parseLocalAddress(env.ANTIGRAVITY_LS_ADDRESS);
  const csrf = env.ANTIGRAVITY_CSRF_TOKEN;
  if (!origin || !csrf) return null;
  return { origin, csrf };
}

async function agyConversationRpc(method, body, env = process.env) {
  const api = getAgyApiConfig(env);
  if (!api) throw new Error("未检测到 Antigravity 本地会话接口环境变量。");

  const res = await fetch(`${api.origin}/product.v1.ConversationService/${method}`, {
    method: "POST",
    redirect: "error",
    signal: AbortSignal.timeout(8_000),
    headers: {
      "Content-Type": "application/json",
      "Connect-Protocol-Version": "1",
      "x-antigravity-csrf-token": api.csrf,
    },
    body: JSON.stringify(body),
  });
  if (!res.ok) {
    throw new Error(`Antigravity ConversationService/${method} 返回 HTTP ${res.status}`);
  }
  const json = await res.json();
  return json?.conversation || json;
}

export async function getAgyConversation(conversationId, env = process.env) {
  return agyConversationRpc("GetConversation", { conversationId }, env);
}

export async function updateAgyTitle(conversationId, title, env = process.env) {
  return agyConversationRpc(
    "UpdateConversation",
    { conversationId, annotations: { title } },
    env
  );
}

// --- OpenCode local server API via `opencode api` ---

export async function getOpencodeSession(sessionID, { opencodeBin } = {}) {
  const exe = opencodeBin || findOpencode();
  const { stdout } = await runCommand(
    exe,
    ["api", "session.get", "--param", `sessionID=${sessionID}`],
    {
      timeoutMs: 10_000,
      env: { ...process.env, ASN_GENERATING: "1", NO_COLOR: "1" },
    }
  );
  const parsed = JSON.parse(stdout);
  return parsed?.data ?? parsed;
}

export async function updateOpencodeTitle(sessionID, title, { opencodeBin } = {}) {
  const exe = opencodeBin || findOpencode();
  const { stdout } = await runCommand(
    exe,
    [
      "api",
      "session.update",
      "--param",
      `sessionID=${sessionID}`,
      "--data",
      JSON.stringify({ title }),
    ],
    {
      timeoutMs: 10_000,
      env: { ...process.env, ASN_GENERATING: "1", NO_COLOR: "1" },
    }
  );
  if (!stdout) return { id: sessionID, title };
  try {
    const parsed = JSON.parse(stdout);
    return parsed?.data ?? parsed;
  } catch {
    return { id: sessionID, title };
  }
}

function sanitizeDiagnosticError(err) {
  const msg = clean(err instanceof Error ? err.message : String(err || "")).slice(0, 200);
  if (!msg || isSensitive(msg)) return "客户端检测失败";
  return msg;
}

/**
 * Return a secret-free diagnostic snapshot for Node, Codex, Antigravity, and OpenCode.
 * Never exposes tokens, headers, local API origins, or credentials.
 */
export function diagnoseClients({
  env = process.env,
  findCodexFn = findCodex,
  findAgyFn = findAgy,
  findOpencodeFn = findOpencode,
} = {}) {
  let codex;
  try {
    codex = { ok: true, path: String(findCodexFn()) };
  } catch (err) {
    codex = { ok: false, error: sanitizeDiagnosticError(err) };
  }

  const hasLocalApi = Boolean(getAgyApiConfig(env));
  let antigravity;
  try {
    antigravity = { ok: true, path: String(findAgyFn()), hasLocalApi };
  } catch (err) {
    antigravity = { ok: false, hasLocalApi, error: sanitizeDiagnosticError(err) };
  }

  let opencode;
  try {
    opencode = { ok: true, path: String(findOpencodeFn()) };
  } catch (err) {
    opencode = { ok: false, error: sanitizeDiagnosticError(err) };
  }

  return {
    nodeVersion: process.version,
    platform: process.platform,
    codex,
    antigravity,
    opencode,
  };
}
