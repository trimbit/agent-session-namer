import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { test } from "node:test";
import { listModels, runClientGenerator } from "../clients.mjs";

test("MiniMax, WorkBuddy and ZCode honor provider, selection, input and recursion guard", async () => {
  const home = fs.mkdtempSync(path.join(os.tmpdir(), "asn 模型 "));
  const local = path.join(home, "Local");
  const env = { HOME: home, USERPROFILE: home, LOCALAPPDATA: local };
  const before = { ...process.env };
  Object.assign(process.env, env);
  const write = (name, data) => {
    const file = path.join(home, name);
    fs.mkdirSync(path.dirname(file), { recursive: true });
    fs.writeFileSync(file, typeof data === "string" ? data : JSON.stringify(data));
  };
  try {
    assert.equal(os.homedir(), home);
    const cli = `
      const args = process.argv.slice(2);
      if (process.env.ASN_GENERATING !== "1") process.exit(2);
      if (args[0] === "provider") console.log(JSON.stringify({ providers: [
        { providerId: "minimax_oauth", active: true, models: ["mini"] },
        { providerId: "disabled", enabled: false, models: ["ignore"] }
      ] }));
      else if (args[0] === "--help") console.log("--model <model> supported: (work, demo)");
      else {
        let text = "";
        process.stdin.setEncoding("utf8");
        process.stdin.on("data", part => text += part);
        process.stdin.on("end", () => console.log(JSON.stringify({ args, text })));
      }
    `;
    write(".minimax-code/current", "1.0");
    write(".minimax-code/releases/1.0/node_modules/@minimax-ai/code/cli.js", cli);
    write(".minimax/config.yaml", "provider:\n  minimax:\n    models:\n      desk:\nother:\n  ignore:\n");
    write("Local/Programs/WorkBuddyAI/versions/a/resources/app.asar.unpacked/cli/dist/codebuddy-lite-wb.mjs", cli);
    write(".zcode/v2/provider_config.json", { config: {
      providerConfigRules: { providerRules: [{ providerId: "test", config: { builtinModelIds: ["z", "off"] } }] },
      modelConfigRules: { providerModelRules: [{ providerId: "test", modelId: "off", config: { enabled: false } }] },
    } });
    write("Local/Programs/ZCode/resources/glm/zcode.cjs", `
      require("node:readline").createInterface({ input: process.stdin }).on("line", line => {
        const { id, method, params } = JSON.parse(line);
        if (method !== "workspace/generateText" || process.env.ASN_GENERATING !== "1") process.exit(3);
        const selection = { providerId: "test", modelId: "z" };
        console.log(JSON.stringify({ id, result: { selection, text: params.prompt } }));
      });
    `);
    const ids = async app => (await listModels(app)).models.map(m => m.id);
    assert.deepEqual(await ids("minimax"), ["minimax_oauth/mini", "minimax_oauth/desk"]);
    assert.deepEqual(await ids("workbuddy"), ["work", "demo"]);
    assert.deepEqual(await ids("zcode"), ["test/z"]);
    for (const [app, model] of [["minimax", "minimax_oauth/desk"], ["workbuddy", "work"]]) {
      const input = "地图 $(example) & '标题'";
      const { args, text } = JSON.parse(await runClientGenerator(app, { model }, "独立规则", input));
      assert.equal(args[args.indexOf("--model") + 1], model);
      assert.equal(args[args.indexOf("--system-prompt") + 1], "独立规则");
      assert.equal(text, input);
    }
    assert.equal(await runClientGenerator("zcode", { model: "test/z" }, "规则", "任务"), "规则\n任务");
    await assert.rejects(runClientGenerator("zcode", { model: "test/other" }, "", ""), /未返回所选模型/);
  } finally {
    for (const k of Object.keys(env)) {
      if (before[k] === undefined) delete process.env[k];
      else process.env[k] = before[k];
    }
    fs.rmSync(home, { recursive: true, force: true });
  }
});
