// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/** Denetim kaydı etiketleri: Denetim sayfası ve proje Kayıtlar sekmesi ortak kullanır. */
import { tr } from "@/i18n/tr";
import { LOCALE } from "@/i18n/lang";

const a = tr.audit;

/** İşlem kodunun ilk parçası Türkçe türe çevrilir (ör. "crawl.start" → "Tarama"); kodun kendisi ipucunda kalır. */
export function actionKind(action: string): string {
  const head = action.split(".")[0] ?? action;
  return a.categories[head] ?? head;
}

/** Süzgeç seçenekleri: başka bir türün uzantısı olan önekler (ör. "projects" ← "project") ayrıca listelenmez,
 *  çünkü sunucu öneke göre süzer ve kısa önek onları zaten kapsar. */
export const AUDIT_FILTERS = Object.entries(a.categories)
  .filter(([k]) => !Object.keys(a.categories).some((other) => other !== k && k.startsWith(other)))
  .sort((x, y) => x[1].localeCompare(y[1], LOCALE));

/** Masaüstündeki varsayılan "kullanici"/"pcc"/"sistem" adları türün yanında tekrar yazılmaz. */
const DEFAULT_ACTORS = new Set(["kullanici", "pcc", "sistem"]);

export function actorText(type: string, actor: string): string {
  const kind = a.actor[type] ?? type;
  return DEFAULT_ACTORS.has(actor) ? kind : `${kind} · ${a.actorNames[actor] ?? actor}`;
}
