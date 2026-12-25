// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
// README screenshots, taken from invented data only (scripts/demo_data.py). Starts its own core and UI, then stops them.
//
//   uv run --project core python scripts/demo_data.py C:/src/demo-en --lang en
//   node apps/desktop/tests/e2e/readme-shots.mjs C:/src/demo-en en docs/assets/en
//
// Never point it at a real data folder: the pictures end up in a public repository.
import { spawn } from "node:child_process";
import { existsSync, mkdirSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright";

const [dataDir, lang = "en", outDir = `docs/assets/${lang}`, only] = process.argv.slice(2);
if (!dataDir || !existsSync(join(dataDir, "repos", ".remotes"))) {
  throw new Error("Give a folder created by scripts/demo_data.py");
}
const app = resolve(dirname(fileURLToPath(import.meta.url)), "../..");
const root = resolve(app, "../..");
const win = process.platform === "win32";
const python = join(root, "core", ".venv", ...(win ? ["Scripts", "python.exe"] : ["bin", "python"]));
const token = "demo-screenshots-0123456789abcdef0123456789abcdef";
const port = 8793;
const api = `http://127.0.0.1:${port}`;
// Own ports, so a development UI that is already open (and may show real data) is never photographed. The core accepts
// only the usual development origin; requests are therefore sent with it (see context.route below).
const uiPort = 1493;
const ui = `http://127.0.0.1:${uiPort}`;
const devOrigin = "http://127.0.0.1:1420";
const WIDTH = 1440;
const HEIGHT = 900;

// name, address, text that must be visible before the picture is taken (optional), extra wait
const PAGES = [
  ["home", "/#/?gorunum=brifing"],
  ["map", "/#/?gorunum=harita", 3500],
  ["traffic", "/#/trafik"],
  ["findings", "/#/bulgular"],
  ["indexing", "/#/indeksleme"],
  ["apps", "/#/uygulamalar"],
  ["calendar", "/#/takvim"],
  ["blog", "/#/blog"],
  ["release", "/#/yayin"],
  ["setup", "/#/kurulum"],
].filter(([name]) => !only || only.split(",").includes(name));

const children = [];
let done = false;
function start(command, args, options) {
  const child = spawn(command, args, { stdio: "ignore", ...options });
  child.on("exit", (code) => { if (!done) child.failed = code ?? 1; });
  children.push(child);
  return child;
}
async function ready(url, headers = {}) {
  for (let i = 0; i < 120; i++) {
    if (children.some((c) => c.failed !== undefined)) throw new Error(`Core or UI stopped (is port ${port} or ${uiPort} in use?)`);
    const ok = await fetch(url, { headers }).then((r) => r.ok).catch(() => false);
    if (ok) return;
    await new Promise((r) => setTimeout(r, 500));
  }
  throw new Error(`Not reachable: ${url}`);
}

const errors = [];
try {
  start(python, ["-m", "pcc", "--dev", "--port", String(port), "--data-dir", resolve(dataDir)], {
    cwd: join(root, "core"), env: { ...process.env, PCC_TOKEN: token, PYTHONUTF8: "1" },
  });
  start(process.execPath, [join(app, "node_modules", "vite", "bin", "vite.js"), "--port", String(uiPort), "--strictPort", "--host", "127.0.0.1"], {
    cwd: app, env: { ...process.env, VITE_PCC_API: api, VITE_PCC_TOKEN: token },
  });
  await ready(`${api}/api/projects`, { Authorization: `Bearer ${token}` });
  await ready(ui);
  const projects = await (await fetch(`${api}/api/projects`, { headers: { Authorization: `Bearer ${token}` } })).json();
  if (!projects.length || projects.some((p) => !p.primary_domain?.endsWith(".example"))) throw new Error("Not a demo folder");

  mkdirSync(resolve(root, outDir), { recursive: true });
  const browser = await chromium.launch({ ...(win ? { channel: "msedge" } : {}), args: ["--disable-web-security"] });
  const context = await browser.newContext({
    viewport: { width: WIDTH, height: HEIGHT }, colorScheme: "dark", locale: lang === "tr" ? "tr-TR" : "en-GB",
    timezoneId: "Europe/Istanbul", reducedMotion: "reduce",
  });
  await context.addInitScript((l) => {
    localStorage.setItem("pcc.dil", l);
    localStorage.setItem("pcc.karsilama.goruldu", "1");
    sessionStorage.setItem("pcc.hud.giris", "1");
  }, lang);
  await context.route((u) => u.port === String(port), (r) => r.continue({ headers: { ...r.request().headers(), origin: devOrigin } }));
  const page = await context.newPage();
  page.on("pageerror", (e) => errors.push(e.message));
  for (const [name, path, wait = 1800] of PAGES) {
    // "networkidle" never happens: the live event stream keeps a connection open.
    await page.goto(`${ui}${path}`, { waitUntil: "load" });
    await page.reload({ waitUntil: "load" });
    await page.waitForTimeout(2500 + wait);
    await page.evaluate(() => document.querySelectorAll("dialog[open]").forEach((d) => d.close()));
    await page.screenshot({ path: join(resolve(root, outDir), `${name}.png`) });
    console.log(name);
  }
  await browser.close();
} finally {
  done = true;
  for (const child of children) child.kill();
}
if (errors.length) {
  console.error(`Page errors:\n${errors.join("\n")}`);
  process.exit(1);
}
