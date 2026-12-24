// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Gömülü sohbet olmadan kurulum: istemi kopyala, yardımcının verdiği planı yapıştır. Önizleme ve onay aynıdır. */
import { useId } from "react";
import { Button, ErrorNote, Textarea } from "@/components/ui";
import { tr } from "@/i18n/tr";
import { MAX_PLAN_CHARS, useAssistantPrompt } from "./api";
import { CopyButton } from "./CopyButton";

const a = tr.setup.assistant.paste;

export function PastePlan({ text, busy, error, onText, onCheck }: {
  text: string;
  busy: boolean;
  error: unknown;
  onText: (text: string) => void;
  onCheck: () => void;
}) {
  const id = useId();
  const prompt = useAssistantPrompt(true);
  return (
    <ol className="space-y-5">
      <li className="space-y-2">
        <h3 className="text-sm font-semibold">{a.copyTitle}</h3>
        <p className="text-sm text-muted">{a.copyHint}</p>
        <CopyButton text={prompt.data?.text} busy={prompt.isLoading} label={a.copy} />
        <ErrorNote error={prompt.error} />
      </li>
      <li className="space-y-2">
        <h3 className="text-sm font-semibold"><label htmlFor={id}>{a.label}</label></h3>
        <p className="text-sm text-muted">{a.hint}</p>
        <Textarea id={id} rows={6} className="w-full font-mono text-xs" value={text} maxLength={MAX_PLAN_CHARS} spellCheck={false}
          onChange={(e) => onText(e.target.value)} />
        <Button busy={busy} disabled={!text.trim()} onClick={onCheck}>{a.check}</Button>
        <ErrorNote error={error} />
      </li>
    </ol>
  );
}
