// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
// Tanı: CDP ile açık uygulama penceresinin ekran görüntüsü, adresi ve görünen metni (deneme kipinde).
import { chromium } from "playwright";

const browser = await chromium.connectOverCDP(`http://127.0.0.1:${process.env.CDP_PORT ?? "9333"}`);
const page = browser.contexts()[0].pages()[0];
await page.screenshot({ path: process.env.OUT ?? "cdp-peek.png" });
console.log(page.url());
console.log((await page.locator("body").innerText()).slice(0, 800));
await browser.close();
