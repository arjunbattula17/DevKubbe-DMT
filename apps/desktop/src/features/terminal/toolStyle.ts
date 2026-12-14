// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Terminal araçlarının görünüşü (renk + iki harfli rozet). Marka simgesi kullanılmaz; renkler yalnız ayırt etmek içindir. */
import type { ToolKind } from "./api";
import { LOCALE } from "@/i18n/lang";

interface Style {
  accent: string;
  mono: string;
}

const STYLES: Record<string, Style> = {
  claude: { accent: "#ff9d6b", mono: "CC" },
  codex: { accent: "#5eead4", mono: "CX" },
  gemini: { accent: "#8ab4ff", mono: "GM" },
  opencode: { accent: "#e5e7eb", mono: "OC" },
  qwen: { accent: "#b79cff", mono: "QW" },
  copilot: { accent: "#e08bff", mono: "CP" },
  amp: { accent: "#ff6b8b", mono: "AM" },
  aider: { accent: "#7dffa8", mono: "AD" },
  pwsh: { accent: "#6ea8ff", mono: "PS" },
  powershell: { accent: "#6ea8ff", mono: "PS" },
  cmd: { accent: "#d1d5db", mono: ">_" },
  gitbash: { accent: "#ff7a59", mono: "GB" },
  wsl: { accent: "#ffd45e", mono: "WL" },
};

const CUSTOM: Style = { accent: "#19f0ff", mono: "" };

export function toolStyle(id: string, label: string, kind: ToolKind): Style {
  const known = STYLES[id];
  if (known) return known;
  const letters = label.replace(/[^\p{L}\p{N}]/gu, "").slice(0, 2).toLocaleUpperCase(LOCALE);
  return { ...CUSTOM, mono: letters || (kind === "shell" ? ">_" : "AI") };
}
