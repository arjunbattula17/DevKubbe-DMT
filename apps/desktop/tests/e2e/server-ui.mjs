// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
// Sunucu kipi web arayüzü uçtan uca (kurulu Microsoft Edge ile; tarayıcı indirilmez):
// yönetici girişi + 2FA kurulumu → kurtarma kodları → panel → kullanıcı ekleme → yeni kullanıcının ilk girişi
// (2FA + zorunlu parola değişimi) → hesap ve cihazlar → çıkış. Ekran görüntüleri CAPTURE_DIR'e yazılır.
// Ortam: PCC_SERVER (ör. http://localhost:18080), PCC_ADMIN_USER, PCC_ADMIN_PASSWORD, CAPTURE_DIR, SECRET_OUT.
// Yalnızca yerel deneme sunucusuna karşı çalıştırılır.
import { createHmac } from "node:crypto";
import { mkdirSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { chromium } from "playwright";

const server = process.env.PCC_SERVER ?? "http://localhost:18080";
const adminUser = process.env.PCC_ADMIN_USER;
const adminPassword = process.env.PCC_ADMIN_PASSWORD;
const outDir = process.env.CAPTURE_DIR ?? "screenshots";
if (!adminUser || !adminPassword) throw new Error("PCC_ADMIN_USER ve PCC_ADMIN_PASSWORD gerekli");
if (!/^http:\/\/(localhost|127\.0\.0\.1)(:\d+)?$/.test(server)) throw new Error("Bu betik yalnızca yerel deneme sunucusunda çalışır");
mkdirSync(outDir, { recursive: true });

function base32Decode(s) {
  const alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567";
  let bits = "";
  for (const ch of s.replace(/[\s=]/g, "").toUpperCase()) bits += alphabet.indexOf(ch).toString(2).padStart(5, "0");
  const bytes = [];
  for (let i = 0; i + 8 <= bits.length; i += 8) bytes.push(parseInt(bits.slice(i, i + 8), 2));
  return Buffer.from(bytes);
}

/** RFC 6238 (SHA1, 6 hane, 30 sn); offset: adım kaydırma (aynı kodun tekrar kullanılmaması için). */
function totp(secret, offset = 0) {
  const step = Math.floor(Date.now() / 1000 / 30) + offset;
  const msg = Buffer.alloc(8);
  msg.writeBigUInt64BE(BigInt(step));
  const h = createHmac("sha1", base32Decode(secret)).update(msg).digest();
  const o = h[h.length - 1] & 0x0f;
  const code = (h.readUInt32BE(o) & 0x7fffffff) % 1_000_000;
  return String(code).padStart(6, "0");
}

const errors = [];
const cspViolations = [];
const browser = await chromium.launch({ channel: "msedge" });

async function newPage(theme = "light") {
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 }, colorScheme: theme });
  const page = await ctx.newPage();
  page.on("pageerror", (e) => errors.push(e.message));
  page.on("console", (m) => {
    if (m.type() === "error" && /Content Security Policy/i.test(m.text())) cspViolations.push(m.text());
  });
  return { ctx, page };
}

const shot = (page, name) => page.screenshot({ path: join(outDir, `${name}.png`) });

async function login(page, username, password) {
  await page.goto(server, { waitUntil: "load" });
  await page.getByLabel("Kullanıcı adı").fill(username);
  await page.getByLabel("Parola", { exact: true }).fill(password);
  await page.getByRole("button", { name: "Giriş yap" }).click();
}

async function enroll(page, name) {
  await page.getByText("İki adımlı doğrulamayı (2FA) kurun").waitFor();
  await shot(page, `${name}-2fa-giris`);
  await page.getByRole("button", { name: "Kurulumu başlat" }).click();
  const secretEl = page.locator("code").first();
  await secretEl.waitFor();
  const secret = (await secretEl.innerText()).replace(/\s/g, "");
  await page.getByAltText("2FA kurulum QR kodu").waitFor();
  await shot(page, `${name}-2fa-qr`);
  await page.getByLabel("2. Uygulamanın gösterdiği 6 haneli kodu girin").fill(totp(secret));
  await page.getByRole("button", { name: "Kurulumu tamamla" }).click();
  await page.getByText("Kurtarma kodlarınız").waitFor();
  const codes = await page.locator("ul[aria-label='Kurtarma kodlarınız'] li").allInnerTexts();
  if (codes.length !== 10) throw new Error(`10 kurtarma kodu bekleniyordu, ${codes.length} geldi`);
  await shot(page, `${name}-kurtarma-kodlari`);
  await page.getByLabel("Kodları güvenli bir yere kaydettim").check();
  await page.getByRole("button", { name: "Devam et" }).click();
  return { secret, codes };
}

