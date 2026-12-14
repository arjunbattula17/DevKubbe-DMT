// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Kurallar: kütüphane (güvenilirlikle), Kural Laboratuvarı ve dedektör kataloğu. */
import { BookOpen, FlaskConical, Puzzle, RefreshCw, Wifi } from "lucide-react";
import { useMemo, useState } from "react";
import { useNavigate } from "react-router";
import { actions, useAction, useRuleEngine, useRules } from "@/api/hooks";
import type { DetectorInfo, JsonSchemaProp } from "@/api/types";
import { severityTone, UnavailableBadge } from "@/components/status";
import { Badge, Button, Card, EmptyState, ErrorNote, Input, Page, PageHeader, RowOpen, Select, Spinner, Table, Tabs, Td } from "@/components/ui";
import { tr } from "@/i18n/tr";
import { cn } from "@/lib/cn";
import { useTabParam } from "@/lib/useTabParam";
import { RuleLab } from "./RuleLab";
import { formatValue, ReliabilityBadge } from "./shared";

const TABS = [
  { key: "kutuphane", label: tr.rules.tabs.library, icon: BookOpen },
  { key: "laboratuvar", label: tr.rules.tabs.lab, icon: FlaskConical },
  { key: "dedektorler", label: tr.rules.tabs.detectors, icon: Puzzle },
] as const;

function EngineStatus() {
  const engine = useRuleEngine();
  const rerun = useAction(() => actions.post("/api/rule-engine/suite"), [["ruleEngine"], ["health"]]);
  const s = engine.data?.suite;
  if (!s) return null;
  return (
    <div className="flex items-center gap-2">
      <Badge tone={s.failed ? "bad" : "ok"} title={s.failed ? tr.rules.engineFailed(s.failed) : undefined}>
        {tr.rules.engine(s.engine_version, s.passed, s.total)}
      </Badge>
      <Button size="sm" variant="ghost" icon={<RefreshCw className="size-3.5" />} busy={rerun.isPending} onClick={() => rerun.mutate(undefined)}>
        {tr.rules.rerunSuite}
      </Button>
    </div>
  );
}

