// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
// Kurulu masaüstü uygulaması → uzak PCC sunucusu (yerel deneme konteyneri) uçtan uca.
// Uygulama WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS=--remote-debugging-port=<CDP_PORT> ile başlatılmış olmalı ve
// ayrı bir veri klasörüyle çalışmalı (PCC_DATA_DIR) — gerçek veriye yazılmaz.
// Aşama (STAGE):
//   connect : Ayarlar → Bağlantı → sunucuya bağlan → giriş → 2FA kurulumu → panel (oturum Kimlik Bilgisi Yöneticisi'ne)
//   resume  : (uygulama yeniden açıldıktan sonra) giriş istenmeden panel açılmalı → yerel ajanı bağla → ajan işi
//   cleanup : ajanı kapat → çıkış yap → yerel çekirdeğe dön
// Ortam: CDP_PORT, PCC_SERVER, PCC_ADMIN_USER, PCC_ADMIN_PASSWORD, FAKE_GSC_DB, CAPTURE_DIR, STAGE
import { createHmac } from "node:crypto";
import { mkdirSync } from "node:fs";
import { join } from "node:path";
import { chromium } from "playwright";

const cdp = process.env.CDP_PORT ?? "9333";
const server = process.env.PCC_SERVER ?? "http://localhost:18080";
const stage = process.env.STAGE ?? "connect";
const outDir = process.env.CAPTURE_DIR ?? "screenshots";
mkdirSync(outDir, { recursive: true });
if (!/^http:\/\/(localhost|127\.0\.0\.1)(:\d+)?$/.test(server)) throw new Error("Yalnızca yerel deneme sunucusu");

function totp(secret) {
  const alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567";
  let bits = "";
  for (const ch of secret.replace(/[\s=]/g, "").toUpperCase()) bits += alphabet.indexOf(ch).toString(2).padStart(5, "0");
  const key = Buffer.from(bits.match(/.{8}/g).map((b) => parseInt(b, 2)));
  const msg = Buffer.alloc(8);
  msg.writeBigUInt64BE(BigInt(Math.floor(Date.now() / 30000)));
  const h = createHmac("sha1", key).update(msg).digest();
  const o = h[h.length - 1] & 0x0f;
  return String((h.readUInt32BE(o) & 0x7fffffff) % 1_000_000).padStart(6, "0");
}

const browser = await chromium.connectOverCDP(`http://127.0.0.1:${cdp}`);
const page = browser.contexts()[0].pages().find((p) => p.url().includes("tauri.localhost")) ?? browser.contexts()[0].pages()[0];
const errors = [];
page.on("pageerror", (e) => errors.push(e.message));
page.on("console", (m) => {
  if (m.type() === "error" && /Content Security Policy/i.test(m.text())) errors.push(`CSP: ${m.text()}`);
});
const go = (hash) => page.evaluate((h) => (window.location.hash = h), hash);
const shot = (name) => page.screenshot({ path: join(outDir, `${name}.png`) });

