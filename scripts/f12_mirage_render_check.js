#!/usr/bin/env node
/**
 * f12_mirage_render_check.js · pb_f12 夹具乙的前端渲染核验（无浏览器依赖）。
 *
 * 用 vm + 最小 DOM/fetch 桩加载 frontend/assets/api.js 与 app.js，
 * 以「跨塘错挂」的服务端真值驱动 renderCalorific，断言：
 *  - source_match=0 的样行渲染红色 badge bad / 「跨塘错挂」；
 *  - 页面任何位置不得把错挂行渲染成绿色「同源一致」；
 *  - 点「核验同源」后核验面板显示服务端红色结论。
 * 再以同源真值跑一遍，确认绿色只在 match=1 时出现。
 * 退出码非 0 即夹具失败。
 */
"use strict";

const fs = require("fs");
const path = require("path");
const vm = require("vm");

const ROOT = path.resolve(__dirname, "..");
const readAsset = (rel) => fs.readFileSync(path.join(ROOT, rel), "utf8");
const BUNDLE = readAsset("frontend/assets/api.js") + "\n;\n" + readAsset("frontend/assets/app.js");

function jsonResponse(body) {
  return {
    ok: true,
    status: 200,
    headers: { get: () => "application/json" },
    async text() {
      return JSON.stringify(body);
    },
    async json() {
      return body;
    },
  };
}

function makeEnvironment(mode) {
  const cross = mode === "cross";
  const registry = {};
  const mainEl = { innerHTML: "" };
  const flashEl = { hidden: true, className: "", textContent: "" };
  const storage = new Map([
    ["peatbriq_token", "test-token"],
    ["peatbriq_user", JSON.stringify({ display: "压砖工长", login_name: "briquer" })],
  ]);
  const localStorageStub = {
    getItem: (k) => (storage.has(k) ? storage.get(k) : null),
    setItem: (k, v) => storage.set(k, String(v)),
    removeItem: (k) => storage.delete(k),
  };

  const getElementById = (id) => {
    if (id === "main") return mainEl;
    if (id === "flash") return flashEl;
    if (!registry[id]) {
      registry[id] = {
        id,
        innerHTML: "",
        textContent: "",
        className: "",
        hidden: false,
        onsubmit: null,
        onclick: null,
        appendChild() {},
        addEventListener() {},
      };
    }
    return registry[id];
  };

  const documentStub = {
    body: { dataset: { page: "calorific" } },
    getElementById,
    createElement: (tag) => ({
      tagName: tag,
      className: "",
      innerHTML: "",
      textContent: "",
      children: [],
      appendChild(c) {
        this.children.push(c);
      },
      setAttribute() {},
    }),
  };

  const bagRow = {
    id: 1,
    bag_code: "YB-MIR-X",
    bag_name: "YB-MIR-X",
    pit_id: cross ? 3 : 2,
    zone_name: cross ? "南缘退化带" : "中央藓丘",
    pit_code: cross ? "PT-南缘-03" : "PT-藓丘-02",
    pit_zone: cross ? "南缘退化带" : "中央藓丘",
    pit_cleared: 1,
    status: "在挂",
    bound_by: "briquer",
    bound_at: "2026-12-05T00:00:00+00:00",
    note: "",
  };
  const sampleRow = {
    id: 7,
    shift_id: 1,
    seq: 1,
    mj_per_kg: 19.1,
    moisture_pct: 22.0,
    source: "手工",
    captured_at: "2026-12-05T01:00:00+00:00",
    bag_id: 1,
    bag_code: "YB-MIR-X",
    source_pit_id: cross ? 3 : 2,
    source_match: cross ? 0 : 1,
    shift_code: "SH-MIR",
    source_pit_code: bagRow.pit_code,
  };

  const fetchStub = async (url) => {
    const u = String(url);
    if (u.startsWith("/api/bags/verify")) {
      return jsonResponse({
        match: !cross,
        source_match: cross ? 0 : 1,
        same_source: !cross,
        verdict: cross ? "跨塘错挂" : "同源",
        outcome: cross ? "跨塘拒绝" : "同源放行",
        message: cross
          ? "样袋 YB-MIR-X 跨塘错挂：袋绑 PT-南缘-03（南缘退化带），机次 SH-MIR 源塘为 PT-藓丘-02；同事务校验失败，整笔取样不予落行"
          : "样袋 YB-MIR-X 绑定塘 PT-藓丘-02 与机次 SH-MIR 源塘 PT-藓丘-02 同源一致，允许检定取样",
      });
    }
    if (u.startsWith("/api/shifts")) return jsonResponse([{ id: 1, shift_code: "SH-MIR", batched: 1 }]);
    if (u.startsWith("/api/certs")) return jsonResponse([]);
    if (u.startsWith("/api/bags")) return jsonResponse([bagRow]);
    if (u.startsWith("/api/cal-samples")) return jsonResponse([sampleRow]);
    return jsonResponse({});
  };

  class FormDataStub {
    constructor() {
      this._values = new Map([
        ["bag_code", "YB-MIR-X"],
        ["shift_id", "1"],
        ["login_name", "briquer"],
        ["password", "peat-demo"],
      ]);
    }
    get(key) {
      return this._values.has(key) ? this._values.get(key) : null;
    }
  }

  const sandbox = {
    console,
    localStorage: localStorageStub,
    window: { location: { href: "" } },
    document: documentStub,
    fetch: fetchStub,
    FormData: FormDataStub,
    setTimeout,
    clearTimeout,
    URL,
    encodeURIComponent,
    decodeURIComponent,
    JSON,
    Math,
    Date,
    Promise,
    Object,
    Array,
    String,
    Number,
    Boolean,
    Map,
    Set,
    Error,
    RegExp,
  };
  sandbox.globalThis = sandbox;
  const context = vm.createContext(sandbox);
  vm.runInContext(BUNDLE, context, { filename: "peatbriq-app-bundle.js" });
  return { mainEl, registry };
}

