import { execFileSync } from "node:child_process";
import { setTimeout as sleep } from "node:timers/promises";

const endpoint = () =>
  "http://127.0.0.1:" + (process.env.STAR_APPIUM_PORT || "4723");
export function validate(s) {
  if (
    ![s.package, s.activity, s.serial].every((x) => typeof x === "string") ||
    !/^[a-zA-Z]\w*(\.\w+)+$/.test(s.package) ||
    !/^[\w.$]+$/.test(s.activity) ||
    !/^[\w.:-]+$/.test(s.serial) ||
    !s.serial ||
    !s.activity ||
    !s.package ||
    !/^\d{1,5}$/.test(process.env.STAR_APPIUM_PORT || "4723")
  )
    throw Error("invalid Android target");
}
export function locator(x) {
  return typeof x === "string" && /^(id|accessibility id):\S.*/.test(x);
}
async function call(path, method = "GET", data) {
  const res = await fetch(endpoint() + path, {
    method,
    redirect: "error",
    signal: AbortSignal.timeout(45000),
    headers: { "content-type": "application/json" },
    body: data && JSON.stringify(data),
  });
  const { value } = await res.json();
  if (!res.ok || value?.error) {
    if (path.endsWith("/element") && value?.error === "no such element")
      return null;
    throw Error("Appium error " + res.status);
  }
  return value;
}
export async function doctor(s) {
  const adb = (...args) =>
    execFileSync("adb", ["-s", s.serial, ...args], {
      encoding: "utf8",
      timeout: 10000,
      stdio: ["ignore", "pipe", "pipe"],
    }).trim();
  if (
    adb("get-state") !== "device" ||
    !adb("shell", "pm", "path", s.package).startsWith("package:")
  )
    throw Error("device or package unavailable");
  if (!(await call("/status"))?.ready) throw Error("Appium not ready");
}
export async function connect(s) {
  const info = await call("/session", "POST", {
    capabilities: {
      alwaysMatch: {
        platformName: "Android",
        "appium:automationName": "UiAutomator2",
        "appium:udid": s.serial,
        "appium:appPackage": s.package,
        "appium:appActivity": s.activity,
        "appium:noReset": true,
        "appium:newCommandTimeout": 60,
      },
    },
  });
  if (!info?.sessionId) throw Error("missing session");
  const base = "/session/" + encodeURIComponent(info.sessionId);
  return {
    close: () => call(base, "DELETE"),
    async step({ op, selector, value }) {
      const idx = selector.indexOf(":");
      const until = Date.now() + 8000;
      do {
        if ((await call(base + "/appium/device/current_package")) !== s.package)
          throw Error("unexpected package");
        const el = await call(base + "/element", "POST", {
          using: selector.slice(0, idx),
          value: selector.slice(idx + 1),
        });
        const id = el?.["element-6066-11e4-a52e-4f735466cecf"];
        if (id) {
          const path = base + "/element/" + encodeURIComponent(id);
          if ((await call(path + "/displayed")) === true) {
            if (op === "exists") return;
            if (op === "tap") return call(path + "/click", "POST", {});
            if (op === "input") {
              await call(path + "/clear", "POST", {});
              return call(path + "/value", "POST", { text: value });
            }
            if (op === "text" && (await call(path + "/text")) === value) return;
          }
        }
        await sleep(250);
      } while (Date.now() < until);
      throw Error("Android assertion or locator timeout");
    },
  };
}
