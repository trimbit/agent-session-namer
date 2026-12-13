import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { afterEach, beforeEach, describe, it } from "node:test";
import { fileURLToPath } from "node:url";

import { parseOpencodeNdjson } from "../clients.mjs";
import { cloneDefaults, saveConfig } from "../core.mjs";
import { applyRename, readRecentActivity, statePathFor } from "../hook.mjs";
import { buildOpenCodeTitleSystemPrompt, createOpenCodePlugin } from "../opencode-plugin.mjs";
import { installLocal } from "../scripts/install-local.mjs";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");

describe("OpenCode adapter, native plugin, rename & packaging", () => {
  let tmp;
  const origHome = process.env.ASN_HOME;

  beforeEach(() => {
    tmp = fs.mkdtempSync(path.join(os.tmpdir(), "asn-opencode-test-"));
    process.env.ASN_HOME = tmp;
    saveConfig({
      ...cloneDefaults(),
      aliases: { "agent-session-namer": "会话命名助手", 星河: "星河游记" },
    });
  });

  afterEach(() => {
    if (origHome === undefined) delete process.env.ASN_HOME;
    else process.env.ASN_HOME = origHome;
    fs.rmSync(tmp, { recursive: true, force: true });
  });

  it("parses opencode run --format json NDJSON output cleanly", () => {
    const ndjson = [
      JSON.stringify({ type: "step_start", sessionID: "ses_1" }),
      JSON.stringify({ type: "text", part: { type: "text", text: "agent-session-namer | " } }),
      JSON.stringify({ type: "text", part: { type: "text", text: "适配OpenCode" } }),
      JSON.stringify({ type: "step_finish", reason: "stop" }),
    ].join("\n");
    assert.equal(parseOpencodeNdjson(ndjson), "agent-session-namer | 适配OpenCode");

    // Plain text fallback strips `> build · ...` banner lines
    assert.equal(
      parseOpencodeNdjson("> build · deepseek-v4.1-flash-free\nagent-session-namer | 适配OpenCode"),
      "agent-session-namer | 适配OpenCode"
    );
  });

  it("renames OpenCode sessions, skips subagents, and protects manual edits", async () => {
    const session = { id: "ses_demo_1", title: "New session", parentID: null };
    const updates = [];
    const deps = {
      getOpencodeSession: async () => ({ ...session }),
      updateOpencodeTitle: async (_sid, title) => {
        session.title = title;
        updates.push(title);
      },
    };

    const r1 = await applyRename("opencode", "ses_demo_1", "星河游记-优化路由", { deps });
    assert.equal(r1.status, "applied");
    assert.equal(session.title, "星河游记-优化路由");

    // Manual edit protection
    session.title = "用户手改标题";
    const r2 = await applyRename("opencode", "ses_demo_1", "星河游记-新标题", { deps });
    assert.equal(r2.status, "changed");
    assert.equal(session.title, "用户手改标题");
    assert.deepEqual(updates, ["星河游记-优化路由"]);

    // Subagent session must be skipped
    session.parentID = "ses_parent";
    const r3 = await applyRename("opencode", "ses_demo_1", "星河游记-子代理", { force: true, deps });
    assert.equal(r3.status, "skipped");
    assert.equal(r3.reason, "subagent");
  });

  it("wires OpenCode v2 title/prompt hooks in host mode and local independent mode", async () => {
    const hooks = {};
    let eventHandler = null;
    const session = {
      id: "ses_v2_1",
      title: "",
      parentID: null,
      location: { directory: "/Users/dev/Code/agent-session-namer" },
    };
    const updatedTitles = [];

    const ctx = {
      location: { directory: "/Users/dev/Code/agent-session-namer" },
      session: {
        hook: async (name, fn) => {
          hooks[name] = fn;
        },
        get: async () => ({ data: { ...session } }),
        update: async ({ title }) => {
          session.title = title;
          updatedTitles.push(title);
        },
      },
      event: {
        subscribe: async (fn) => {
          eventHandler = fn;
        },
      },
    };

    const plugin = createOpenCodePlugin();
    await plugin.setup(ctx);
    assert.equal(typeof hooks.title, "function");
    assert.equal(typeof hooks.prompt, "function");

    // 1. Default `host` mode: `prompt` caches text/cwd, `title` mutates `e.system` in-place
    await hooks.prompt({
      sessionID: "ses_v2_1",
      messageID: "msg_1",
      prompt: { text: "优化 OpenCode 插件加载速度" },
    });
    const titleEvent = {
      sessionID: "ses_v2_1",
      system: [{ type: "text", text: "default opencode prompt" }],
      messages: [{ role: "user", content: "优化 OpenCode 插件加载速度" }],
    };
    await hooks.title(titleEvent);
    assert.equal(titleEvent.system.length, 1);
    assert.match(titleEvent.system[0].text, /会话命名助手/);
    assert.match(titleEvent.system[0].text, /\{project\}-\{task\}/);

    // Event telemetry records applied title when OpenCode updates session
    await eventHandler({
      type: "session.updated",
      data: { sessionID: "ses_v2_1", title: "会话命名助手-优化插件加载" },
    });
    const state = JSON.parse(fs.readFileSync(statePathFor("opencode", "ses_v2_1"), "utf8"));
    assert.equal(state.status, "applied");
    assert.equal(state.title, "会话命名助手-优化插件加载");
    assert.equal(readRecentActivity("opencode")[0].title, "会话命名助手-优化插件加载");

    // 2. Independent `local` mode updates sidebar asynchronously via ctx.session.update
    saveConfig({
      ...cloneDefaults(),
      platforms: { opencode: "local" },
      aliases: { 星河: "星河游记" },
    });
    await hooks.prompt({
      sessionID: "ses_v2_2",
      messageID: "msg_2",
      prompt: { text: "《星河游记》重构本地状态管理" },
    });
    // Wait briefly for detached promise inside prompt hook
    await new Promise((r) => setTimeout(r, 80));
    assert.equal(updatedTitles.at(-1), "星河游记-重构本地状态管理");
  });

  it("keeps plugins/opencode bundle in sync and installLocal installs into isolated homeDir", () => {
    const dir = path.join(ROOT, "plugins", "opencode");
    const lib = path.join(dir, "agent-session-namer");
    for (const file of ["core.mjs", "clients.mjs", "hook.mjs", "opencode-plugin.mjs"]) {
      assert.deepEqual(
        fs.readFileSync(path.join(lib, file)),
        fs.readFileSync(path.join(ROOT, file)),
        `drift detected in plugins/opencode/agent-session-namer/${file}`
      );
    }
    assert.match(
      fs.readFileSync(path.join(dir, "agent-session-namer.js"), "utf8"),
      /\.\/agent-session-namer\/opencode-plugin\.mjs/
    );

    const fakeHome = fs.mkdtempSync(path.join(os.tmpdir(), "asn-oc-home-"));
    try {
      const res = installLocal({
        buildFn: () => {},
        findOpencodeFn: () => "/opt/homebrew/bin/opencode",
        targets: ["opencode"],
        homeDir: fakeHome,
      });
      assert.equal(res.ok, true);
      assert.equal(res.results.opencode.status, "installed");
      assert.equal(
        fs.existsSync(path.join(fakeHome, ".config/opencode/plugins/agent-session-namer.js")),
        true
      );
      assert.equal(
        fs.existsSync(path.join(fakeHome, ".config/opencode/skills/session-settings/panel.mjs")),
        true
      );
    } finally {
      fs.rmSync(fakeHome, { recursive: true, force: true });
    }
  });

  it("builds concise OpenCode title prompt with folder hint", () => {
    const prompt = buildOpenCodeTitleSystemPrompt(
      cloneDefaults(),
      "修复登录态刷新",
      "/Users/dev/Code/demo-app"
    );
    assert.match(prompt, /demo-app/);
    assert.match(prompt, /\{project\}-\{task\}/);
  });
});
