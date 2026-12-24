// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/**
 * İlk açılış karşılaması: hiç projesi olmayan yeni kurulumda bir kez açılır; dili ve kullanım amacını sorar, Kurulum
 * sayfasına götürür (ikinci bir kurulum akışı yazılmaz). Amaç seçildiği an kaydedilir (dil değişince sayfa
 * yenilenir) ve menü ona göre sadeleşir (`navLayout.ts`).
 * Kapatılınca bu bilgisayarda bir daha açılmaz; ana sayfadaki "İlk adımlarınız" oradan sürer. Sunucuda yalnız yöneticiye.
 */
import { useState } from "react";
import { useNavigate } from "react-router";
import { persistLanguage, useProjects } from "@/api/hooks";
import { isAdmin, useAuth } from "@/features/auth/context";
import { LANG, LANGS, type Lang, switchLanguage } from "@/i18n/lang";
import { tr } from "@/i18n/tr";
import { setFirstSteps, useWorkspaceValue } from "@/lib/workspace";
import { choosePurposes } from "@/navLayout";
import { PurposePicker } from "./PurposePicker";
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
  const purposes = useWorkspaceValue("purposes");
  // Yalnız proje listesi gerçekten boş geldiyse (okunamadıysa ya da yükleniyorsa değil).
  const open = !dismissed && isAdmin(auth) && projects.isSuccess && projects.data.length === 0;
  const close = () => {
    markSeen();
    setDismissed(true);
    setFirstSteps("acik");
  };
  const start = (to: string) => {
    close();
    navigate(to);
  };
  return (
    <Dialog open={open} onClose={close} title={w.title}
      footer={
        <>
          <Button variant="ghost" onClick={close}>{w.later}</Button>
          {/* İki yol eşit durur: biri öne çıkarılmaz. */}
          <Button onClick={() => start("/kurulum?yontem=asistan")}>{tr.setup.assistant.entry}</Button>
          <Button onClick={() => start("/kurulum")}>{w.start}</Button>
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
      <div className="mt-4">
        <PurposePicker title={w.purposeTitle} hint={w.purposeHint} value={purposes} onChange={choosePurposes} />
      </div>
      <p className="mt-3 text-xs text-muted">{w.note}</p>
    </Dialog>
  );
}