if (stage === "connect") {
  await page.getByText("Genel Bakış").first().waitFor({ timeout: 60000 });
  // Ajan denemesi için yerel çekirdekte sahte gsc.db (gerçek gsc.db okunmaz)
  const local = await page.evaluate(() => window.__TAURI_INTERNALS__.invoke("core_status"));
  await page.evaluate(
    async ({ port, token, path }) => {
      const r = await fetch(`http://127.0.0.1:${port}/api/settings`, {
        method: "PATCH",
        headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" },
        body: JSON.stringify({ changes: { "legacy.gsc_db_path": path } }),
      });
      if (!r.ok) throw new Error(`yerel ayar yazılamadı: ${r.status}`);
    },
    { port: local.port, token: local.token, path: process.env.FAKE_GSC_DB },
  );
  await go("#/ayarlar");
  await page.getByText("Bağlantı", { exact: true }).waitFor();
  await page.getByLabel("Sunucu adresi").first().fill(server);
  await page.getByRole("button", { name: "Bağlantıyı test et" }).click();
  await page.getByText("PCC sunucusu yanıt verdi").waitFor();
  await shot("d01-baglanti-testi");
  await page.getByRole("button", { name: "Sunucuya bağlan" }).click();
  await page.getByRole("button", { name: "Giriş yap" }).waitFor({ timeout: 30000 });
  await shot("d02-masaustu-giris");
  await page.getByLabel("Kullanıcı adı").fill(process.env.PCC_ADMIN_USER);
  await page.getByLabel("Parola", { exact: true }).fill(process.env.PCC_ADMIN_PASSWORD);
  await page.getByRole("button", { name: "Giriş yap" }).click();
  await page.getByRole("button", { name: "Kurulumu başlat" }).click();
  const secret = (await page.locator("code").first().innerText()).replace(/\s/g, "");
  await page.getByLabel("2. Uygulamanın gösterdiği 6 haneli kodu girin").fill(totp(secret));
  await page.getByRole("button", { name: "Kurulumu tamamla" }).click();
  await page.getByLabel("Kodları güvenli bir yere kaydettim").check();
  await page.getByRole("button", { name: "Devam et" }).click();
  await page.getByText("Genel Bakış").first().waitFor();
  await page.waitForTimeout(1500);
  await shot("d03-masaustu-sunucuya-bagli");
  // Üst çubukta sunucu adresi (bağlantı göstergesi) görünmeli
  await page.locator("header").first().getByText(server.replace("http://", ""), { exact: true }).waitFor();
} else if (stage === "resume") {
  // Uygulama yeniden açıldı: oturum Kimlik Bilgisi Yöneticisi'nden gelmeli, giriş istenmemeli.
  await page.getByText("Genel Bakış").first().waitFor({ timeout: 60000 });
  if (await page.getByRole("button", { name: "Giriş yap" }).count()) throw new Error("Oturum geri yüklenmedi");
  await go("#/ayarlar");
  await page.getByText("Yerel ajan", { exact: true }).waitFor();
  await page.getByRole("button", { name: "Bu bilgisayarı yerel ajan olarak bağla" }).click();
  await page.getByText("Bağlı ve çalışıyor").waitFor({ timeout: 60000 });
  // Sunucuda ajan işi: "Şimdi kopya al" → ajan sahte gsc.db kopyasını gönderir
  await page.getByRole("button", { name: "Şimdi kopya al" }).click();
  await page.getByText(/^1 kopya/).waitFor({ timeout: 90000 }).catch(async () => {
    await page.reload();
    await page.getByText(/^1 kopya/).waitFor({ timeout: 30000 });
  });
  await page.getByText("Yerel ajan", { exact: true }).scrollIntoViewIfNeeded();
  await page.waitForTimeout(800);
  await shot("d04-yerel-ajan-bagli");
} else if (stage === "cleanup") {
  await page.getByText("Genel Bakış").first().waitFor({ timeout: 60000 });
  await go("#/ayarlar");
  const off = page.getByRole("button", { name: "Ajanı kapat" });
  await off.waitFor();
  await off.click();
  await page.getByText("Kapalı", { exact: true }).waitFor();
  await page.getByRole("button", { name: "Hesap menüsü" }).click();
  await page.getByRole("button", { name: "Çıkış yap" }).click();
  await page.getByRole("button", { name: "Giriş yap" }).waitFor();
  await shot("d05-cikis-sonrasi-giris");
  await page.getByRole("button", { name: "Yerel çekirdeğe geç" }).click();
  await page.getByText("Genel Bakış").first().waitFor({ timeout: 60000 });
  await page.locator("header").first().getByText("Çevrimiçi", { exact: true }).waitFor();
}

await browser.close();
if (errors.length) {
  console.error(`Sayfa hataları:\n${errors.join("\n")}`);
  process.exit(1);
}
console.log(`OK: masaüstü uzak bağlantı (${stage})`);
