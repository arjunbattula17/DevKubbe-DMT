# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Google Play istemcisi (Faz 48) — servis hesabıyla, yalnız okuma.

- Belirteç: servis hesabı JSON'undaki RSA anahtarıyla imzalı `jwt-bearer` onayı → 1 saatlik erişim belirteci
  (bellekte; hiçbir yere yazılmaz). Belirteç adresi sabittir: dosyadaki `token_uri` başka bir yeri gösterirse
  reddedilir (anahtar başka sunucuya gönderilmez).
- Parçalar (`edits.tracks`): Google parça listesini yalnız bir "edit" oturumunda verir. PCC edit'i açar, okur ve
  siler; `commit` hiçbir koşulda çağrılmaz — Play Console'da hiçbir şey değişmez.
- Yorumlar (`reviews.list`): Google yalnız son 7 günde yazılan/güncellenen yorumları verir; PCC her gün çekip
  saklar, eskiler silinmez.
- Kararlılık: Play Developer Reporting API (`crashRateMetricSet`, `anrRateMetricSet`) — günlük, Google'ın
  "tazelik" bilgisine göre yalnız hazır günler istenir.
- Kurulum ve mağaza istatistikleri: Play Console'un Cloud Storage'daki toplu raporları (`stats/installs`,
  `stats/ratings`, `stats/store_performance`); UTF-16 CSV, sütunlar başlık adıyla eşlenir.
"""

from __future__ import annotations

import contextlib
import csv
import io
import json
import re
import time
from datetime import date, timedelta
from typing import Any
from urllib.parse import quote

from pcc.appstore.jwt import JwtError, check_rs256_key, sign_rs256
from pcc.logsetup import register_secret

TOKEN_URI = "https://oauth2.googleapis.com/token"  # noqa: S105 — adres, gizli değer değil
SCOPES = (
    "https://www.googleapis.com/auth/androidpublisher",
    "https://www.googleapis.com/auth/playdeveloperreporting",
    "https://www.googleapis.com/auth/devstorage.read_only",
)
PUBLISHER = "https://androidpublisher.googleapis.com/androidpublisher/v3/applications"
REPORTING = "https://playdeveloperreporting.googleapis.com/v1beta1"
STORAGE = "https://storage.googleapis.com/storage/v1/b"
_UA = "PCC/1.0 (Google Play Console okuma)"
_BUCKET = re.compile(r"[a-z0-9][a-z0-9._-]{1,220}[a-z0-9]")
_PACKAGE = re.compile(r"[A-Za-z][A-Za-z0-9_]*(\.[A-Za-z0-9_]+)+")


class PlayError(RuntimeError):
    def __init__(self, message_tr: str, status: int | None = None) -> None:
        super().__init__(message_tr)
        self.status = status


def parse_service_account(text: str) -> dict[str, str]:
    """Servis hesabı JSON'unu doğrular. Dönüş: client_email, private_key, project_id."""
    try:
        data = json.loads(text)
    except ValueError as exc:
        raise PlayError("Servis hesabı dosyası JSON değil") from exc
    if not isinstance(data, dict) or data.get("type") != "service_account":
        raise PlayError("Bu bir Google servis hesabı dosyası değil (\"type\": \"service_account\" bekleniyor)")
    email, key = data.get("client_email"), data.get("private_key")
    if not email or not key:
        raise PlayError("Dosyada client_email ya da private_key yok")
    if data.get("token_uri") not in (None, TOKEN_URI):
        raise PlayError("Dosyadaki token_uri Google'ın adresi değil; dosya reddedildi")
    try:
        check_rs256_key(str(key))
    except JwtError as exc:
        raise PlayError(str(exc)) from exc
    return {"client_email": str(email), "private_key": str(key), "project_id": str(data.get("project_id") or "")}


def normalize_bucket(text: str | None) -> str | None:
    """`gs://pubsite_prod_rev_123/` ya da Play Console'daki tam adres → kova adı. Geçersizse PlayError."""
    if not text or not text.strip():
        return None
    value = text.strip()
    m = re.search(r"(pubsite_prod[a-z_]*_\d+)", value)
    if m:
        value = m.group(1)
    value = value.removeprefix("gs://").strip("/")
    if not _BUCKET.fullmatch(value):
        raise PlayError("Rapor kovası adı tanınmadı (ör. pubsite_prod_rev_01234567890123456789)")
    return value


