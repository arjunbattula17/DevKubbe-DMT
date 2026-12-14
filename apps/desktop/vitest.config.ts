import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { defineConfig } from "vitest/config";

// Uygulama sürümü (Faz 46 sürüm el sıkışması): sunucunun istediği en eski sürümle karşılaştırılır.
const APP_VERSION = (JSON.parse(readFileSync(new URL("./package.json", import.meta.url), "utf8")) as { version: string }).version;

// Testlerdeki saatler Türkiye saatine göre yazıldı (arayüz sistemin saat dilimini kullanır: src/i18n/lang.ts).
process.env.TZ = "Europe/Istanbul";

export default defineConfig({
  define: { __APP_VERSION__: JSON.stringify(APP_VERSION) },
  resolve: {
    alias: { "@": fileURLToPath(new URL("./src", import.meta.url)) },
  },
  test: {
    environment: "jsdom",
    include: ["src/**/*.test.{ts,tsx}"],
    setupFiles: ["src/test-setup.ts"],
    env: { TZ: "Europe/Istanbul" },
  },
});
