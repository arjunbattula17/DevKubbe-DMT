// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
// Önce: animasyon kalitesi ve kaldığı sayfa (yönlendirici App ile kurulur, ilk adresi o an okur).
import "./boot";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { App } from "./App";
import "./styles.css";

// İlk boyamada tema titremesini önle: sistem koyu temadaysa hemen uygula (ayar yüklenince kesinleşir).
// Tema kararı (2026-12-10): arayüz her zaman koyu HUD; açık tema seçeneği kaldırıldı.
document.documentElement.classList.add("dark");

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
