// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/**
 * İlk açılış karşılaması (2026-12-10): hiç projesi olmayan yeni kurulumda bir kez açılır, üç adımı anlatır ve Kurulum
 * sayfasına götürür (sihirbazın kendisi Kurulum'dur; burada ikinci bir kurulum akışı yazılmaz). "Daha sonra" bu
 * bilgisayarda bir daha göstermez. Sunucuda yalnız yöneticiye (proje ekleme yönetici işidir).
 */
import { FolderPlus, Radar, SearchCheck } from "lucide-react";
import { useState } from "react";
import { useNavigate } from "react-router";
import { persistLanguage, useProjects } from "@/api/hooks";
import { isAdmin, useAuth } from "@/features/auth/context";
import { LANG, LANGS, type Lang, switchLanguage } from "@/i18n/lang";
import { tr } from "@/i18n/tr";
import { Button, Dialog, Select } from "./ui";

const KEY = "pcc.karsilama.goruldu";
const w = tr.welcome;

function seen(): boolean {
  try {
    return window.localStorage.getItem(KEY) === "1";
  } catch {
    return true; // depo kapalıysa her açılışta sormak can sıkar: gösterilmez
  }
}

function markSeen() {
  try {
    window.localStorage.setItem(KEY, "1");
  } catch {
    // Depo kapalı: yalnız bu oturumda kapalı kalır.
  }
}

export function WelcomeDialog() {
  const auth = useAuth();
  const projects = useProjects();
  const navigate = useNavigate();
  const [dismissed, setDismissed] = useState(seen);
  // Yalnız proje listesi gerçekten boş geldiyse (okunamadıysa ya da yükleniyorsa değil).
  const open = !dismissed && isAdmin(auth) && projects.isSuccess && projects.data.length === 0;
  const close = () => {
    markSeen();
    setDismissed(true);
  };
  const start = () => {
    close();
    navigate("/kurulum");
  };
  const steps = [
    { icon: FolderPlus, title: w.steps.folder, text: w.steps.folderText },
    { icon: SearchCheck, title: w.steps.gsc, text: w.steps.gscText },
    { icon: Radar, title: w.steps.crawl, text: w.steps.crawlText },
  ];
  return (
    <Dialog open={open} onClose={close} title={w.title}
      footer={
        <>
          <Button variant="ghost" onClick={close}>{w.later}</Button>
          <Button variant="primary" onClick={start}>{w.start}</Button>
        </>
      }>
      {/* Faz 91: ilk açılışta dil seçimi (değişince sayfa yeniden yüklenir, karşılama seçilen dilde yeniden açılır). */}
      <label className="mb-3 flex items-center justify-end gap-2 text-xs text-muted">
        {tr.settings.language}
        <Select className="w-40" aria-label={tr.settings.language} value={LANG}
          onChange={(e) => { if (e.target.value !== LANG) switchLanguage(e.target.value as Lang, persistLanguage); }}>
          {LANGS.map((l) => <option key={l} value={l}>{tr.settings.languages[l]}</option>)}
        </Select>
      </label>
      <p className="text-sm text-muted">{w.intro}</p>
      <ol className="mt-4 grid gap-3">
        {steps.map((s, i) => (
          <li key={s.title} className="flex items-start gap-3 rounded-lg border border-line bg-panel-2 px-3 py-2.5">
            <span className="grid size-7 shrink-0 place-items-center rounded-full bg-accent-soft text-xs font-semibold text-accent">{i + 1}</span>
            <div className="min-w-0">
              <p className="flex items-center gap-1.5 text-sm font-medium"><s.icon className="size-4 text-accent" aria-hidden />{s.title}</p>
              <p className="text-xs text-muted">{s.text}</p>
            </div>
          </li>
        ))}
      </ol>
      <p className="mt-3 text-xs text-muted">{w.note}</p>
    </Dialog>
  );
}
