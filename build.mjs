/**
 * Generate directly installable plugin folders for all supported hosts.
 * Zero third-party dependencies (Node.js >= 20).
 */

import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import zlib from "node:zlib";

import { VERSION } from "./core.mjs";

const ROOT = path.dirname(fileURLToPath(import.meta.url));
export const PLUGIN_NAME = "agent-session-namer";
export const MARKETPLACE_NAME = "session-namer";
const NAME = PLUGIN_NAME;
const MARKET = MARKETPLACE_NAME;
const TITLE = "会话命名助手";

/**
 * Common macOS directories where Node.js is installed (Homebrew / local) but may
 * be absent from GUI launchd default PATH (`/usr/bin:/bin:/usr/sbin:/sbin`).
 */
export const MACOS_GUI_FALLBACK_DIRS = Object.freeze([
  "/opt/homebrew/bin",
  "/usr/local/bin",
]);

/**
 * Build a portable hook command string safe for both Unix `sh -c` and Windows `cmd /c`.
 * Note: Antigravity's `hooks.json` schema has only a single `command` string (strict protojson;
 * no OS-specific command field) executed via `sh -c` on Unix and `cmd /c` on Windows.
 * Injecting POSIX `PATH=...` or `export` syntax breaks Windows `cmd /c` (`PATH` is a cmd builtin
 * that absorbs the rest of the line), so committed bundles always emit clean `node ...` commands.
 */
export function resolveHookCommand(app, { nodeBin = "node" } = {}) {
  const bin = /\s/.test(nodeBin) ? `"${nodeBin}"` : nodeBin;
  if (app === "antigravity") {
    return `${bin} ./hook.mjs antigravity`;
  }
  if (app === "codex") {
    return `${bin} "\${PLUGIN_ROOT}/hook.mjs" codex`;
  }
  throw new Error(`未知客户端: ${app}`);
}

function crc32(buf) {
  let c = 0xffffffff;
  for (let i = 0; i < buf.length; i++) {
    c ^= buf[i];
    for (let j = 0; j < 8; j++) {
      c = (c >>> 1) ^ (0xedb88320 & -(c & 1));
    }
  }
  return (c ^ 0xffffffff) >>> 0;
}

function pngChunk(type, data) {
  const typeBuf = Buffer.from(type, "ascii");
  const len = Buffer.alloc(4);
  len.writeUInt32BE(data.length, 0);
  const crc = Buffer.alloc(4);
  crc.writeUInt32BE(crc32(Buffer.concat([typeBuf, data])), 0);
  return Buffer.concat([len, typeBuf, data, crc]);
}

function makeBadgePng() {
  const rows = [];
  for (let y = 0; y < 64; y++) {
    const row = Buffer.alloc(1 + 64 * 4);
    for (let x = 0; x < 64; x++) {
      const dx = Math.max(0, 12 - x, x - 51);
      const dy = Math.max(0, 12 - y, y - 51);
      let rgba = [12, 71, 73, 255];
      if (dx * dx + dy * dy > 144) rgba = [0, 0, 0, 0];
      else if ((x >= 14 && x < 50 && y >= 16 && y < 23) || (x >= 14 && x < 42 && y >= 30 && y < 35)) {
        rgba = [245, 255, 255, 255];
      } else if (x >= 14 && x < 31 && y >= 42 && y < 47) {
        rgba = [119, 239, 202, 255];
      }
      const off = 1 + x * 4;
      row[off] = rgba[0];
      row[off + 1] = rgba[1];
      row[off + 2] = rgba[2];
      row[off + 3] = rgba[3];
    }
    rows.push(row);
  }
  const ihdr = Buffer.alloc(13);
  ihdr.writeUInt32BE(64, 0);
  ihdr.writeUInt32BE(64, 4);
  ihdr[8] = 8;
  ihdr[9] = 6;
  return Buffer.concat([
    Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]),
    pngChunk("IHDR", ihdr),
    pngChunk("IDAT", zlib.deflateSync(Buffer.concat(rows))),
    pngChunk("IEND", Buffer.alloc(0)),
  ]);
}

function put(relPath, content) {
  const full = path.join(ROOT, relPath);
  fs.mkdirSync(path.dirname(full), { recursive: true });
  if (Buffer.isBuffer(content)) {
    fs.writeFileSync(full, content);
    return;
  }
  const text = typeof content === "string" ? content : JSON.stringify(content, null, 2);
  fs.writeFileSync(full, text.replace(/\r\n/g, "\n").replace(/\s+$/, "") + "\n", "utf8");
}

function readRoot(name) {
  return fs.readFileSync(path.join(ROOT, name), "utf8");
}

