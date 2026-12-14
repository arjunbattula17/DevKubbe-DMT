// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Kural Laboratuvarı: bir kuralı ya da stratejiyi tek bir sayfa (adres, yapıştırılmış HTML, hazır örnek) üzerinde dener. */
import { ChevronDown, ChevronRight, Play } from "lucide-react";
import { useState } from "react";
import { useSearchParams } from "react-router";
import { actions, useAction, useProjects, useRuleEngine, useRules, useStrategies } from "@/api/hooks";
import type { LabResult, LabRuleResult, PageSummary, RuleStatus } from "@/api/types";
import { Badge, Button, Card, ErrorNote, Field, Input, Segmented, Select, Textarea } from "@/components/ui";
import { CodeEditor } from "@/features/strategies/CodeEditor";
import { tr } from "@/i18n/tr";
import { OutcomeView, RuleStatusBadge } from "./shared";

type Source = "url" | "html" | "fixture";
type Mode = "strategy" | "rule" | "custom";
const STATUS_ORDER: RuleStatus[] = ["FAIL", "ERROR", "WARN", "SKIPPED", "NOT_APPLICABLE", "PASS"];
const CUSTOM_TEMPLATE = `id: DENEME-001
name: Title uzunluğu uygun
severity: medium
detector: {type: text_length, params: {source: title, pass: [30, 65], warn: [20, 75]}}
`;

function Summary({ p }: { p: PageSummary }) {
  const s = tr.rules.lab.summary;
  const rows: [string, string][] = [
    [s.title, p.title ? `${p.title} (${p.title_length})` : tr.common.dash],
    [s.description, p.meta_description ?? tr.common.dash],
    [s.h1, p.h1.map((h) => h || tr.rules.lab.emptyValue).join(" | ") || tr.common.dash],
    [s.canonical, p.canonical.join(", ") || tr.common.dash],
    [s.robots, p.robots ?? tr.common.dash],
    [s.lang, p.lang ?? tr.common.dash],
    [s.mainContent, p.main_content ?? tr.common.dash],
    [s.words, String(p.word_count)],
    [s.links, tr.rules.lab.linksValue(p.links.internal, p.links.external)],
    [s.images, tr.rules.lab.imagesValue(p.images.total, p.images.missing_alt)],
    [s.schema, p.schema_types.join(", ") || tr.common.dash],
  ];
  if (p.jsonld_errors.length) rows.push([s.jsonldErrors, p.jsonld_errors.join("; ")]);
  return (
    <dl className="grid gap-x-6 gap-y-1.5 text-sm md:grid-cols-2">
      {rows.map(([k, v]) => (
        <div key={k} className="flex gap-3">
          <dt className="w-36 shrink-0 text-muted">{k}</dt>
          <dd className="min-w-0 break-words">{v}</dd>
        </div>
      ))}
    </dl>
  );
}

function ResultRow({ r }: { r: LabRuleResult }) {
  const [open, setOpen] = useState(r.status === "FAIL" || r.status === "ERROR");
  return (
    <div className="rounded-lg border border-line">
      <button type="button" className="flex w-full items-start gap-2 px-3 py-2 text-left hover:bg-panel-2" onClick={() => setOpen(!open)}>
        {open ? <ChevronDown className="mt-0.5 size-4 shrink-0 text-muted" /> : <ChevronRight className="mt-0.5 size-4 shrink-0 text-muted" />}
        <RuleStatusBadge status={r.status} />
        <span className="font-mono text-xs leading-5 text-muted">{r.rule}</span>
        <span className="min-w-0 flex-1 text-sm">
          <span className="font-medium">{r.name}</span>
          <span className="block text-muted">{r.message}</span>
        </span>
        <span className="tabular text-xs text-muted">{tr.rules.lab.took(Math.round(r.duration_ms))}</span>
      </button>
      {open && (
        <div className="space-y-2 border-t border-line px-3 py-2">
          <OutcomeView o={r} />
          {r.recommendation && <p className="text-sm"><span className="font-medium">{`${tr.rules.lab.recommendation}: `}</span>{r.recommendation}</p>}
        </div>
      )}
    </div>
  );
}

