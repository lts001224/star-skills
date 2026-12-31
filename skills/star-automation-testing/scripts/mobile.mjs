import { readFileSync, writeFileSync, mkdirSync } from "node:fs";
import { resolve } from "node:path";
import { randomUUID } from "node:crypto";
import { parseArgs } from "node:util";

const {
  values: v,
  positionals: [action, target, ...rest],
} = parseArgs({
  allowPositionals: true,
  options: {
    suite: { type: "string" },
    output: { type: "string" },
    profile: { type: "string" },
    confirmed: { type: "boolean" },
  },
});
function check(ok, reason) {
  if (!ok) throw Error(reason);
}
function bounded(task, ms = 60000) {
  let timer;
  return Promise.race([
    task,
    new Promise((_, reject) => {
      timer = setTimeout(() => reject(Error("timeout")), ms);
    }),
  ]).finally(() => clearTimeout(timer));
}
function save(dir, r) {
  const passed = r.cases.filter((c) => c.status === "passed").length;
  const failed = r.cases.filter((c) => c.status === "failed").length;
  const skipped = r.cases.length - passed - failed;
  r.tests = { total: r.cases.length, passed, failed, skipped };
  const xml = r.cases
    .map(
      (c) =>
        '<testcase classname="' +
        r.platform +
        '" name="' +
        c.id +
        '">' +
        (c.status === "failed"
          ? '<failure message="step ' + c.step + '"/>'
          : c.status === "passed"
            ? ""
            : "<skipped/>") +
        "</testcase>",
    )
    .join("");
  const err = r.error
    ? '<testcase name="infrastructure"><error message="' +
      r.error +
      '"/></testcase>'
    : "";
  writeFileSync(
    dir + "/junit.xml",
    '<testsuite name="' +
      r.platform +
      '" tests="' +
      (r.cases.length + Number(!!err)) +
      '" failures="' +
      failed +
      '" errors="' +
      Number(!!err) +
      '" skipped="' +
      skipped +
      '">' +
      xml +
      err +
      "</testsuite>",
  );
  writeFileSync(dir + "/summary.json", JSON.stringify(r, null, 2));
}
async function main() {
  check(
    ["plan", "doctor", "run"].includes(action) &&
      ["android", "wechat"].includes(target) &&
      !rest.length &&
      v.suite,
    "usage: plan|doctor|run android|wechat --suite FILE",
  );
  const driver = await import("./mobile/" + target + ".mjs");
  const file = resolve(v.suite);
  let suite;
  try {
    suite = JSON.parse(readFileSync(file, "utf8").replace(/^\uFEFF/, ""));
  } catch {
    throw Error("unreadable or invalid suite JSON");
  }
  check(
    suite.platform === target && Array.isArray(suite.cases),
    "suite platform or cases mismatch",
  );
  driver.validate(suite);
  const ids = new Set(),
    valid = (x) => typeof x === "string" && /^[A-Za-z0-9_.-]{1,96}$/.test(x);
  for (const c of suite.cases) {
    check(
      valid(c.id) && !ids.has(c.id) && Array.isArray(c.steps) && c.steps.length,
      "invalid or duplicate case",
    );
    ids.add(c.id);
    check(
      c.tags === undefined || (Array.isArray(c.tags) && c.tags.every(valid)),
      "invalid tags",
    );
    check(!c.rule || valid(c.rule), "invalid rule");
    for (const x of c.steps) {
      check(
        ["exists", "text", "input", "tap", "page"].includes(x.op),
        "unsupported step",
      );
      check(
        x.op === "page"
          ? target === "wechat" && typeof x.value === "string" && x.value.length
          : driver.locator(x.selector),
        "invalid locator or page",
      );
      if (["text", "input"].includes(x.op))
        check(typeof x.value === "string", "missing value");
    }
    check(
      ["exists", "text", "page"].includes(c.steps.at(-1).op),
      "last step must assert",
    );
  }
  const cases = suite.cases.filter(
    (c) => v.profile === undefined || c.tags?.includes(v.profile),
  );
  check(cases.length > 0, "no matching cases");
  const report = {
    cleanup: "not_started",
    platform: target,
    run_id: randomUUID(),
    status: "planned",
    cases: cases.map((c) => ({ id: c.id, rule: c.rule, status: "not_run" })),
  };
  if (action === "plan") {
    console.log(
      JSON.stringify({ platform: target, selected: cases.map((c) => c.id) }),
    );
    return 0;
  }
  if (action === "doctor") {
    await bounded(driver.doctor(suite, file));
    console.log(target + " prerequisites reachable; session not started");
    return 0;
  }
  check(
    v.confirmed && v.output,
    "run requires --confirmed and a fresh --output directory",
  );
  const dir = resolve(v.output);
  mkdirSync(dir);
  let session,
    phase = "prerequisites";
  try {
    await bounded(driver.doctor(suite, file));
    phase = "session";
    report.cleanup = "unknown";
    session = await bounded(driver.connect(suite, file));
    report.cleanup = "pending";
    await bounded(session.start?.());
    for (const [i, c] of cases.entries()) {
      const row = report.cases[i];
      try {
        for (const [k, step] of c.steps.entries()) {
          row.step = k + 1;
          await bounded(session.step(step));
        }
        row.status = "passed";
      } catch {
        row.status = "failed";
        row.operation = c.steps[row.step - 1].op;
        break;
      }
    }
  } catch {
    report.error = phase;
  } finally {
    if (session)
      try {
        await bounded(session.close(), 15000);
        report.cleanup = "disconnected";
      } catch {
        report.cleanup = "unknown";
        report.error = "disconnect";
      }
  }
  report.status = report.error
    ? "blocked"
    : report.cases.every((c) => c.status === "passed")
      ? "passed"
      : "failed";
  save(dir, report);
  console.log(
    JSON.stringify({
      status: report.status,
      reason: report.error,
      ...report.tests,
      dir,
    }),
  );
  return report.error ? 3 : report.status === "passed" ? 0 : 1;
}
try {
  process.exit(await main());
} catch (e) {
  console.error(String(e.message).split("\n")[0].slice(0, 160));
  process.exit(3);
}
