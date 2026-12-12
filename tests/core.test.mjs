import assert from "node:assert/strict";
import fs from "node:fs";
import http from "node:http";
import os from "node:os";
import path from "node:path";
import { afterEach, beforeEach, describe, it } from "node:test";

import { parseCodexProviderToml } from "../clients.mjs";
import {
  DEFAULT,
  cloneDefaults,
  effective,
  extractFolderHint,
  generate,
  isGreeting,
  isSensitive,
  loadConfig,
  migrate,
  parseModelOutput,
  saveConfig,
  validate,
} from "../core.mjs";

describe("core config, migration & title parsing", () => {
  let tmp;
  const origHome = process.env.ASN_HOME;

  beforeEach(() => {
    tmp = fs.mkdtempSync(path.join(os.tmpdir(), "asn-core-test-"));
    process.env.ASN_HOME = tmp;
  });

  afterEach(() => {
    if (origHome === undefined) delete process.env.ASN_HOME;
    else process.env.ASN_HOME = origHome;
    fs.rmSync(tmp, { recursive: true, force: true });
  });

  it("migrates legacy 2.x settings cleanly", () => {
    const legacy = {
      engine: "codex",
      platforms: { codex: "codex", antigravity: "native", zcode: "local" },
      disabled: ["workbuddy", "antigravity"],
      overrides: {
        codex: { limit: 12 },
        zcode: { limit: 10 },
      },
    };
    const m = validate(migrate(legacy));
    assert.equal(m.engine, "client");
    assert.deepEqual(m.platforms, { codex: "client", antigravity: "client" });
    assert.deepEqual(m.disabled, ["antigravity"]);
    assert.deepEqual(m.overrides, { codex: { limit: 12 } });
    assert.equal(effective(m, "antigravity").engine, "client");
  });

  it("rejects unsafe config values", () => {
    const base = cloneDefaults();
    for (const [k, v] of [
      ["endpoint", "http://example.com/v1"],
      ["endpoint", "https://user:pass@example.com/v1"],
      ["template", "{task.__class__}"],
      ["template", "{project}"],
      ["model", "--help"],
      ["limit", -2],
      ["key_env", "BAD-KEY"],
    ]) {
      assert.throws(() => validate({ ...base, [k]: v }), /./, `expected throw for ${k}=${v}`);
    }
  });

  it("saves and reloads settings atomically", () => {
    const cfg = { ...cloneDefaults(), limit: 14, aliases: { "muse-go": "Muse后台" } };
    saveConfig(cfg);
    const loaded = loadConfig();
    assert.equal(loaded.limit, 14);
    assert.equal(loaded.aliases["muse-go"], "Muse后台");
  });

  it("filters greetings and sensitive secrets", () => {
    assert.equal(isGreeting("你好"), true);
    assert.equal(isGreeting("ok!"), true);
    assert.equal(isGreeting("修复登录态刷新"), false);
    assert.equal(isSensitive("debug token=abcd1234"), true);
    assert.equal(isSensitive("sk-1234567890abcdef"), true);
    assert.equal(isSensitive("重构认证中间件"), false);
  });

  it("preserves hyphenated repo names and falls back on generic subdirectories", () => {
    assert.equal(extractFolderHint("/Users/dev/Code/agent-session-namer"), "agent-session-namer");
    assert.equal(extractFolderHint("/Users/dev/Code/my-cool-web-app"), "my-cool-web-app");
    assert.equal(extractFolderHint("/Users/dev/Code/muse-go/server"), "muse-go");
    assert.equal(extractFolderHint("/Users/dev/Documents/2026-12-13"), "");
    assert.equal(extractFolderHint("/Users/dev/new-chat"), "");
  });

  it("parses pipe-delimited and hyphenated project names accurately", () => {
    assert.deepEqual(parseModelOutput("agent-session-namer | 迁移为纯JS", ""), {
      project: "agent-session-namer",
      task: "迁移为纯JS",
    });
    assert.deepEqual(parseModelOutput("`标题：muse-go | 修复重连`", ""), {
      project: "muse-go",
      task: "修复重连",
    });
    // Fallback when model uses hyphen instead of pipe
    assert.deepEqual(parseModelOutput("agent-session-namer-迁移为纯JS", ""), {
      project: "agent-session-namer",
      task: "迁移为纯JS",
    });
    assert.equal(parseModelOutput("WAIT", ""), null);
    assert.equal(parseModelOutput("wait.", ""), null);
  });

  it("generates local and OpenAI-compatible API titles", async () => {
    const localCfg = {
      ...DEFAULT,
      engine: "local",
      aliases: { tour: "旅行手记" },
      limit: 12,
    };
    assert.equal(
      await generate(localCfg, "codex", "请给《旅行手记》优化地图"),
      "旅行手记-优化地图"
    );
    assert.equal(
      await generate(localCfg, "antigravity", "启动预览", "/tmp/tour"),
      "旅行手记-启动预览"
    );
    assert.equal(
      await generate(localCfg, "antigravity", "修复构建", "/Users/me/agent-session-namer"),
      "agent-session-namer-修复构建"
    );
    assert.equal(await generate(localCfg, "codex", "你好"), "");
    assert.equal(await generate(localCfg, "codex", "调试 password=secret"), "");

    // Loopback OpenAI-compatible mock server
    let received = null;
    const server = http.createServer((req, res) => {
      const chunks = [];
      req.on("data", (c) => chunks.push(c));
      req.on("end", () => {
        received = JSON.parse(Buffer.concat(chunks).toString("utf8"));
        res.writeHead(200, { "Content-Type": "application/json" });
        res.end(
          JSON.stringify({
            choices: [{ message: { content: "agent-session-namer | 双端JS重构" } }],
          })
        );
      });
    });
    await new Promise((r) => server.listen(0, "127.0.0.1", r));
    try {
      const { port } = server.address();
      const apiCfg = {
        ...cloneDefaults(),
        engine: "api",
        model: "qwen-flash",
        template: "{project}-{task}",
        endpoint: `http://127.0.0.1:${port}/v1`,
      };
      const title = await generate(apiCfg, "antigravity", "把项目重构为JS并适配Mac和Win");
      assert.equal(title, "agent-session-namer-双端JS重构");
      assert.equal(received.model, "qwen-flash");
    } finally {
      server.close();
    }
  });

  it("parses Codex config.toml custom provider including http_headers", () => {
    const toml = `
model_provider = "magpie"

[model_providers.magpie]
name = "Magpie Proxy"
base_url = "https://proxy.example/v1"
wire_api = "responses"
requires_openai_auth = false

[model_providers.magpie.http_headers]
"x-api-key" = "demo-secret"
`;
    const parsed = parseCodexProviderToml(toml);
    assert.equal(parsed.provider, "magpie");
    assert.equal(parsed.config.fields.base_url, "https://proxy.example/v1");
    assert.equal(parsed.config.fields.requires_openai_auth, false);
    assert.equal(parsed.config.http_headers["x-api-key"], "demo-secret");
  });
});