function Result({ res }: { res: LabResult }) {
  const l = tr.rules.lab;
  const f = res.fetch;
  return (
    <div className="space-y-3">
      {f && (
        <div className="rounded-lg bg-panel-2 px-3 py-2 text-xs">
          <div className="font-mono">{f.final_url}</div>
          <div className="text-muted">{l.fetchInfo(f.status, f.elapsed_ms, Math.round(f.size / 1024))}</div>
          {f.redirects.length > 0 && <div className="text-muted">{`${l.redirects}: ${f.redirects.map(([c, u]) => `${c} → ${u}`).join(" · ")}`}</div>}
        </div>
      )}
      {!res.ok && <ErrorNote error={new Error(res.error)} />}
      {res.ok && res.results && res.page && (
        <>
          <div className="flex flex-wrap items-center gap-2 text-sm">
            <span className="font-medium">{res.rules_label}</span>
            {STATUS_ORDER.filter((s) => (res.counts?.[s] ?? 0) > 0).map((s) => (
              <span key={s} className="flex items-center gap-1"><RuleStatusBadge status={s} /><span className="tabular">{res.counts?.[s]}</span></span>
            ))}
            {res.context?.project && <Badge tone="info">{`${res.context.project}${res.context.page_type_name ? ` · ${res.context.page_type_name}` : ""}`}</Badge>}
            <span className="text-xs text-muted">{l.took(res.duration_ms ?? 0)}</span>
          </div>
          {!res.network && <p className="text-xs text-muted">{l.networkOff}</p>}
          {res.page.truncated && <p className="text-xs text-warn">{l.truncated}</p>}
          <details open className="rounded-lg border border-line">
            <summary className="cursor-pointer px-3 py-2 text-sm font-medium">{l.pageTitle}</summary>
            <div className="border-t border-line px-3 py-3"><Summary p={res.page} /></div>
          </details>
          <div className="space-y-2">
            {[...res.results].sort((a, b) => STATUS_ORDER.indexOf(a.status) - STATUS_ORDER.indexOf(b.status)).map((r) => <ResultRow key={r.rule} r={r} />)}
          </div>
        </>
      )}
    </div>
  );
}

