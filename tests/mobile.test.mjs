import { test } from "node:test";
import assert from "node:assert/strict";
import { createServer } from "node:http";
import { execFileSync } from "node:child_process";
import { fileURLToPath } from "node:url";
import {
  readFileSync,
  writeFileSync,
  mkdtempSync,
  rmSync,
  cpSync,
} from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import * as android from "../skills/star-automation-testing/scripts/mobile/android.mjs";

const base = fileURLToPath(
  new URL("../skills/star-automation-testing/", import.meta.url),
);
function sample(target) {
  return JSON.parse(
    readFileSync(join(base, "references/mobile", target + ".md"), "utf8")
      .split("```json")[1]
      .split("```")[0],
  );
}
function lab(t) {
  const d = mkdtempSync(join(tmpdir(), "star-mobile-"));
  t.after(() => rmSync(d, { recursive: true, force: true }));
  return d;
}
for (const target of ["android", "wechat"]) {
  test(target + " isolated planner without other driver or SDK", (t) => {
    const d = lab(t),
      s = sample(target),
      file = join(d, "suite.json");
    for (const f of ["mobile.mjs", "mobile/" + target + ".mjs"])
      cpSync(join(base, "scripts", f), join(d, f));
    const cli = (...args) =>
      execFileSync(
        process.execPath,
        [join(d, "mobile.mjs"), "plan", target, "--suite", file, ...args],
        { stdio: "pipe" },
      );
    writeFileSync(file, JSON.stringify(s));
    assert.deepEqual(JSON.parse(cli("--profile", "smoke")).selected, [
      s.cases[0].id,
    ]);
    assert.throws(() => cli("--profile", "absent"));
    s.cases[0].steps.pop();
    writeFileSync(file, JSON.stringify(s));
    assert.throws(() => cli());
  });
}
test("W3C session, app identity, tap, clear/input, text and cleanup", async (t) => {
  const s = sample("android"),
    commands = [];
  const server = createServer(async (req, res) => {
    let raw = "";
    for await (const piece of req) raw += piece;
    commands.push([req.method, req.url, raw ? JSON.parse(raw) : null]);
    const value =
      req.url === "/session"
        ? { sessionId: "test" }
        : req.url.endsWith("/current_package")
          ? s.package
          : req.url.endsWith("/element")
            ? { "element-6066-11e4-a52e-4f735466cecf": "E" }
            : req.url.endsWith("/displayed")
              ? true
              : req.url.endsWith("/text")
                ? "个人中心"
                : null;
    res.end(JSON.stringify({ value }));
  });
  await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
  const old = process.env.STAR_APPIUM_PORT;
  process.env.STAR_APPIUM_PORT = String(server.address().port);
  t.after(() => {
    server.close();
    if (old) process.env.STAR_APPIUM_PORT = old;
    else delete process.env.STAR_APPIUM_PORT;
  });
  const session = await android.connect(s);
  for (const step of s.cases[0].steps) await session.step(step);
  await session.step({ op: "input", selector: "id:field", value: "QA" });
  await session.close();
  assert.equal(
    commands[0][2].capabilities.alwaysMatch["appium:udid"],
    s.serial,
  );
  assert.ok(commands.some((x) => x[1].endsWith("/click")));
  assert.ok(commands.some((x) => x[1].endsWith("/clear")));
  assert.equal(commands.at(-2)[2].text, "QA");
  assert.equal(commands.at(-1)[0], "DELETE");
});
test("WeChat runner: fail fast, disconnect, no user input in artifacts", async (t) => {
  const d = lab(t),
    suite = sample("wechat"),
    file = join(d, "case.json");
  const { mkdirSync } = await import("node:fs");
  const { createServer } = await import("node:net");
  const { spawn } = await import("node:child_process");
  const server = createServer((s) => s.end());
  await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
  t.after(() => server.close());
  suite.port = server.address().port;
  suite.cases[0].steps.unshift({
    op: "input",
    selector: "#field",
    value: "private-fixture",
  });
  suite.cases.push({ ...suite.cases[0], id: "W02" });
  writeFileSync(file, JSON.stringify(suite));
  const sdk = join(d, "node_modules", "miniprogram-automator");
  mkdirSync(sdk, { recursive: true });
  writeFileSync(
    join(sdk, "index.js"),
    `
 module.exports.connect=async()=>({
   currentPage:async()=>({path:'pages/home/index',$:async()=>({
     input:async()=>{},tap:async()=>{throw Error('private-fixture')}
   })}),
   disconnect:async()=>require('fs').writeFileSync(require('path').join(__dirname,'done'),'ok')
 });`,
  );
  const out = join(d, "report");
  const child = spawn(process.execPath, [
    join(base, "scripts/mobile.mjs"),
    "run",
    "wechat",
    "--suite",
    file,
    "--confirmed",
    "--output",
    out,
  ]);
  const code = await new Promise((resolve) => child.once("exit", resolve));
  assert.equal(code, 1);
  const summary = readFileSync(join(out, "summary.json"), "utf8");
  assert.deepEqual(JSON.parse(summary).tests, {
    total: 2,
    passed: 0,
    failed: 1,
    skipped: 1,
  });
  assert.ok(!summary.includes("private-fixture"));
  assert.match(
    readFileSync(join(out, "junit.xml"), "utf8"),
    /failure message="step 2"/,
  );
  assert.equal(readFileSync(join(sdk, "done"), "utf8"), "ok");
});