def _error_tr(status: int, body: Any, *, storage: bool = False) -> str:
    msg = ""
    if isinstance(body, dict):
        err = body.get("error")
        if isinstance(err, dict):
            msg = str(err.get("message") or "")[:200]
        elif isinstance(err, str):
            msg = f"{err} {body.get('error_description') or ''}".strip()[:200]
    if status == 401:
        return "Google servis hesabını reddetti (anahtar silinmiş ya da geçersiz olabilir)"
    if status == 403 and storage:
        return ("Rapor kovasına erişim yok: Play Console → Kullanıcılar ve izinler'de servis hesabına "
                "\"Toplu raporları görüntüleme ve indirme\" izni verin. Yeni verilen izin 24 saate kadar gecikebilir.")
    if status == 403:
        # Google'ın İngilizce ayrıntısı kullanıcıya gösterilmez; ne yapılacağı yeterli.
        return ("Servis hesabının bu veriye izni yok: Play Console → Kullanıcılar ve izinler'de hesabı davet edip "
                "uygulamaya erişim verin.")
    if status == 404:
        return f"Google'da bulunamadı. {msg}".strip()
    if status == 429:
        return "Google istek sınırına ulaşıldı; bir sonraki eşitlemede yeniden denenecek"
    return f"Google hatası (HTTP {status}) {msg}".strip()


def _pkg(package: str) -> str:
    """Paket adı adrese yol parçası olarak girer: yalnız geçerli Java paket adı kabul edilir."""
    if not _PACKAGE.fullmatch(package or ""):
        raise PlayError("Paket adı geçersiz (ör. com.firma.uygulama)")
    return package