// 1) Yönetici: giriş sayfası, 2FA kurulumu, panel
const { ctx: adminCtx, page: admin } = await newPage();
await admin.goto(server, { waitUntil: "load" });
await admin.getByRole("button", { name: "Giriş yap" }).waitFor();
await shot(admin, "01-giris");
await login(admin, adminUser, "yanlis-parola-deneme");
await admin.getByText("Kullanıcı adı, parola ya da kod hatalı").waitFor();
await shot(admin, "02-hatali-giris");
await admin.getByLabel("Parola", { exact: true }).fill(adminPassword);
await admin.getByRole("button", { name: "Giriş yap" }).click();
const adminSecret = await enroll(admin, "03-yonetici");
await admin.getByText("Genel Bakış").first().waitFor();
await admin.waitForTimeout(1500);
await shot(admin, "04-panel-sunucu");

// 2) Kullanıcılar: yeni düzenleyici
await admin.goto(`${server}/#/kullanicilar`, { waitUntil: "load" });
await admin.getByRole("button", { name: "Kullanıcı ekle" }).click();
const dialog = admin.locator("dialog[open]");
await dialog.getByLabel("Kullanıcı adı").fill("ayse");
await dialog.getByLabel("Görünen ad (isteğe bağlı)").fill("Ayşe Yılmaz");
await dialog.getByRole("combobox").selectOption("editor");
const tempPassword = await dialog.getByRole("textbox", { name: /Geçici parola/ }).inputValue();
await shot(admin, "05-kullanici-ekle");
await dialog.getByRole("button", { name: "Oluştur", exact: true }).click();
await admin.getByText("Yalnızca bir kez gösterilir").waitFor();
await shot(admin, "06-gecici-parola");
await admin.locator("dialog[open]").getByRole("button", { name: "Kapat", exact: true }).click();
await admin.waitForTimeout(800);
await shot(admin, "07-kullanicilar");

// 3) Yeni kullanıcının ilk girişi: 2FA + zorunlu parola değişimi
const { ctx: userCtx, page: user } = await newPage("dark");
await login(user, "ayse", tempPassword);
await enroll(user, "08-ayse");
await user.getByText("Parolanızı değiştirin").waitFor();
await shot(user, "09-ayse-parola-degistir");
await user.getByLabel("Mevcut parola").fill(tempPassword);
await user.locator("input[autocomplete=new-password]").nth(0).fill("Yepyeni-Sifre-Degeri-2026");
await user.locator("input[autocomplete=new-password]").nth(1).fill("Yepyeni-Sifre-Degeri-2026");
await user.getByRole("button", { name: "Parolayı değiştir" }).click();
await user.getByText("Genel Bakış").first().waitFor();
await user.waitForTimeout(1200);
await shot(user, "10-ayse-panel-koyu");
// Düzenleyici Kullanıcılar menüsünü görmez
if (await user.getByRole("link", { name: "Kullanıcılar" }).count()) throw new Error("Düzenleyici 'Kullanıcılar' menüsünü görmemeli");

// 4) Yönetici: hesap ve cihazlar, ayarlar (sunucu kipi kartları)
await admin.goto(`${server}/#/hesap`, { waitUntil: "load" });
await admin.getByText("Cihazlarım (açık oturumlar)").waitFor();
await admin.waitForTimeout(800);
await shot(admin, "11-hesabim");
await admin.goto(`${server}/#/ayarlar`, { waitUntil: "load" });
await admin.getByText("Taşıma (başka bilgisayar ya da sunucu)").waitFor();
await admin.waitForTimeout(800);
await shot(admin, "12-ayarlar-sunucu");
await admin.goto(`${server}/#/sistem`, { waitUntil: "load" });
await admin.waitForTimeout(1500);
await shot(admin, "13-sistem-durumu-sunucu");

// 5) Çıkış: oturum kapanır, giriş ekranına dönülür
await admin.getByRole("button", { name: "Hesap menüsü" }).click();
await admin.getByRole("button", { name: "Çıkış yap" }).click();
await admin.getByRole("button", { name: "Giriş yap" }).waitFor();
const cookies = await adminCtx.cookies();
if (cookies.some((c) => c.name === "pcc_session")) throw new Error("Çıkıştan sonra oturum çerezi kalmamalı");

await adminCtx.close();
await userCtx.close();
await browser.close();
if (process.env.SECRET_OUT) writeFileSync(process.env.SECRET_OUT, JSON.stringify({ admin: adminSecret.secret }), "utf8");
if (errors.length || cspViolations.length) {
  console.error(`Sayfa hataları:\n${errors.join("\n")}\nCSP ihlalleri:\n${cspViolations.join("\n")}`);
  process.exit(1);
}
console.log(`OK: sunucu arayüzü uçtan uca · 13+ ekran görüntüsü → ${outDir}`);
