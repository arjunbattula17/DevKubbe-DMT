// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** YAML/JSON düzenleyici (CodeMirror). Uygulamanın açık/koyu temasını izler; yerleşik metinleri Türkçedir. */
import { json } from "@codemirror/lang-json";
import { yaml } from "@codemirror/lang-yaml";
import CodeMirror, { EditorState } from "@uiw/react-codemirror";
import { useEffect, useMemo, useState } from "react";
import { tr } from "@/i18n/tr";

const turkishPhrases = EditorState.phrases.of(tr.codeEditor.phrases);

function useIsDark(): boolean {
  const [dark, setDark] = useState(() => document.documentElement.classList.contains("dark"));
  useEffect(() => {
    const obs = new MutationObserver(() => setDark(document.documentElement.classList.contains("dark")));
    obs.observe(document.documentElement, { attributes: true, attributeFilter: ["class"] });
    return () => obs.disconnect();
  }, []);
  return dark;
}

export function CodeEditor({ value, onChange, format, readOnly, height = "60vh" }: {
  value: string;
  onChange?: (v: string) => void;
  format: "yaml" | "json";
  readOnly?: boolean;
  height?: string;
}) {
  const dark = useIsDark();
  const extensions = useMemo(() => [format === "yaml" ? yaml() : json(), turkishPhrases], [format]);
  return (
    <div className="overflow-hidden rounded-lg border border-line text-ui">
      <CodeMirror
        value={value}
        height={height}
        theme={dark ? "dark" : "light"}
        readOnly={readOnly}
        editable={!readOnly}
        extensions={extensions}
        basicSetup={{ lineNumbers: true, foldGutter: true, highlightActiveLine: !readOnly }}
        onChange={(v) => onChange?.(v)}
      />
    </div>
  );
}