class PlayClient:
    def __init__(self, service_account: dict[str, str], *, transport: Any = None) -> None:
        self.sa = service_account
        self._token: str | None = None
        self._token_exp = 0.0
        import httpx2

        self._http = httpx2.Client(transport=transport, timeout=httpx2.Timeout(60.0, connect=15.0),
                                   headers={"User-Agent": _UA}, follow_redirects=False)

    def close(self) -> None:
        self._http.close()

    def __enter__(self) -> PlayClient:
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()

    # --- belirteç ---------------------------------------------------------------------------------------
    def token(self) -> str:
        now = time.time()
        if self._token is not None and now < self._token_exp - 60:
            return self._token
        assertion = sign_rs256(self.sa["private_key"], {}, {
            "iss": self.sa["client_email"], "scope": " ".join(SCOPES), "aud": TOKEN_URI,
            "iat": int(now), "exp": int(now) + 3600,
        })
        try:
            r = self._http.post(TOKEN_URI, data={"grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
                                                 "assertion": assertion})
        except Exception as exc:
            raise PlayError(f"Google'a ulaşılamadı ({type(exc).__name__})") from exc
        body = _json(r)
        if r.status_code >= 400 or not isinstance(body, dict) or not body.get("access_token"):
            raise PlayError(_error_tr(r.status_code if r.status_code >= 400 else 401, body), r.status_code)
        self._token = str(body["access_token"])
        register_secret(self._token)
        self._token_exp = now + int(body.get("expires_in", 3600))
        return self._token

    def _call(self, method: str, url: str, *, params: dict[str, Any] | None = None, json_body: Any = None,
              raw: bool = False) -> Any:
        if not url.startswith(("https://androidpublisher.googleapis.com/", "https://playdeveloperreporting"
                               ".googleapis.com/", "https://storage.googleapis.com/")):
            raise PlayError("Beklenmeyen Google adresi")
        try:
            r = self._http.request(method, url, params=params, json=json_body,
                                   headers={"Authorization": f"Bearer {self.token()}"})
        except PlayError:
            raise
        except Exception as exc:
            raise PlayError(f"Google'a ulaşılamadı ({type(exc).__name__})") from exc
        if r.status_code >= 400:
            raise PlayError(_error_tr(r.status_code, _json(r), storage=url.startswith(STORAGE)), r.status_code)
        if raw:
            return r.content
        return _json(r) if r.content else {}

    # --- uygulamalar ---------------------------------------------------------------------------------
    def apps(self) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        token: str | None = None
        for _ in range(10):
            params: dict[str, Any] = {"pageSize": 100}
            if token:
                params["pageToken"] = token
            body = self._call("GET", f"{REPORTING}/apps:search", params=params)
            for a in body.get("apps") or []:
                out.append({"store_id": a.get("packageName"), "name": a.get("displayName"), "remote_id": None})
            token = body.get("nextPageToken")
            if not token:
                break
        return out

    # --- parçalar (yayın durumu) ------------------------------------------------------------------------
    def tracks(self, package: str) -> list[dict[str, Any]]:
        base = f"{PUBLISHER}/{_pkg(package)}/edits"
        edit = self._call("POST", base, json_body={})
        edit_id = str(edit.get("id") or "")
        if not edit_id or not re.fullmatch(r"[A-Za-z0-9_-]+", edit_id):
            raise PlayError("Google edit oturumu açılamadı")
        try:
            body = self._call("GET", f"{base}/{edit_id}/tracks")
        finally:
            # Silinemezse süresi kendiliğinden dolar; commit edilmediği için hiçbir etkisi yok.
            with contextlib.suppress(PlayError):
                self._call("DELETE", f"{base}/{edit_id}")
        out = []
        for t in body.get("tracks") or []:
            for rel in t.get("releases") or []:
                codes = rel.get("versionCodes") or []
                key = f"{t.get('track')}:{rel.get('name') or ','.join(map(str, codes)) or rel.get('status')}"
                out.append({"external_key": key, "track": t.get("track"), "version": rel.get("name"),
                            "state": rel.get("status"), "state_at": None,
                            "raw": {"versionCodes": codes, "userFraction": rel.get("userFraction"),
                                    "status": rel.get("status")}})
        return out

    # --- yorumlar --------------------------------------------------------------------------------------
    def reviews(self, package: str, *, max_pages: int = 10) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        token: str | None = None
        for _ in range(max_pages):
            params: dict[str, Any] = {"maxResults": 100}
            if token:
                params["token"] = token
            body = self._call("GET", f"{PUBLISHER}/{_pkg(package)}/reviews", params=params)
            for rv in body.get("reviews") or []:
                user: dict[str, Any] = {}
                dev: dict[str, Any] = {}
                for c in rv.get("comments") or []:
                    user = c.get("userComment") or user
                    dev = c.get("developerComment") or dev
                out.append({
                    "review_id": rv.get("reviewId"), "rating": user.get("starRating"), "title": None,
                    "body": (user.get("text") or "").strip() or None, "author": rv.get("authorName"),
                    "territory": None, "language": user.get("reviewerLanguage"),
                    "app_version": user.get("appVersionName"), "device": user.get("device"),
                    "created_at": _ts(user.get("lastModified")),
                    "reply_body": dev.get("text"), "reply_at": _ts(dev.get("lastModified")),
                })
            token = (body.get("tokenPagination") or {}).get("nextPageToken")
            if not token:
                break
        return [r for r in out if r["review_id"]]

    # --- kararlılık -------------------------------------------------------------------------------------
    def vitals(self, package: str, *, days: int = 30) -> dict[tuple[str, str], float]:
        package = _pkg(package)
        out: dict[tuple[str, str], float] = {}
        specs = (("crashRateMetricSet", {"crashRate": "crash_rate", "userPerceivedCrashRate": "user_crash_rate"}),
                 ("anrRateMetricSet", {"anrRate": "anr_rate", "userPerceivedAnrRate": "user_anr_rate"}))
        for metric_set, names in specs:
            info = self._call("GET", f"{REPORTING}/apps/{package}/{metric_set}")
            latest = None
            for f in (info.get("freshnessInfo") or {}).get("freshnesses") or []:
                if f.get("aggregationPeriod") == "DAILY":
                    latest = f.get("latestEndTime")
            if not latest:
                continue
            end = date(int(latest["year"]), int(latest["month"]), int(latest["day"]))
            start = end - timedelta(days=days)
            tz = {"id": "America/Los_Angeles"}
            body = self._call("POST", f"{REPORTING}/apps/{package}/{metric_set}:query", json_body={
                "timelineSpec": {"aggregationPeriod": "DAILY",
                                 "startTime": {"year": start.year, "month": start.month, "day": start.day,
                                               "timeZone": tz},
                                 "endTime": {"year": end.year, "month": end.month, "day": end.day, "timeZone": tz}},
                "metrics": list(names), "pageSize": 1000,
            })
            for row in body.get("rows") or []:
                st = row.get("startTime") or {}
                try:
                    day = date(int(st["year"]), int(st["month"]), int(st["day"])).isoformat()
                except (KeyError, ValueError, TypeError):
                    continue
                for m in row.get("metrics") or []:
                    name = names.get(m.get("metric"))
                    val = (m.get("decimalValue") or {}).get("value")
                    if name and val is not None:
                        try:
                            out[(day, name)] = float(val)
                        except ValueError:
                            continue
        return out

    # --- toplu raporlar (Cloud Storage) -----------------------------------------------------------------
    def list_reports(self, bucket: str, prefix: str) -> list[str]:
        names: list[str] = []
        token: str | None = None
        for _ in range(20):
            params: dict[str, Any] = {"prefix": prefix, "fields": "items(name),nextPageToken"}
            if token:
                params["pageToken"] = token
            body = self._call("GET", f"{STORAGE}/{bucket}/o", params=params)
            names.extend(i["name"] for i in body.get("items") or [] if i.get("name"))
            token = body.get("nextPageToken")
            if not token:
                break
        return names

    def download_report(self, bucket: str, name: str) -> str:
        content = self._call("GET", f"{STORAGE}/{bucket}/o/{quote(name, safe='')}", params={"alt": "media"},
                             raw=True)
        return decode_report(content)

    def stats(self, bucket: str, package: str, months: list[str] | None) -> dict[tuple[str, str], float]:
        """Verilen ayların (None: kovadaki bütün aylar) kurulum/puan/mağaza dosyaları → (gün, metrik) → değer."""
        package = _pkg(package)
        out: dict[tuple[str, str], float] = {}
        for kind, parser in (("installs", parse_installs_csv), ("ratings", parse_ratings_csv),
                             ("store_performance", parse_store_csv)):
            names = self.list_reports(bucket, f"stats/{kind}/{kind}_{package}_")
            found = sorted({m[1] for n in names if (m := re.search(rf"_{re.escape(package)}_(\d{{6}})", n))})
            for ym in found if months is None else months:
                candidates = [n for n in names if f"_{package}_{ym}" in n and n.endswith(".csv")]
                chosen = (next((n for n in candidates if n.endswith("_overview.csv")), None)
                          or next((n for n in candidates if n.endswith("_country.csv")), None))
                if chosen:
                    out.update(parser(self.download_report(bucket, chosen)))
        return out


