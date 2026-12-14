// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
// Arayüz ekran görüntüleri (açık + koyu tema) — kurulu Microsoft Edge ile (tarayıcı indirilmez).
// Önkoşul: scripts\dev-web.ps1 çalışıyor olmalı. Ortam: PCC_API, PCC_TOKEN, CAPTURE_DIR.
import { mkdirSync } from "node:fs";
import { join } from "node:path";
import { chromium } from "playwright";

const api = process.env.PCC_API ?? "http://127.0.0.1:8790";
const token = process.env.PCC_TOKEN;
const outDir = process.env.CAPTURE_DIR ?? "screenshots";
const ui = process.env.PCC_UI ?? "http://127.0.0.1:1420";
if (!token) throw new Error("PCC_TOKEN gerekli");
mkdirSync(outDir, { recursive: true });

async function setTheme(theme) {
  const r = await fetch(`${api}/api/settings`, {
    method: "PATCH",
    headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" },
    body: JSON.stringify({ changes: { "appearance.theme": theme } }),
  });
  if (!r.ok) throw new Error(`tema ayarlanamadı: ${r.status}`);
}

const projects = await (await fetch(`${api}/api/projects`, { headers: { Authorization: `Bearer ${token}` } })).json();
const first = projects.find((p) => p.gsc_property) ?? projects[0];
// Strateji detay ekranları en son blog-makale sürümüyle açılır (sabit sürüm yeni kurulumda bulunmayabilir).
const strategies = await (await fetch(`${api}/api/strategies`, { headers: { Authorization: `Bearer ${token}` } })).json();
const blogVersions = (strategies.find((s) => s.key === "blog-makale")?.versions ?? []).map((v) => v.version);
const blog = `/#/stratejiler/blog-makale?v=${blogVersions.at(-1) ?? "1.0.0"}`;
const pages = [
  ["01-genel-bakis", "/#/"],
  ["02-projeler", "/#/projeler"],
  ...(first ? [["03-proje-detay", `/#/projeler/${first.id}?sekme=gsc`]] : []),
  ["04-kesif", "/#/projeler/kesif"],
  ["05-sistem-durumu", "/#/sistem"],
  ["06-isler", "/#/isler"],
  ["07-ayarlar", "/#/ayarlar"],
  ["08-bulgular", "/#/bulgular"],
  ["09-stratejiler", "/#/stratejiler"],
  ["10-strateji-detay", blog],
  ...(first ? [["11-proje-sayfa-tipleri", `/#/projeler/${first.id}?sekme=settings`]] : []),
  ["12-duzenleyici-arama", blog],
  ["13-kural-kutuphanesi", "/#/kurallar"],
  ["14-kural-laboratuvari", "/#/kurallar?sekme=laboratuvar"],
  ["15-dedektorler", "/#/kurallar?sekme=dedektorler"],
  ["16-kural-detayi", "/#/kurallar/BLOG-001"],
  ["17-strateji-testleri", blog],
  ["18-etkinlestirme-onizleme", blog],
  ["19-gorseller-ozet", "/#/gorseller"],
  ["20-geo-ozet", "/#/geo"],
  ["21-performans-ozet", "/#/performans"],
  ["22-guvenlik-ozet", "/#/guvenlik"],
  ["23-ui-testleri-ozet", "/#/ui-testleri"],
  ["24-raporlar", "/#/raporlar"],
  ["25-takvim", "/#/takvim"],
];
// Sayfaya özgü tıklamalar (sekme açma vb.)
const actionsFor = {
  "11-proje-sayfa-tipleri": async (page) => page.getByText("Sayfa tipleri ve seçiciler").scrollIntoViewIfNeeded(),
  // Düzenleyicinin yerleşik arama paneli (Ctrl+F) Türkçe olmalı
  "12-duzenleyici-arama": async (page) => {
    await page.getByRole("button", { name: "Taslağı düzenle", exact: true }).click();
    // Sol üstten tıkla: içerik alanı en uzun satır kadar geniştir; ortasına tıklamak görünümü yatay kaydırır.
    await page.locator(".cm-content").first().click({ position: { x: 10, y: 10 } });
    await page.keyboard.press("Control+f");
    await page.keyboard.type("BLOG-00");
  },
  // Laboratuvar: hazır zayıf örnek sayfada Blog Makale stratejisi (ağ kontrolleri kapalı)
  "14-kural-laboratuvari": async (page) => {
    await page.getByLabel("Örnek sayfa").selectOption("blog-zayif");
    await page.getByRole("button", { name: "Çalıştır", exact: true }).click();
    await page.getByText("Sayfa özeti").waitFor({ timeout: 15000 });
  },
  "17-strateji-testleri": async (page) => {
    await page.getByRole("button", { name: "Testleri çalıştır", exact: true }).click();
    await page.getByText("güvenilmez ·").first().waitFor({ timeout: 15000 });
  },
  "18-etkinlestirme-onizleme": async (page) => {
    await page.getByRole("button", { name: "Etkinleştir", exact: true }).click();
    await page.getByText("güvenilmez ·").first().waitFor({ timeout: 15000 });
  },
};

const browser = await chromium.launch({ channel: "msedge" });
const errors = [];
for (const theme of ["light", "dark"]) {
  await setTheme(theme);
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 }, colorScheme: theme });
  page.on("pageerror", (e) => errors.push(`${theme}: ${e.message}`));
  for (const [name, path] of pages) {
    // "networkidle" kullanılamaz: canlı olay akışı (SSE) bağlantıyı sürekli açık tutar.
    await page.goto(`${ui}${path}`, { waitUntil: "load" });
    await page.waitForTimeout(1500);
    if (actionsFor[name]) {
      await actionsFor[name](page).catch(() => {});
      await page.waitForTimeout(1200);
    }
    await page.screenshot({ path: join(outDir, `${name}-${theme === "light" ? "acik" : "koyu"}.png`) });
  }
  await page.close();
}
await setTheme("system");
await browser.close();
if (errors.length) {
  console.error("Sayfa hataları:\n" + errors.join("\n"));
  process.exit(1);
}
console.log(`OK: ${pages.length * 2} ekran görüntüsü → ${outDir}`);
