// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/**
 * Yönlendirici kurulmadan önce çalışan açılış adımları (Faz 85). main.tsx bunu App'ten ÖNCE içe aktarır: hash
 * yönlendirici ilk adresi oluşturulurken okur, sonradan değiştirmek ana sayfanın (3B sahne) boşuna kurulmasına yol açar.
 * - Animasyon kalitesi kök öğeye ilk karede yazılır ("Kapalı" seçiliyse açılışta da hiçbir animasyon oynamaz).
 * - "Kaldığım sayfadan devam et" açıksa ve uygulama ana sayfadan açılıyorsa son sayfa adrese yazılır.
 */
import { LANG } from "@/i18n/lang";
import { applyMotionAttributes } from "@/lib/motion";
import { restoreTarget } from "@/lib/workspace";

applyMotionAttributes();
// index.html "tr" yazar; İngilizcede kalırsa CSS büyük harfi "SETTİNGS" yapar ve ekran okuyucu yanlış dilde okur.
document.documentElement.lang = LANG;

const target = restoreTarget(window.location.hash);
const atHome = () => ["", "#", "#/"].includes(window.location.hash);
if (target && document.visibilityState === "hidden") {
  // Pencere gizli açıldı (Windows açılışında tepside): son sayfanın açılış işleri (ör. Blog Merkezi'nin yenilemesi)
  // kimse bakmazken tetiklenmesin. Pencere ilk görününce, kullanıcı başka bir sayfaya geçmediyse son sayfaya gidilir.
  const onVisible = () => {
    if (document.visibilityState !== "visible") return;
    document.removeEventListener("visibilitychange", onVisible);
    if (atHome()) window.location.hash = `#${target}`;
  };
  document.addEventListener("visibilitychange", onVisible);
} else if (target) {
  window.history.replaceState(window.history.state, "", `${window.location.pathname}${window.location.search}#${target}`);
}
