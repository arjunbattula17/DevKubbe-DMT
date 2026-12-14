// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Kurulum > Araçlar: bu bilgisayarda hangi araçlar kurulu (yalnız varlık ölçülür; araçlar çalıştırılmaz) ve GitHub
 * belirteci. Hiçbiri zorunlu değildir. */
import { useCore } from "@/api/core";
import type { SetupStatus } from "@/api/types";
import { Badge, Button } from "@/components/ui";
import { GitHubCard } from "@/features/system/GitHubCard";
import { tr } from "@/i18n/tr";

const s = tr.setup.tools;

const TOOLS = [
  { key: "git", name: s.git, why: s.gitWhy, url: "https://git-scm.com/download/win" },
  { key: "claude", name: s.claude, why: s.claudeWhy, url: "https://claude.com/product/claude-code" },
  { key: "chrome", name: s.chrome, why: s.chromeWhy, url: "https://www.google.com/chrome/" },
  { key: "ollama", name: s.ollama, why: s.ollamaWhy, url: "https://ollama.com/download" },
] as const;

export function ToolsStep({ status }: { status: SetupStatus | undefined }) {
  const { bridge } = useCore();
  return (
    <>
      <p className="text-sm">{s.intro}</p>
      <ul className="divide-y divide-line rounded-lg border border-line">
        {TOOLS.map((t) => {
          const found = status?.tools[t.key]?.found;
          return (
            <li key={t.key} className="flex flex-wrap items-center justify-between gap-2 px-3 py-2 text-sm">
              <div className="min-w-0">
                <div className="font-medium">{t.name}</div>
                <div className="text-xs text-muted">{t.why}</div>
              </div>
              <div className="flex items-center gap-2">
                {found === undefined ? <Badge>{tr.common.dash}</Badge> : <Badge tone={found ? "ok" : "warn"}>{found ? s.found : s.missing}</Badge>}
                {found === false && <Button size="sm" onClick={() => void bridge?.openUrl(t.url)}>{s.get}</Button>}
              </div>
            </li>
          );
        })}
      </ul>
      <p className="text-xs text-muted">{s.measuredNote}</p>
      <GitHubCard />
    </>
  );
}