export function build() {
  const icon = makeBadgePng();

  for (const target of ["codex", "antigravity", "opencode", "workbuddy", "zcode", "minimax", "minimax-cli"]) {
    const app = target === "minimax-cli" ? "minimax" : target;
    const base = path.posix.join("plugins", target === "minimax" ? NAME : target);
    const meta = {
      name: NAME,
      version: VERSION,
      description:
        app === "codex"
          ? "自动设置 Codex 会话标题（支持当前模型与后台静默改侧栏）"
          : app === "antigravity"
            ? "自动设置 Antigravity 会话标题（支持当前模型与后台静默改侧栏）"
            : app === "opencode"
              ? "自动设置 OpenCode 会话标题（原生 title 钩子与后台静默改侧栏）"
              : "按自定义规则生成会话标题建议",
    };

    put(
      `${base}/skills/session-title/SKILL.md`,
      readRoot("title-skill.md").replaceAll("__HOST__", app)
    );
    put(
      `${base}/skills/session-settings/SKILL.md`,
      readRoot("settings-skill.md").replaceAll("__HOST__", app)
    );
    put(
      `${base}/skills/session-settings/panel.mjs`,
      readRoot("panel.mjs").replaceAll("__HOST__", app)
    );
    put(`${base}/skills/session-settings/panel.html`, readRoot("panel.html"));

    if (app === "opencode") {
      // Top-level .js entry (OpenCode auto-loader scans .js/.ts) re-exports from subfolder so only 1 plugin loads.
      put(
        `${base}/${NAME}.js`,
        `export { default } from "./${NAME}/opencode-plugin.mjs";`
      );
      for (const file of ["core.mjs", "clients.mjs", "hook.mjs", "opencode-plugin.mjs"]) {
        put(`${base}/${NAME}/${file}`, readRoot(file));
      }
      continue;
    }

    for (const file of ["core.mjs", "clients.mjs", "hook.mjs"]) {
      put(`${base}/${file}`, readRoot(file));
    }

    if (["workbuddy", "minimax", "zcode"].includes(app)) {
      const variable = { minimax: "PLUGIN_ROOT", "minimax-cli": "CLAUDE_PLUGIN_ROOT",
        workbuddy: "CODEBUDDY_PLUGIN_ROOT", zcode: "ZCODE_PLUGIN_ROOT" }[target];
      const entry = "${" + variable + "}/hook.mjs";
      const hook = app === "zcode"
        ? { type: "process", command: "node", args: [entry, app], timeoutMs: 70000 }
        : { type: "command", command: `node "${entry}" ${app}`, timeout: 70 };
      const hooks = { UserPromptSubmit: [{ hooks: [hook] }] };
      if (target !== "minimax-cli") put(`${base}/hooks/hooks.json`, { hooks });
      if (target === "minimax") {
        put(`${base}/icon.png`, icon);
        put(`${base}/.minimax-plugin/plugin.json`, {
          ...meta, schemaVersion: 1, hooks: ["hooks/hooks.json"], displayName: TITLE,
          icon: "icon.png", author: NAME, category: "Productivity",
          exampleQueries: ["给当前对话起个简洁标题"], apps: [], mcpServers: [],
          skills: ["skills/session-title/SKILL.md", "skills/session-settings/SKILL.md"],
        });
        put(".minimax-plugin/marketplace.json", { schemaVersion: 1,
          plugins: [{ name: NAME, path: base, deliveryTargets: ["desktop"] }] });
      } else {
        const kind = { minimax: "claude", workbuddy: "codebuddy", zcode: "zcode" }[app];
        const dir = `.${kind}-plugin`;
        put(`${base}/${dir}/plugin.json`, app === "minimax" ? { ...meta, hooks } : meta);
        put(`${dir}/marketplace.json`, { name: MARKET, owner: { name: NAME },
          plugins: [{ ...meta, source: "./" + base }] });
      }
      continue;
    }
    if (app === "antigravity") {
      put(`${base}/plugin.json`, {
        ...meta,
        displayName: TITLE,
        author: NAME,
        logo: "icon.png",
      });
      put(`${base}/icon.png`, icon);
      put(`${base}/hooks.json`, {
        [NAME]: {
          PreInvocation: [
            {
              type: "command",
              command: resolveHookCommand("antigravity"),
              timeout: 70,
            },
          ],
        },
      });
    } else {
      put(`${base}/hooks/hooks.json`, {
        hooks: {
          UserPromptSubmit: [
            {
              hooks: [
                {
                  type: "command",
                  command: resolveHookCommand("codex"),
                  timeout: 70,
                },
              ],
            },
          ],
        },
      });
      put(`${base}/plugin.json`, {
        ...meta,
        extensions: {
          "com.openai": {
            hooks: "./hooks/hooks.json",
          },
        },
      });
      put(".agents/plugins/marketplace.json", {
        name: MARKET,
        interface: { displayName: TITLE },
        plugins: [
          {
            name: NAME,
            source: { source: "local", path: `./${base}` },
            policy: { installation: "AVAILABLE", authentication: "ON_INSTALL" },
            category: "Productivity",
          },
        ],
      });
    }
  }
}

if (
  process.argv[1] &&
  path.resolve(process.argv[1]) === path.resolve(fileURLToPath(import.meta.url))
) {
  build();
}