export function RuleLab() {
  const [params] = useSearchParams();
  const engine = useRuleEngine();
  const projects = useProjects();
  const strategies = useStrategies();
  const library = useRules();
  const presetRule = params.get("kural");
  const [source, setSource] = useState<Source>("fixture");
  const [url, setUrl] = useState("");
  const [html, setHtml] = useState("");
  const [pageUrl, setPageUrl] = useState("");
  const [fixture, setFixture] = useState("blog-tam");
  const [projectId, setProjectId] = useState("");
  const [mode, setMode] = useState<Mode>(presetRule ? "rule" : "strategy");
  const [strategyKey, setStrategyKey] = useState(params.get("strateji") ?? "blog-makale");
  const [strategyVersion, setStrategyVersion] = useState("");
  const [ruleVersionId, setRuleVersionId] = useState(presetRule ?? "");
  const [ruleText, setRuleText] = useState(CUSTOM_TEMPLATE);
  // Hazır örnekler kurgusal adresler taşır: ağ kontrolü varsayılan olarak kapalı (başkasının sitesine istek gitmesin).
  const [network, setNetwork] = useState(false);
  const chooseSource = (next: Source) => {
    setSource(next);
    setNetwork(next === "url");
  };
  const [result, setResult] = useState<LabResult | null>(null);
  const l = tr.rules.lab;

  const run = useAction(() =>
    actions.post<LabResult>("/api/rule-lab/run", {
      source,
      url: source === "url" ? url : null,
      html: source === "html" ? html : null,
      page_url: source === "html" && pageUrl ? pageUrl : null,
      fixture: source === "fixture" ? fixture : null,
      project_id: projectId ? Number(projectId) : null,
      strategy_key: mode === "strategy" ? strategyKey : null,
      strategy_version: mode === "strategy" && strategyVersion ? strategyVersion : null,
      rule_version_id: mode === "rule" && ruleVersionId ? Number(ruleVersionId) : null,
      rule_text: mode === "custom" ? ruleText : null,
      network,
    }));
  const versions = strategies.data?.find((s) => s.key === strategyKey)?.versions ?? [];

  return (
    <div className="grid gap-4 xl:grid-cols-[26rem_1fr]">
      <Card title={tr.rules.tabs.lab}>
        <div className="space-y-4">
          <p className="text-xs text-muted">{l.intro}</p>
          <Field label={l.source}>
            <div><Segmented value={source} options={l.sources as Record<Source, string>} onChange={chooseSource} /></div>
          </Field>
          {source === "url" && (
            <Field label={l.url} hint={l.urlHint}>
              <Input className="font-mono text-xs" placeholder={"https://"} value={url} onChange={(e) => setUrl(e.target.value)} />
            </Field>
          )}
          {source === "html" && (
            <>
              <Field label={l.html}>
                <Textarea className="min-h-40 font-mono text-xs" value={html} onChange={(e) => setHtml(e.target.value)} />
              </Field>
              <Field label={l.pageUrl} hint={l.pageUrlHint}>
                <Input className="font-mono text-xs" placeholder={"https://"} value={pageUrl} onChange={(e) => setPageUrl(e.target.value)} />
              </Field>
            </>
          )}
          {source === "fixture" && (
            <Field label={l.fixture} hint={engine.data?.fixtures.find((x) => x.name === fixture)?.description ?? undefined}>
              <Select value={fixture} onChange={(e) => setFixture(e.target.value)}>
                {(engine.data?.fixtures ?? []).map((x) => <option key={x.name} value={x.name}>{tr.rules.fixtureNames[x.name] ?? x.name}</option>)}
              </Select>
            </Field>
          )}
          <Field label={l.project} hint={l.projectHint}>
            <Select value={projectId} onChange={(e) => setProjectId(e.target.value)}>
              <option value="">{l.noProject}</option>
              {(projects.data ?? []).map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
            </Select>
          </Field>
          <Field label={l.rules}>
            <div><Segmented value={mode} options={l.ruleModes as Record<Mode, string>} onChange={setMode} /></div>
          </Field>
          {mode === "strategy" && (
            <div className="grid grid-cols-2 gap-2">
              <Field label={l.strategy}>
                <Select value={strategyKey} onChange={(e) => { setStrategyKey(e.target.value); setStrategyVersion(""); }}>
                  {(strategies.data ?? []).map((s) => <option key={s.key} value={s.key}>{s.name}</option>)}
                </Select>
              </Field>
              <Field label={l.version}>
                <Select value={strategyVersion} onChange={(e) => setStrategyVersion(e.target.value)}>
                  <option value="">{l.latest}</option>
                  {versions.map((v) => <option key={v.version} value={v.version}>{`${v.version} · ${tr.strategies.status[v.status]}`}</option>)}
                </Select>
              </Field>
            </div>
          )}
          {mode === "rule" && (
            <Field label={l.rule}>
              <Select value={ruleVersionId} onChange={(e) => setRuleVersionId(e.target.value)}>
                <option value="">{tr.common.dash}</option>
                {(library.data ?? []).map((r) => <option key={r.rule_version_id} value={r.rule_version_id}>{`${r.rule_key} · ${r.name_tr}`}</option>)}
              </Select>
            </Field>
          )}
          {mode === "custom" && (
            <Field label={l.rule} hint={l.customHint}>
              <CodeEditor value={ruleText} onChange={setRuleText} format="yaml" height="12rem" />
            </Field>
          )}
          <label className="flex items-center gap-2 text-sm">
            <input type="checkbox" checked={network} onChange={(e) => setNetwork(e.target.checked)} />
            {l.network}
          </label>
          <Button variant="primary" icon={<Play className="size-4" />} busy={run.isPending} onClick={() => run.mutate(undefined, { onSuccess: setResult })}>
            {l.run}
          </Button>
          <ErrorNote error={run.error} />
        </div>
      </Card>
      <Card title={l.resultTitle}>
        {result ? <Result res={result} /> : <p className="text-sm text-muted">{l.emptyResult}</p>}
      </Card>
    </div>
  );
}
