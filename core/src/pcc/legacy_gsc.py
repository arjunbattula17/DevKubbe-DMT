# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Eski GSC widget'ının veritabanı (gsc.db) — SALT-OKUNUR koruma ve okuma.

Kurallar:
- gsc.db'ye ASLA yazılmaz. Kaynak `mode=ro` ile açılır; SQLite backup API ile tutarlı anlık kopya alınır.
- Kaynak satır sayıları, kopyayla aynı okuma işleminin (snapshot) içinde ölçülür; böylece
  "kaynak = kopya" karşılaştırması anlamlıdır (widget bu sırada yazmaya devam edebilir).
- Widget URL Denetimi sonuçlarını yerinde günceller; ardışık kopyalar karşılaştırılarak değişimler
  legacy_url_inspection_history tablosunda birikir (widget'ın kaybettiği geçmiş PCC'de korunur).
- Saklama: PCC'nin kendi ürettiği eski kopya dosyaları ayara göre temizlenir (kaynağa dokunulmaz).

Not (SQLite WAL davranışı): veritabanı içeriği (gsc.db ve -wal) hiç değişmez. Ancak WAL kipindeki
bir veritabanını salt-okunur açan HER okuyucu (widget'ın kendisi dahil), SQLite'ın paylaşımlı bellek
dizinine (-shm) okuma işareti yazar; -wal/-shm yoksa boş olarak oluşturulabilir. Bu bir koordinasyon
dosyasıdır, veri değildir. Widget çalışırken bu dosyalar zaten mevcuttur.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import TYPE_CHECKING, Any

from pcc.agents import caps
from pcc.timeutil import now_iso, unique_path

if TYPE_CHECKING:
    from pcc.jobs.context import JobContext
    from pcc.services import Services

log = logging.getLogger("pcc.legacy")

EXPECTED_TABLES = (
    "siteler", "gunluk", "sitemapler", "urller", "indeks_gecmis", "onbellek", "gsc_rapor", "gsc_rapor_gecmis",
    "olaylar",
)
GSC_PANEL_SHORTCUT = "Search Console Widget.lnk"   # gsc-panel'i Windows açılışında başlatan kısayol
# gsc.db sütunu → geçmiş tablosu sütunu
_INSPECTION_MAP = {
    "karar": "verdict", "kapsam": "coverage", "indeksleme": "indexing", "robots": "robots", "getirme": "fetch",
    "son_tarama": "last_crawl", "google_canonical": "google_canonical", "kullanici_canonical": "user_canonical",
}


class LegacyError(RuntimeError):
    pass


def startup_dir() -> Path | None:
    """Windows'un kullanıcı Başlangıç klasörü (oturum açılınca çalışan kısayollar); Windows dışında None."""
    appdata = os.environ.get("APPDATA")
    return Path(appdata, "Microsoft", "Windows", "Start Menu", "Programs", "Startup") if appdata else None


def property_domain(prop: str) -> str:
    if prop.startswith("sc-domain:"):
        return prop.split(":", 1)[1].strip().lower()
    return prop.split("://", 1)[-1].split("/", 1)[0].lower()


def _google_only(conn: sqlite3.Connection, table: str) -> str:
    """gsc-panel'in yeni sürümleri Bing satırlarını da aynı tablolarda tutar (`motor` sütunu: google/bing). Search
    Console özeti yalnız Google'ı okur; aksi halde her gün iki satır (testere dişi grafik, iki motorun toplamı) ve
    her sitemap iki kez görünür. Eski şemada sütun yoksa koşul eklenmez. Tablo adı sabittir (dış girdi değil)."""
    cols = {r[1] for r in conn.execute(f'PRAGMA table_info("{table}")')}
    return " AND motor='google'" if "motor" in cols else ""


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _counts(conn: sqlite3.Connection) -> dict[str, int]:
    names = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    # Tablo adları sabit beyaz listeden (EXPECTED_TABLES) gelir; dış girdi yoktur.
    return {
        t: int(conn.execute(f'SELECT count(*) FROM "{t}"').fetchone()[0])  # noqa: S608
        for t in EXPECTED_TABLES
        if t in names
    }


def _open_ro(path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True, timeout=30)
    conn.row_factory = sqlite3.Row
    return conn


class LegacyGsc:
    def __init__(self, svc: Services) -> None:
        self.svc = svc

    def source_path(self) -> Path:
        """Ayar boşsa (eski araç yok) var olmayan bir yol döner: dosya yok sayılır, hiçbir şey okunmaz."""
        value = str(self.svc.settings.get("legacy.gsc_db_path") or "").strip()
        return Path(value) if value else self.svc.paths.legacy / "kaynak-yok" / "gsc.db"

    def path_ready(self) -> bool:
        """Yol yazılmış ya da varsayılan yerde dosya var."""
        return bool(str(self.svc.settings.get("legacy.gsc_db_path") or "").strip()) or self.source_path().is_file()

    def configured(self) -> bool:
        """Bu kurulumda eski araç kullanılıyor mu: yolu yazılmış, dosyası duruyor, daha önce kopyası alınmış ya da
        (sunucuda) bir ajan veriyi sağlayabiliyor. Hiçbiri yoksa arayüz ve Sistem Sağlığı eski araçtan söz etmez."""
        if self.path_ready() or self.latest() is not None:
            return True
        return self.svc.cfg.server and any(
            not a["revoked_at"] and caps.LEGACY_GSC in a["capabilities"] for a in self.svc.auth.list_agents())

    def last_write(self) -> float | None:
        """Eski aracın veritabanına (ya da WAL günlüğüne) en son yazıldığı an (epoch sn); dosya yoksa None. Yalnız
        dosya bilgisine bakılır, veritabanı açılmaz. gsc-panel çalıştığı sürece her gün yazar (senkron, denetim).

        Boş -wal yazma sayılmaz (Faz 30): gsc-panel kapanırken günlüğü veritabanına işleyip siler; ardından
        salt-okunur açan okuyucu (PCC'nin kendi kopyası dahil) onu boş olarak yeniden oluşturur. Gerçek yazma ya
        günlükte kayıt bırakır ya da veritabanı dosyasının kendisini değiştirir."""
        src = self.source_path()
        times = []
        for path in (src, src.with_name(src.name + "-wal")):
            try:
                st = path.stat()
            except OSError:
                continue
            if path != src and st.st_size == 0:
                continue
            times.append(st.st_mtime)
        return max(times, default=None)

    def autostarts(self) -> bool:
        """gsc-panel Windows'ta oturum açılınca kendiliğinden başlıyor mu (Başlangıç klasöründe kısayolu var mı).
        Kullanıcı gsc-panel'i devreden çıkarınca (Faz 30) kısayol yedeğe taşındı; elle açılmadıkça bir daha
        çalışmaz. Windows dışında (sunucu kipi) False."""
        folder = startup_dir()
        return folder is not None and (folder / GSC_PANEL_SHORTCUT).exists()

    # --- anlık kopya ------------------------------------------------------------------------------
    @staticmethod
    def capture(src_path: Path, dest: Path) -> dict[str, int]:
        """Kaynaktan salt-okunur, tutarlı kopya alır; kaynak sayımlarını AYNI okuma anından döndürür.
        Yerel ajan da bunu kullanır (kopya sonra sunucuya gönderilip orada içe alınır)."""
        if not src_path.is_file():
            raise LegacyError(f"Eski GSC veritabanı bulunamadı: {src_path}")
        with closing(_open_ro(src_path)) as src:
            src.execute("BEGIN")  # tek okuma anı: sayımlar ve kopya aynı görüntüden
            source_counts = _counts(src)
            with closing(sqlite3.connect(dest)) as dst:
                src.backup(dst)
                # Kopya (PCC'nin kendi dosyası) klasik günlük kipine alınır: salt-okunur açılışlarda
                # yanında -wal/-shm dosyaları oluşmaz.
                dst.execute("PRAGMA journal_mode=DELETE")
            src.execute("COMMIT")
        return source_counts

    def new_snapshot_path(self) -> Path:
        dest_dir = self.svc.paths.legacy
        dest_dir.mkdir(parents=True, exist_ok=True)
        return unique_path(dest_dir, "gsc-")

    def snapshot(self, ctx: JobContext | None = None) -> dict[str, Any]:
        src_path = self.source_path()
        dest = self.new_snapshot_path()
        if ctx:
            ctx.progress(0.1, "Kaynak salt-okunur açılıyor", force=True)
        source_counts = self.capture(src_path, dest)
        return self.ingest(dest, source_counts, source_label=str(src_path), ctx=ctx)

    def ingest(self, dest: Path, source_counts: dict[str, int], *, source_label: str,
               ctx: JobContext | None = None) -> dict[str, Any]:
        """PCC'nin kendi kopyasını doğrular, URL denetim geçmişini çıkarır ve kaydeder (yerel ya da ajandan gelen)."""
        missing = [t for t in EXPECTED_TABLES if t not in source_counts]
        if ctx:
            ctx.progress(0.5, "Kopya doğrulanıyor", force=True)
        try:
            with closing(_open_ro(dest)) as snap:
                integrity = str(snap.execute("PRAGMA integrity_check").fetchone()[0])
                counts = _counts(snap)
        except sqlite3.DatabaseError as exc:
            raise LegacyError(f"Kopya bir SQLite veritabanı değil ya da bozuk: {exc}") from exc
        src_path = source_label
        sha = _sha256(dest)
        if integrity != "ok":
            raise LegacyError(f"Kopya bütünlük kontrolünden geçmedi: {integrity}")

        previous = self.latest()
        history_rows = self._record_history(dest, Path(previous["snapshot_path"]) if previous else None)

        with self.svc.db.tx() as c:
            cur = c.execute(
                "INSERT INTO legacy_imports(source, source_path, snapshot_path, snapshot_sha256, integrity,"
                " counts_json, source_counts_json, history_rows, created_at)"
                " VALUES ('gsc-panel', ?, ?, ?, ?, ?, ?, ?, ?)",
                (str(src_path), str(dest), sha, integrity, json.dumps(counts), json.dumps(source_counts),
                 history_rows, now_iso()),
            )
            import_id = int(cur.lastrowid)

        match = counts == source_counts
        removed = self._apply_retention()
        self.svc.audit.record(
            "legacy.gsc.snapshot", "Eski GSC verisinin salt-okunur kopyası alındı",
            entity_type="legacy_import", entity_id=import_id,
            details={"dosya": dest.name, "sayimlar": counts, "kaynak_esit": match, "eksik_tablolar": missing,
                     "gecmis_satiri": history_rows, "temizlenen_eski_kopya": removed},
            result="ok" if match else "error",
        )
        if not match:
            self.svc.notifications.create(
                "legacy.mismatch", "Eski GSC kopyasında satır sayısı uyuşmazlığı", severity="error",
                body_tr=f"Kaynak: {source_counts} / Kopya: {counts}", dedupe_key="legacy-mismatch",
            )
        elif previous is None:
            self.svc.notifications.create(
                "legacy.first", "Eski GSC verisi güvenceye alındı", severity="success",
                body_tr=f"{counts.get('urller', 0):,} URL denetim kaydı ve {counts.get('gunluk', 0):,} günlük "
                        "performans satırı kopyalandı. Kaynağa dokunulmadı.".replace(",", "."),
            )
        self.svc.bus.publish("legacy.snapshot", {"id": import_id, "counts": counts, "match": match})
        # Faz 29: eski aracın geçmişi (günlük trafik, dizin geçmişi, olaylar, veri gelişleri) PCC tablolarına
        # aktarılır. Aktarım hatası kopyayı geçersiz kılmaz (kopya zaten kaydedildi).
        imported = None
        try:
            from pcc.gsc.history import import_history  # döngüsel içe aktarmayı önlemek için burada

            imported = import_history(self.svc, dest)
        except Exception:
            log.warning("gsc-panel geçmişi DevKubbe tablolarına aktarılamadı", exc_info=True)
        return {"import_id": import_id, "snapshot": dest.name, "integrity": integrity, "counts": counts,
                "source_counts": source_counts, "match": match, "history_rows": history_rows,
                "missing_tables": missing, "imported": imported}

    def _record_history(self, current: Path, previous: Path | None) -> int:
        def load(path: Path) -> dict[tuple[str, str], dict[str, Any]]:
            with closing(_open_ro(path)) as c:
                cols = {r[1] for r in c.execute("PRAGMA table_info(urller)")}
                fields = [f for f in (*_INSPECTION_MAP, "son_denetim") if f in cols]
                rows = c.execute(f"SELECT site, url, {', '.join(fields)} FROM urller").fetchall()  # noqa: S608
                return {(r["site"], r["url"]): {f: r[f] for f in fields} for r in rows}

        cur = load(current)
        prev = load(previous) if previous and previous.is_file() else None
        observed = now_iso()
        out: list[tuple] = []

        def row(key: tuple[str, str], data: dict[str, Any] | None, kind: str) -> tuple:
            d = data or {}
            return (key[0], key[1], observed, kind, *(d.get(src) for src in _INSPECTION_MAP), d.get("son_denetim"))

        if prev is None:
            out = [row(k, v, "baseline") for k, v in cur.items()]
        else:
            for k, v in cur.items():
                if k not in prev:
                    out.append(row(k, v, "new"))
                elif any(v.get(f) != prev[k].get(f) for f in _INSPECTION_MAP):
                    out.append(row(k, v, "changed"))
            out += [row(k, None, "removed") for k in prev.keys() - cur.keys()]

        if out:
            cols = ", ".join(["site", "url", "observed_at", "change_kind", *_INSPECTION_MAP.values(), "inspected_at"])
            marks = ", ".join("?" * (5 + len(_INSPECTION_MAP)))
            with self.svc.db.tx() as c:
                c.executemany(
                    f"INSERT OR IGNORE INTO legacy_url_inspection_history({cols}) VALUES ({marks})",  # noqa: S608
                    out,
                )
        return len(out)

    def _apply_retention(self) -> int:
        keep = int(self.svc.settings.get("legacy.snapshot_retention"))
        old = self.svc.db.query(
            "SELECT id, snapshot_path FROM legacy_imports WHERE removed_at IS NULL ORDER BY id DESC LIMIT -1 OFFSET ?",
            (keep,),
        )
        removed = 0
        for r in old:
            p = Path(r["snapshot_path"])
            # Yalnızca PCC'nin kendi legacy klasöründeki kopyalar silinir; kaynak dosyaya asla dokunulmaz.
            if p.parent.resolve() == self.svc.paths.legacy.resolve() and p.name.startswith("gsc-"):
                for suffix in ("", "-wal", "-shm"):
                    Path(str(p) + suffix).unlink(missing_ok=True)
                with self.svc.db.tx() as c:
                    c.execute("UPDATE legacy_imports SET removed_at=? WHERE id=?", (now_iso(), r["id"]))
                removed += 1
        return removed

    # --- okuma (arayüz için) -------------------------------------------------------------------------
    def latest(self) -> dict[str, Any] | None:
        row = self.svc.db.one("SELECT * FROM legacy_imports WHERE removed_at IS NULL ORDER BY id DESC LIMIT 1")
        if row:
            row["counts"] = json.loads(row.pop("counts_json"))
            sc = row.pop("source_counts_json")
            row["source_counts"] = json.loads(sc) if sc else None
        return row

    def status(self) -> dict[str, Any]:
        src = self.source_path()
        latest = self.latest()
        return {
            "configured": self.configured(),
            "source_path": str(src),
            "source_exists": src.is_file(),
            "latest": latest,
            "snapshot_count": int(self.svc.db.scalar(
                "SELECT count(*) FROM legacy_imports WHERE removed_at IS NULL") or 0),
            "history_rows": int(self.svc.db.scalar("SELECT count(*) FROM legacy_url_inspection_history") or 0),
        }

    def _snap(self) -> sqlite3.Connection:
        latest = self.latest()
        if latest is None or not Path(latest["snapshot_path"]).is_file():
            if not self.configured():
                raise LegacyError("Bu sekme yalnız önceki bir araçtan aktarılan Search Console kayıtlarını gösterir;"
                                  " sitenizin güncel verisi Search Console sayfasındadır")
            raise LegacyError("Henüz eski GSC verisinin kopyası alınmadı")
        return _open_ro(Path(latest["snapshot_path"]))

    def known_urls(self, prop: str) -> dict[str, str | None]:
        """Eski GSC URL Denetimi listesindeki etkin adresler → son karar (PASS = dizinde). Tarayıcı tohumudur;
        kopya yoksa boş döner."""
        try:
            with closing(self._snap()) as c:
                return {r["url"]: r["karar"] for r in c.execute(
                    "SELECT url, karar FROM urller WHERE site=? AND aktif=1", (prop,))}
        except (LegacyError, sqlite3.DatabaseError):
            return {}

    def known_sitemaps(self, prop: str) -> list[str]:
        """GSC'ye gönderilmiş sitemap adresleri (eski widget kaydından)."""
        try:
            with closing(self._snap()) as c:
                # Google ve Bing'e gönderilen aynı adres iki satırdır; tarayıcı tohumu olarak bir kez yeter.
                return [r["yol"] for r in c.execute("SELECT DISTINCT yol FROM sitemapler WHERE site=? ORDER BY yol",
                                                    (prop,))]
        except (LegacyError, sqlite3.DatabaseError):
            return []

    def inspection_rows(self, prop: str) -> list[dict[str, Any]]:
        """gsc-panel'in URL Denetimi satırları (kaynak, karar, kapsam, istek tarihi…) — Faz 19 aday seçimi ve
        üçgenleme için. Kopya yoksa boş döner; sütunlar eski sürümlerde eksik olabilir (.get ile okunur)."""
        try:
            with closing(self._snap()) as c:
                return [dict(r) for r in c.execute("SELECT * FROM urller WHERE site=?", (prop,))]
        except (LegacyError, sqlite3.DatabaseError):
            return []

    def cache_value(self, key: str) -> Any:
        """gsc-panel `onbellek` tablosundaki bir değer (JSON çözülmüş); yoksa None."""
        try:
            with closing(self._snap()) as c:
                row = c.execute("SELECT veri FROM onbellek WHERE anahtar=?", (key,)).fetchone()
        except (LegacyError, sqlite3.DatabaseError):
            return None
        if row is None:
            return None
        try:
            return json.loads(row["veri"])
        except (TypeError, ValueError):
            return row["veri"]

    def engine_requests(self, motor: str) -> list[dict[str, Any]]:
        """gsc-panel'in Bing/Yandex gönderim kayıtları (motor_url); tablo yoksa boş."""
        try:
            with closing(self._snap()) as c:
                return [dict(r) for r in c.execute(
                    "SELECT site, url, aramada, istek_tarihi FROM motor_url WHERE motor=?", (motor,))]
        except (LegacyError, sqlite3.DatabaseError):
            return []

    def properties(self) -> list[dict[str, Any]]:
        with closing(self._snap()) as c:
            rows = [dict(r) for r in c.execute("SELECT * FROM siteler ORDER BY site")]
        for r in rows:
            r["domain"] = property_domain(r["site"])
        return rows

    def site_summary(self, prop: str, days: int = 28) -> dict[str, Any]:
        days = max(7, min(days, 480))
        with closing(self._snap()) as c:
            series = [dict(r) for r in c.execute(
                "SELECT tarih AS date, tiklama AS clicks, gosterim AS impressions, ctr, pozisyon AS position"  # noqa: S608
                f" FROM gunluk WHERE site=?{_google_only(c, 'gunluk')} ORDER BY tarih", (prop,))]
            verdicts = [dict(r) for r in c.execute(
                "SELECT coalesce(karar, 'BİLİNMİYOR') AS verdict, count(*) AS n FROM urller"
                " WHERE site=? AND aktif=1 GROUP BY 1 ORDER BY n DESC", (prop,))]
            sitemaps = [dict(r) for r in c.execute(
                "SELECT yol AS path, son_indirme AS last_downloaded, hata AS errors, uyari AS warnings,"  # noqa: S608
                f" gonderilen AS submitted FROM sitemapler WHERE site=?{_google_only(c, 'sitemapler')} ORDER BY yol",
                (prop,))]
        window = series[-days:]
        prev = series[-2 * days:-days] if len(series) > days else []

        def total(rows: list[dict[str, Any]]) -> dict[str, Any]:
            clicks = sum(r["clicks"] or 0 for r in rows)
            impressions = sum(r["impressions"] or 0 for r in rows)
            pos_w = sum((r["position"] or 0) * (r["impressions"] or 0) for r in rows)
            return {"clicks": clicks, "impressions": impressions,
                    "ctr": (clicks / impressions) if impressions else None,
                    "position": (pos_w / impressions) if impressions else None, "days": len(rows)}

        return {"property": prop, "domain": property_domain(prop), "days": days, "series": window,
                "current": total(window), "previous": total(prev) if prev else None,
                "index_verdicts": verdicts, "sitemaps": sitemaps,
                "data_end": window[-1]["date"] if window else None,
                # Faz 55: URL Denetimi sayıları eski bir kopyadandır; arayüz kopya tarihini yanında yazar.
                "snapshot_at": (self.latest() or {}).get("created_at")}


def snapshot_job(ctx: JobContext) -> dict[str, Any]:
    # Eski araç hiç kullanılmamışsa planlı iş hata bırakmaz; yolu yazılmış ama dosyası olmayan kurulumda hata sürer.
    if not ctx.svc.legacy.path_ready():
        return {"skipped": "Eski GSC aracı tanımlı değil"}
    return ctx.svc.legacy.snapshot(ctx)
