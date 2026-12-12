import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { afterEach, beforeEach, describe, it } from "node:test";
import { fileURLToPath } from "node:url";

import { cloneDefaults, loadConfig, saveConfig } from "../core.mjs";
import { applyRename, handleHook, statePathFor } from "../hook.mjs";
import { createPanelServer } from "../panel.mjs";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");

describe("hooks, sidebar rename, panel security & build sync", () => {
  let tmp;
  const origHome = process.env.ASN_HOME;

  beforeEach(() => {
    tmp = fs.mkdtempSync(path.join(os.tmpdir(), "asn-hook-test-"));
    process.env.ASN_HOME = tmp;
    saveConfig({
      ...cloneDefaults(),
      aliases: { 星河: "星河游记" },
      overrides: { codex: { extra: "codex-only-rule" } },
    });
  });

  afterEach(() => {
    if (origHome === undefined) delete process.env.ASN_HOME;
    else process.env.ASN_HOME = origHome;
    fs.rmSync(tmp, { recursive: true, force: true });
  });

  it("host mode injects safe rename command without leaking raw prompt", async () => {
    const codexSid = "11111111-2222-4333-8444-555555555555";
    const codexReply = await handleHook("codex", {
      session_id: codexSid,
      prompt: "星河改进地图拖动功能",
      turn_id: "t1",
    });
    const codexCtx = codexReply.hookSpecificOutput.additionalContext;
    assert.match(codexCtx, /星河游记/);
    assert.match(codexCtx, /codex-only-rule/);
    assert.match(codexCtx, /rename codex/);
    assert.match(codexCtx, /沙箱外/);
    assert.match(codexCtx, /require_escalated/);
    assert.match(codexCtx, new RegExp(codexSid));
    assert.doesNotMatch(codexCtx, /改进地图拖动功能/);
    // Second trigger skipped in `once` mode
    assert.deepEqual(
      await handleHook("codex", { session_id: codexSid, prompt: "星河再改一次", turn_id: "t2" }),
      {}
    );

    const agyReply = await handleHook("antigravity", {
      conversationId: "conv-abc-123",
      lastUserInput: "星河改进地图拖动功能",
      invocationNum: 0,
      initialNumSteps: 0,
    });
    const agyCtx = agyReply.injectSteps[0].systemMessage.systemMessage;
    assert.match(agyCtx, /星河游记/);
    assert.match(agyCtx, /rename antigravity/);
    assert.doesNotMatch(agyCtx, /codex-only-rule/);
    assert.doesNotMatch(agyCtx, /改进地图拖动功能/);
  });

  it("gates Antigravity PreInvocation strictly on invocationNum === 0", async () => {
    saveConfig({ ...cloneDefaults(), frequency: "dynamic" });
    const baseEvent = {
      conversationId: "conv-gate-1",
      lastUserInput: "优化首页加载性能",
      initialNumSteps: 0,
    };
    const r0 = await handleHook("antigravity", { ...baseEvent, invocationNum: 0 });
    assert.ok(r0.injectSteps?.length === 1);
    // invocationNum === 1 (tool follow-up inside same turn) MUST be skipped
    assert.deepEqual(await handleHook("antigravity", { ...baseEvent, invocationNum: 1 }), {});
    // duplicate invocationNum === 0 on same step+prompt MUST be skipped
    assert.deepEqual(await handleHook("antigravity", { ...baseEvent, invocationNum: 0 }), {});
    // next turn (new initialNumSteps) triggers again in dynamic mode
    const rNext = await handleHook("antigravity", {
      ...baseEvent,
      lastUserInput: "补充缓存测试",
      invocationNum: 0,
      initialNumSteps: 6,
    });
    assert.ok(rNext.injectSteps?.length === 1);
  });

  it("renames Antigravity sidebar via ConversationService and protects manual edits", async () => {
    const conv = {
      id: "conv-live-1",
      metadata: { parentConversationId: "" },
      annotations: { title: "Auto English Title" },
    };
    const updates = [];
    const deps = {
      hasAgyApi: () => true,
      getAgyConversation: async () => structuredClone(conv),
      updateAgyTitle: async (_id, title) => {
        conv.annotations.title = title;
        updates.push(title);
      },
    };

    // First rename overwrites Antigravity's auto-generated title
    const res1 = await applyRename("antigravity", "conv-live-1", "星河游记-优化地图", { deps });
    assert.equal(res1.status, "applied");
    assert.equal(conv.annotations.title, "星河游记-优化地图");

    // Simulate manual user edit in sidebar
    conv.annotations.title = "我手动改的标题";
    const res2 = await applyRename("antigravity", "conv-live-1", "星河游记-新标题", { deps });
    assert.equal(res2.status, "changed");
    assert.equal(conv.annotations.title, "我手动改的标题");
    assert.deepEqual(updates, ["星河游记-优化地图"]);

    // Subagent conversation must be skipped
    conv.metadata.parentConversationId = "parent-1";
    const res3 = await applyRename("antigravity", "conv-live-1", "星河游记-子任务", {
      force: true,
      deps,
    });
    assert.equal(res3.status, "skipped");
    assert.equal(res3.reason, "subagent");
  });

  it("renames Codex thread via RPC and protects manual/concurrent edits", async () => {
    const sid = "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee";
    const thread = { createdAt: 9999999999, name: "initial" };
    const renamed = [];
    const withCodexRpc = async (fn) =>
      fn(async (method, params) => {
        if (method === "thread/read") return { thread: { ...thread } };
        if (method === "thread/name/set") {
          thread.name = params.name;
          renamed.push(params.name);
          return {};
        }
        throw new Error("unexpected " + method);
      });

    saveConfig({ ...cloneDefaults(), engine: "local", frequency: "dynamic" });
    await handleHook(
      "codex",
      { session_id: sid, prompt: "《星河游记》调整样式", turn_id: "a" },
      { withCodexRpc, waitBackoffMs: [0] }
    );
    assert.equal(thread.name, "星河游记-调整样式");

    // Duplicate turn ignored
    await handleHook(
      "codex",
      { session_id: sid, prompt: "《星河游记》调整样式", turn_id: "a" },
      { withCodexRpc, waitBackoffMs: [0] }
    );
    assert.equal(renamed.length, 1);

    // Manual edit detected on next turn
    thread.name = "用户手动标题";
    await handleHook(
      "codex",
      { session_id: sid, prompt: "《星河游记》调整配色", turn_id: "b" },
      { withCodexRpc, waitBackoffMs: [0] }
    );
    assert.equal(thread.name, "用户手动标题");
    assert.equal(JSON.parse(fs.readFileSync(statePathFor("codex", sid), "utf8")).status, "changed");
  });

  it("enforces panel origin/token security, optimistic lock, backup restore & model errors", async () => {
    const panel = createPanelServer({
      listModels: async (app) => {
        if (app === "codex") return { models: [{ id: "gpt-mini", name: "GPT Mini" }], source: "mock" };
        throw new Error("未找到 agy，请先安装 Antigravity CLI");
      },
    });
    const { origin, token } = await panel.start();
    const post = async (endpoint, body, headers = {}) => {
      const res = await fetch(`${origin}${endpoint}`, {
        method: "POST",
        headers: {
          Origin: origin,
          "X-ASN": token,
          "Content-Type": "application/json",
          ...headers,
        },
        body: JSON.stringify(body),
      });
      return { status: res.status, data: await res.json() };
    };

    try {
      assert.equal((await post("/load", {}, { Origin: "https://evil.invalid" })).status, 403);
      assert.equal((await post("/load", {}, { "X-ASN": "wrong" })).status, 403);

      const load1 = await post("/load", {});
      assert.equal(load1.status, 200);
      assert.equal(load1.data.hasPrevious, false);

      // Save & conflict check
      const next = structuredClone(load1.data.settings);
      next.limit = 15;
      const saved = await post("/save", { settings: next, revision: load1.data.revision });
      assert.equal(saved.status, 200);
      assert.equal(saved.data.hasPrevious, true);
      assert.equal(loadConfig().limit, 15);
      // Stale revision rejected
      const stale = await post("/save", { settings: next, revision: load1.data.revision });
      assert.equal(stale.status, 409);

      // Restore previous backup
      const restored = await post("/restore", { revision: saved.data.revision });
      assert.equal(restored.status, 200);
      assert.equal(loadConfig().limit, 18);

      // Model discovery returns readable error instead of swallowing it
      const okModels = await post("/models", { app: "codex" });
      assert.equal(okModels.status, 200);
      assert.equal(okModels.data.models[0].id, "gpt-mini");

      const failModels = await post("/models", { app: "antigravity" });
      assert.equal(failModels.status, 422);
      assert.match(failModels.data.error, /未找到 agy/);
    } finally {
      panel.close();
    }
  });

  it("keeps packaged plugin bundles in sync and executable", () => {
    for (const app of ["codex", "antigravity"]) {
      const dir = path.join(ROOT, "plugins", app);
      for (const file of ["core.mjs", "clients.mjs", "hook.mjs"]) {
        assert.deepEqual(
          fs.readFileSync(path.join(dir, file)),
          fs.readFileSync(path.join(ROOT, file)),
          `drift detected in plugins/${app}/${file}`
        );
      }
      assert.doesNotMatch(
        fs.readFileSync(path.join(dir, "skills/session-title/SKILL.md"), "utf8"),
        /__HOST__/
      );
      assert.doesNotMatch(
        fs.readFileSync(path.join(dir, "skills/session-settings/panel.mjs"), "utf8"),
        /__HOST__/
      );

      const ev =
        app === "antigravity"
          ? { conversationId: "pkg-conv-1", lastUserInput: "星河重构架构", invocationNum: 0 }
          : { session_id: "11111111-2222-4333-8444-555555555555", prompt: "星河重构架构" };
      const out = execFileSync(process.execPath, [path.join(dir, "hook.mjs"), app], {
        input: JSON.stringify(ev),
        env: { ...process.env, ASN_HOME: tmp, ASN_GENERATING: "" },
        encoding: "utf8",
        timeout: 8000,
      });
      assert.match(out, /星河游记/);
    }
  });
});
