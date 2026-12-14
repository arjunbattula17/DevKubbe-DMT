// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Kurulum önerisi penceresi ve "yapay zeka bağla" penceresi (kendi komut satırını ekle / kaldır). */
import { Copy, Trash2 } from "lucide-react";
import { useState } from "react";
import { Button, Dialog, ErrorNote, Field, Input } from "@/components/ui";
import { tr } from "@/i18n/tr";
import type { TerminalTool } from "./api";
import { ToolChip } from "./Launcher";

const t = tr.terminal;

export function InstallDialog({ tool, onClose }: { tool: TerminalTool | null; onClose: () => void }) {
  const [copied, setCopied] = useState(false);
  const copy = async () => {
    if (!tool?.hint) return;
    await navigator.clipboard.writeText(tool.hint);
    setCopied(true);
    setTimeout(() => setCopied(false), 1500);
  };
  return (
    <Dialog open={tool !== null} onClose={onClose} title={tool ? t.install.title(tool.label) : ""}
      footer={<Button onClick={onClose}>{t.install.close}</Button>}>
      {tool && (
        <div className="space-y-3 text-sm">
          <div className="flex items-center gap-2"><ToolChip tool={tool} /><span>{tool.description}</span></div>
          <p>{t.install.notFound(tool.label)}</p>
          {tool.hint ? (
            <>
              <p className="text-muted">{t.install.howto}</p>
              <div className="trm-code">
                <code>{tool.hint}</code>
                <Button size="sm" variant="ghost" icon={<Copy className="size-3.5" />} onClick={() => void copy()}>
                  {copied ? t.install.copied : t.install.copy}
                </Button>
              </div>
              <p className="text-muted">{t.install.afterInstall}</p>
            </>
          ) : (
            <p className="text-muted">{t.install.noHint}</p>
          )}
        </div>
      )}
    </Dialog>
  );
}

export function ConnectDialog({ open, onClose, custom, busy, error, onAdd, onRemove }: {
  open: boolean;
  onClose: () => void;
  custom: TerminalTool[];
  busy: boolean;
  error: unknown;
  /** Eklendiyse `true`: alanlar yalnız o zaman temizlenir (hata görülünce yazılan ad/komut kaybolmasın). */
  onAdd: (label: string, command: string) => Promise<boolean>;
  onRemove: (tool: TerminalTool) => void;
}) {
  const [label, setLabel] = useState("");
  const [command, setCommand] = useState("");
  const ready = label.trim().length > 0 && command.trim().length > 0;
  const submit = () => {
    if (!ready || busy) return;
    void onAdd(label.trim(), command.trim()).then((ok) => {
      if (!ok) return;
      setLabel("");
      setCommand("");
    });
  };
  return (
    <Dialog open={open} onClose={onClose} title={t.connect.title} footer={<Button onClick={onClose}>{t.connect.close}</Button>}>
      <div className="space-y-4 text-sm">
        <p className="text-muted">{t.connect.intro}</p>
        <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); submit(); }}>
          <Field label={t.connect.name} hint={t.connect.nameHint}>
            <Input value={label} maxLength={40} onChange={(e) => setLabel(e.target.value)} placeholder={t.connect.namePlaceholder} />
          </Field>
          <Field label={t.connect.command} hint={t.connect.commandHint}>
            <Input value={command} maxLength={400} onChange={(e) => setCommand(e.target.value)} placeholder={t.connect.commandPlaceholder} className="font-mono" />
          </Field>
          <ErrorNote error={error} />
          <Button type="submit" variant="primary" busy={busy} disabled={!ready}>{t.connect.add}</Button>
        </form>
        {custom.length > 0 && (
          <div>
            <h3 className="mb-1.5 text-xs font-semibold uppercase tracking-wide text-muted">{t.connect.listTitle}</h3>
            <ul className="space-y-1.5">
              {custom.map((tool) => (
                <li key={tool.id} className="flex items-center gap-2 rounded-lg border border-line px-2.5 py-1.5">
                  <ToolChip tool={tool} size="sm" />
                  <div className="min-w-0 flex-1">
                    <div className="truncate font-medium">{tool.label}</div>
                    <div className="truncate font-mono text-xs text-muted">{tool.description}</div>
                  </div>
                  {!tool.available && <span className="text-xs text-warn">{t.launcher.missing}</span>}
                  <Button size="sm" variant="ghost" icon={<Trash2 className="size-3.5" />} aria-label={t.connect.remove(tool.label)} onClick={() => onRemove(tool)} />
                </li>
              ))}
            </ul>
          </div>
        )}
      </div>
    </Dialog>
  );
}