function Library() {
  const rules = useRules();
  const navigate = useNavigate();
  const [q, setQ] = useState("");
  const [rel, setRel] = useState("");
  const c = tr.rules.columns;
  const rows = useMemo(() => {
    const needle = q.trim().toLocaleLowerCase("tr");
    return (rules.data ?? []).filter((r) =>
      (!rel || r.reliability === rel) &&
      (!needle || r.rule_key.toLocaleLowerCase("tr").includes(needle) || r.name_tr.toLocaleLowerCase("tr").includes(needle)));
  }, [rules.data, q, rel]);
  if (rules.isLoading) return <Spinner />;
  // Okuma hatası "kütüphane boş" gibi gösterilmez.
  if (rules.error) return <ErrorNote error={rules.error} />;
  if (!rules.data?.length) {
    return (
      <Card>
        <EmptyState
          icon={<BookOpen className="size-8" />}
          title={tr.rules.emptyTitle}
          hint={tr.rules.emptyHint}
          action={<Button onClick={() => navigate("/stratejiler")}>{tr.rules.goStrategies}</Button>}
        />
      </Card>
    );
  }
  return (
    <Card>
      <div className="mb-3 flex flex-wrap gap-2">
        <div className="w-72"><Input placeholder={tr.rules.search} aria-label={tr.rules.search} value={q} onChange={(e) => setQ(e.target.value)} /></div>
        <div className="w-48">
          <Select value={rel} onChange={(e) => setRel(e.target.value)} aria-label={c.reliability}>
            <option value="">{tr.rules.all}</option>
            {Object.entries(tr.rules.reliability).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </Select>
        </div>
      </div>
      <Table head={[c.id, c.name, c.category, c.severity, c.risk, c.detector, c.reliability, c.tests, c.usedIn]}>
        {rows.map((r) => (
          <tr key={r.rule_version_id} className="cursor-pointer hover:bg-panel-2" onClick={() => navigate(`/kurallar/${r.rule_key}`)}>
            <Td className="whitespace-nowrap font-mono text-xs">{r.rule_key}</Td>
            <Td className="font-medium"><RowOpen onOpen={() => navigate(`/kurallar/${r.rule_key}`)}>{r.name_tr}</RowOpen></Td>
            <Td>{tr.labels.category[r.category] ?? r.category}</Td>
            <Td><Badge tone={severityTone(r.severity)}>{tr.labels.severity[r.severity] ?? r.severity}</Badge></Td>
            <Td><Badge tone={r.risk === "C" ? "bad" : r.risk === "B" ? "warn" : "neutral"}>{tr.labels.risk[r.risk] ?? r.risk}</Badge></Td>
            <Td>
              <span className="flex items-center gap-1.5 whitespace-nowrap text-xs" title={r.detector_type}>
                {tr.rules.detectorNames[r.detector_type] ?? r.detector_type}
                {!r.executable && <UnavailableBadge title={tr.rules.notExecutableHint} />}
              </span>
            </Td>
            <Td><ReliabilityBadge value={r.reliability} title={r.last_test?.reason_tr} /></Td>
            <Td className="tabular whitespace-nowrap">
              {r.last_test ? `${r.last_test.passed}/${r.last_test.total}` : r.test_count ? String(r.test_count) : tr.rules.noTests}
              {r.last_test && !r.last_test.current_engine && <Badge tone="warn" className="ml-1" title={tr.rules.oldEngine}>{"!"}</Badge>}
            </Td>
            <Td className="text-xs">{r.used_in.map((u) => u.split(":")[0]).join(", ") || tr.common.dash}</Td>
          </tr>
        ))}
      </Table>
    </Card>
  );
}

function propType(p: JsonSchemaProp): string {
  if (p.enum) return p.enum.map(String).join(" | ");
  if (p.type) return p.type;
  if (p.anyOf) return p.anyOf.map((x) => x.type ?? "?").filter((t) => t !== "null").join(" | ");
  return p.$ref ? p.$ref.split("/").pop() ?? "" : "";
}

function DetectorCard({ d }: { d: DetectorInfo }) {
  const props = Object.entries(d.params_schema?.properties ?? {});
  const required = new Set(d.params_schema?.required ?? []);
  return (
    <div className={cn("rounded-lg border border-line p-3", !d.executable && "opacity-70")}>
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-sm font-medium">{tr.rules.detectorNames[d.type] ?? d.type}</span>
        <span className="font-mono text-xs text-muted">{d.type}</span>
        {!d.executable ? <UnavailableBadge title={tr.rules.notExecutableHint} />
          : d.disabled_tr ? <Badge title={d.disabled_tr}>{tr.rules.aiOff}</Badge>
          : <Badge tone="ok">{tr.rules.executable}</Badge>}
        {d.network && <Badge tone="info"><Wifi className="size-3" />{tr.rules.network}</Badge>}
        {d.suite_cases > 0 && <Badge>{tr.rules.suiteCases(d.suite_cases)}</Badge>}
      </div>
      <p className="mt-1 text-sm text-muted">{d.description_tr}</p>
      {props.length > 0 ? (
        <details className="mt-2">
          <summary className="cursor-pointer text-xs text-muted">{tr.rules.params}</summary>
          <ul className="mt-1 space-y-0.5 font-mono text-caption">
            {props.map(([name, p]) => (
              <li key={name}>
                <span className="font-medium">{name}</span>
                {`: ${propType(p)}`}
                {required.has(name) && <span className="text-warn">{` (${tr.rules.required})`}</span>}
                {p.default !== undefined && <span className="text-muted">{` · ${tr.rules.defaultValue}: ${formatValue(p.default)}`}</span>}
              </li>
            ))}
          </ul>
        </details>
      ) : (
        !d.executable && <p className="mt-2 text-xs text-muted">{tr.rules.noParams}</p>
      )}
    </div>
  );
}

function Detectors() {
  const engine = useRuleEngine();
  if (!engine.data) return engine.error ? <ErrorNote error={engine.error} /> : <Spinner />;
  return (
    <Card>
      <p className="mb-3 text-sm text-muted">{tr.rules.detectorsIntro}</p>
      <div className="grid gap-3 md:grid-cols-2">
        {engine.data.detectors.map((d) => <DetectorCard key={d.type} d={d} />)}
      </div>
    </Card>
  );
}

const TAB_KEYS = TABS.map((t) => t.key);

export function RulesPage() {
  const [tab, setTab] = useTabParam(TAB_KEYS, "kutuphane");
  return (
    <Page>
      <PageHeader title={tr.rules.title} subtitle={tr.rules.subtitle} actions={<EngineStatus />} />
      <Tabs
        items={TABS.map((t) => ({ key: t.key, label: <><t.icon className="size-4" />{t.label}</> }))}
        value={tab}
        onChange={setTab}
      />
      {tab === "kutuphane" && <Library />}
      {tab === "laboratuvar" && <RuleLab />}
      {tab === "dedektorler" && <Detectors />}
    </Page>
  );
}