def _json(r: Any) -> Any:
    try:
        return r.json()
    except ValueError:
        return {}


def _ts(value: Any) -> str | None:
    if not isinstance(value, dict) or value.get("seconds") is None:
        return None
    from datetime import UTC, datetime

    return datetime.fromtimestamp(int(value["seconds"]), UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def decode_report(content: bytes) -> str:
    if content[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return content.decode("utf-16")
    return content.decode("utf-8-sig", errors="replace")


def _rows(text: str) -> list[dict[str, str]]:
    reader = csv.DictReader(io.StringIO(text))
    return [{(k or "").strip().lower(): (v or "").strip() for k, v in row.items()} for row in reader]


def _num(value: str | None) -> float | None:
    if value is None or value == "" or value.upper() == "NA":
        return None
    try:
        return float(value.replace(",", "").rstrip("%"))
    except ValueError:
        return None


def _pick(row: dict[str, str], *names: str) -> float | None:
    for n in names:
        if n in row:
            v = _num(row[n])
            if v is not None:
                return v
    return None


def parse_installs_csv(text: str) -> dict[tuple[str, str], float]:
    out: dict[tuple[str, str], float] = {}
    for row in _rows(text):
        day = row.get("date", "")[:10]
        if not day:
            continue
        for metric, cols in (
            ("installs", ("daily user installs", "daily device installs", "install events")),
            ("uninstalls", ("daily user uninstalls", "daily device uninstalls", "uninstall events")),
            ("updates", ("daily device upgrades", "update events")),
            ("active_devices", ("active device installs",)),
        ):
            v = _pick(row, *cols)
            if v is not None:
                out[(day, metric)] = v
    return out


def parse_ratings_csv(text: str) -> dict[tuple[str, str], float]:
    out: dict[tuple[str, str], float] = {}
    for row in _rows(text):
        day = row.get("date", "")[:10]
        if not day:
            continue
        for metric, cols in (("daily_rating", ("daily average rating",)), ("total_rating", ("total average rating",))):
            v = _pick(row, *cols)
            if v is not None:
                out[(day, metric)] = v
    return out


def parse_store_csv(text: str) -> dict[tuple[str, str], float]:
    """Ülke dökümlü dosyada aynı günün satırları toplanır."""
    out: dict[tuple[str, str], float] = {}
    for row in _rows(text):
        day = row.get("date", "")[:10]
        if not day:
            continue
        for metric, needle in (("store_visitors", "visitors"), ("store_acquisitions", "acquisitions")):
            col = next((k for k in row if needle in k and "rate" not in k), None)
            v = _num(row.get(col)) if col else None
            if v is not None:
                out[(day, metric)] = out.get((day, metric), 0.0) + v
    return out