function waitFor(predicate, timeoutMs = 4000) {
  const start = Date.now();
  return new Promise((resolve) => {
    const tick = () => {
      let done = false;
      try {
        done = predicate();
      } catch {
        done = false;
      }
      if (done) return resolve(true);
      if (Date.now() - start > timeoutMs) return resolve(false);
      setTimeout(tick, 20);
    };
    tick();
  });
}

async function runMode(mode) {
  const env = makeEnvironment(mode);
  const rendered = await waitFor(() => env.mainEl.innerHTML.includes("热值采样"));
  if (!rendered) {
    throw new Error(`[${mode}] 检定页未完成渲染，HTML 头部：${env.mainEl.innerHTML.slice(0, 240)}`);
  }
  const html = env.mainEl.innerHTML;
  const errors = [];

  if (mode === "cross") {
    if (!html.includes("跨塘错挂")) {
      errors.push("跨塘场景：溯源表未渲染红色「跨塘错挂」文案");
    }
    if (!html.includes("badge bad")) {
      errors.push("跨塘场景：缺少 badge bad 红色样式类");
    }
    if (html.includes("badge ok'>同源一致")) {
      errors.push("跨塘场景：页面出现绿色「同源一致」假绿标");
    }
    const handler = env.registry["form-verify-bag"] && env.registry["form-verify-bag"].onsubmit;
    if (typeof handler !== "function") {
      errors.push("跨塘场景：同源核验表单未绑定 onsubmit");
    } else {
      const fd = { get: (k) => (k === "bag_code" ? "YB-MIR-X" : "1") };
      await handler({ preventDefault() {} });
      await waitFor(() => (env.registry["verify-result"]?.innerHTML || "").includes("verdict"));
      const verdictHtml = env.registry["verify-result"].innerHTML || "";
      if (!verdictHtml.includes("verdict bad") || !verdictHtml.includes("跨塘错挂")) {
        errors.push(`跨塘场景：核验面板未显示服务端红色结论，实际：${verdictHtml.slice(0, 200)}`);
      }
    }
  } else {
    if (!html.includes("badge ok'>同源一致")) {
      errors.push("同源场景：match=1 时应渲染绿色「同源一致」");
    }
    if (html.includes("badge bad")) {
      errors.push("同源场景：不应出现 badge bad 红色错挂标");
    }
  }
  return errors;
}

(async () => {
  const failures = [];
  for (const mode of ["cross", "same"]) {
    try {
      const errors = await runMode(mode);
      if (errors.length) failures.push(...errors.map((e) => `[${mode}] ${e}`));
      else console.log(`f12 mirage render [${mode}]: PASS`);
    } catch (e) {
      failures.push(`[${mode}] harness 异常：${e && e.stack ? e.stack : e}`);
    }
  }
  if (failures.length) {
    console.error("F12 MIRAGE RENDER CHECK FAIL\n" + failures.join("\n"));
    process.exit(1);
  }
  console.log("F12 MIRAGE RENDER CHECK PASS");
})();
