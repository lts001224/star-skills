import { createRequire } from "node:module";
import { setTimeout as sleep } from "node:timers/promises";
import { connect as socket } from "node:net";

export function validate(s) {
  if (
    !Number.isInteger(s.port) ||
    s.port < 1 ||
    s.port > 65535 ||
    typeof s.start !== "string" ||
    !/^\/?[\w/-]+$/.test(s.start)
  )
    throw Error("invalid WeChat target");
}
export const locator = (x) => typeof x === "string" && x.trim().length > 0;
const sdk = (file) => createRequire(file);
export async function doctor(s, file) {
  sdk(file).resolve("miniprogram-automator");
  await new Promise((resolve, reject) => {
    const client = socket(s.port, "127.0.0.1");
    client.setTimeout(3000, () => client.destroy(Error("DevTools timeout")));
    client.once("error", reject);
    client.once("connect", () => {
      client.destroy();
      resolve();
    });
  });
}
export async function connect(s, file) {
  const mp = await sdk(file)("miniprogram-automator").connect({
    wsEndpoint: "ws://127.0.0.1:" + s.port,
  });
  const route = (x) => x.replace(/^\//, "");
  return {
    close: () => mp.disconnect(),
    async start() {
      if (route((await mp.currentPage())?.path || "") !== route(s.start))
        throw Error("unexpected initial page");
    },
    async step({ op, selector, value }) {
      const until = Date.now() + 8000;
      do {
        const page = await mp.currentPage();
        if (op === "page") {
          if (page && route(page.path) === route(value)) return;
        } else {
          const el = await page?.$(selector);
          if (el) {
            if (op === "exists") return;
            if (op === "tap") return el.tap();
            if (op === "input") return el.input(value);
            if (op === "text" && (await el.text()) === value) return;
          }
        }
        await sleep(250);
      } while (Date.now() < until);
      throw Error("WeChat assertion or locator timeout");
    },
  };
}
