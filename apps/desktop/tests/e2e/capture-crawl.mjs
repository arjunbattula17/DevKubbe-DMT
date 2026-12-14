// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
// Faz 4 (tarayıcı) ekran görüntüleri — açık + koyu tema, kurulu Microsoft Edge ile.
// Önkoşul: örnek veri (scripts\e2e\tarama_ornek.py) + scripts\dev-web.ps1 -DataDir <o klasör>.
// ya da gerçek veriyle --dev kipinde çalışan bir çekirdek.
// Ortam: PCC_API, PCC_TOKEN, CAPTURE_DIR, (isteğe bağlı) PCC_PROJECT_ID, CAPTURE_PREFIX.
// Hiçbir tarama başlatılmaz (onay pencereleri yalnızca açılır); tema ayarı sonunda eski değerine döner.
import { mkdirSync } from "node:fs";
import { join } from "node:path";
import { chromium } from "playwright";

const api = process.env.PCC_API ?? "http://127.0.0.1:8790";
const token = process.env.PCC_TOKEN;
const outDir = process.env.CAPTURE_DIR ?? "screenshots";
const ui = process.env.PCC_UI ?? "http://127.0.0.1:1420";
if (!token) throw new Error("PCC_TOKEN gerekli");
mkdirSync(outDir, { recursive: true });

const call = async (path, init = {}) => {
  const r = await fetch(`${api}${path}`, { ...init, headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" } });
  if (!r.ok) throw new Error(`${path}: ${r.status}`);
  return r.json();
};
const setTheme = (theme) => call("/api/settings", { method: "PATCH", body: JSON.stringify({ changes: { "appearance.theme": theme } }) });

const overview = await call("/api/crawl/overview");
const wanted = Number(process.env.PCC_PROJECT_ID ?? 0);
const project = overview.projects.find((p) => (wanted ? p.id === wanted : p.pages > 0));
if (!project) throw new Error("taranmış proje yok (önce örnek veri)");
// Ayrıntı için: örnek verideki /blog/a, yoksa projenin ilk yayındaki blog yazısı, o da yoksa ilk yayındaki sayfa.
const blogs = await call(`/api/projects/${project.id}/pages?page_type=blog_article&state=ok&limit=50`);
const anyOk = await call(`/api/projects/${project.id}/pages?state=ok&limit=1`);
const detail = blogs.items.find((p) => p.path === "/blog/a") ?? blogs.items[0] ?? anyOk.items[0];
const originalTheme = (await call("/api/settings"))["appearance.theme"] ?? "system";
const prefix = process.env.CAPTURE_PREFIX ?? "";

const tab = (name) => async (page) => page.getByRole("button", { name, exact: true }).click();
const shots = [
  ["19-genel-bakis-tarama", "/#/", null],
  ["20-proje-tarama-karti", `/#/projeler/${project.id}`, null],
  ["21-tarama-onayi", `/#/projeler/${project.id}`, async (page) => page.getByRole("button", { name: "Projeyi şimdi tara" }).first().click()],
  ["22-sayfalar", `/#/projeler/${project.id}`, tab("Sayfalar")],
  ["23-bloglar", `/#/projeler/${project.id}`, tab("Bloglar")],
  ["24-sitemap-robots", `/#/projeler/${project.id}`, tab("Sitemap")],
  ["25-proje-degisiklikleri", `/#/projeler/${project.id}`, tab("Değişiklikler")],
  ["26-sayfa-detay", `/#/sayfalar/${detail.id}`, null],
  ["27-sayfa-ana-metin", `/#/sayfalar/${detail.id}`, async (page) => page.getByRole("button", { name: "Ana metin" }).first().click()],
  ["28-degisiklikler", "/#/degisiklikler", null],
  ["29-tarama-ayrintisi", "/#/degisiklikler", async (page) => page.locator("tr", { hasText: "Proje taraması" }).first().click()],
  ["30-ayarlar-tarama", "/#/ayarlar", async (page) => page.getByText("Tarama ve izleme").scrollIntoViewIfNeeded()],
];

const browser = await chromium.launch({ channel: "msedge" });
const errors = [];
for (const theme of ["light", "dark"]) {
  await setTheme(theme);
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 }, colorScheme: theme });
  page.on("pageerror", (e) => errors.push(`${theme}: ${e.message}`));
  // Başarısız istekler adresiyle (tarayıcının kendiliğinden istediği favicon hariç); diğer konsol hataları ayrıca.
  page.on("response", (r) => r.status() >= 400 && !r.url().endsWith("/favicon.ico") && errors.push(`${theme} ${r.status()}: ${r.url()}`));
  page.on("console", (m) => m.type() === "error" && !m.text().startsWith("Failed to load resource") && errors.push(`${theme} konsol: ${m.text()}`));
  for (const [name, path, action] of shots) {
    // Yalnızca # değişirse sayfa yenilenmez ve önceki adımın açık penceresi kalır: her adım temiz başlar.
    // Uygulama içeriği kendi içinde kaydırır (fullPage işe yaramaz): uzun ekranlar için pencere uzatılır.
    const full = !["21-tarama-onayi", "27-sayfa-ana-metin", "29-tarama-ayrintisi", "30-ayarlar-tarama"].includes(name);
    await page.setViewportSize({ width: 1440, height: full ? 1800 : 900 });
    await page.goto("about:blank");
    await page.goto(`${ui}${path}`, { waitUntil: "load" });
    await page.waitForTimeout(1500);
    if (action) {
      await action(page);
      await page.waitForTimeout(1200);
    }
    await page.screenshot({ path: join(outDir, `${prefix}${name}-${theme === "light" ? "acik" : "koyu"}.png`) });
  }
  await page.close();
}
await setTheme(originalTheme);
await browser.close();
if (errors.length) {
  console.error("Sayfa hataları:\n" + errors.join("\n"));
  process.exit(1);
}
console.log(`OK: ${shots.length * 2} ekran görüntüsü → ${outDir}`);
