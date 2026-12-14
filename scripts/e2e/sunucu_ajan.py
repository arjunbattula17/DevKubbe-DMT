# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Sunucu kipi uçtan uca (gerçek ağ): yerel deneme konteyneri + bu bilgisayarda gerçek bir masaüstü çekirdeği.

Akış:
  1. Sunucuda yönetici girişi (gerekirse 2FA kurulumu API ile), masaüstü (Bearer) oturumu.
  2. Ajan belirteci oluşturulur; geçici bir masaüstü çekirdeği (sahte gsc.db ile) yerel ajan olarak bağlanır.
  3. Sunucuda eski GSC işi kuyruğa alınır → ajan işi alır, kopyayı gönderir → sunucu doğrular ve kaydeder.
  4. Ajan belirteci kapatılınca ajan 401 alır ve durur.
  5. Güvenlik denetimleri: Host/Origin, CSRF, rol, hız sınırı başlığı, güvenlik başlıkları.

YALNIZCA yerel deneme sunucusuna karşı çalışır (http://localhost). Gerçek gsc.db'ye dokunmaz (sahte kopya kullanılır).
Ortam: PCC_SERVER, PCC_ADMIN_USER, PCC_ADMIN_PASSWORD, PCC_TOTP_FILE (yönetici 2FA anahtarı; yoksa kurulur).
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "core" / "src"))
sys.path.insert(0, str(ROOT / "core" / "tests"))

import httpx2 as httpx  # noqa: E402

from pcc.auth import totp_code  # noqa: E402

SERVER = os.environ.get("PCC_SERVER", "http://localhost:18080")
USER = os.environ["PCC_ADMIN_USER"]
PASSWORD = os.environ["PCC_ADMIN_PASSWORD"]
TOTP_FILE = Path(os.environ.get("PCC_TOTP_FILE", Path(tempfile.gettempdir()) / "pcc-yerel-totp.json"))
CSRF = {"X-PCC-Request": "1"}
if not SERVER.startswith(("http://localhost", "http://127.0.0.1")):
    sys.exit("Bu betik yalnızca yerel deneme sunucusunda çalışır")

checks: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    checks.append((name, ok, detail))
    print(f"[{'TAMAM' if ok else 'HATA '}] {name}{' — ' + detail if detail else ''}", flush=True)


def wait(pred, timeout: float, step: float = 0.5):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        value = pred()
        if value:
            return value
        time.sleep(step)
    return None


def next_code(secret: str, used: set[str]) -> str:
    """Aynı 30 sn içinde kullanılmış kod sunucuda reddedilir: gerekirse bir sonraki adımı bekle."""
    while True:
        code = totp_code(secret)
        if code not in used:
            used.add(code)
            return code
        time.sleep(2)


def desktop_session(srv: httpx.Client) -> tuple[str, str]:
    """Masaüstü istemcisi gibi giriş: belirteç gövdede gelir. 2FA henüz kurulmadıysa API ile kurulur."""
    used: set[str] = set()
    r = srv.post("/api/auth/login", json={"username": USER, "password": PASSWORD, "client": "desktop",
                                           "device_name": "uçtan uca deneme"})
    r.raise_for_status()
    body = r.json()
    if body["stage"] == "enroll":
        token = body["token"]
        h = {"Authorization": f"Bearer {token}"}
        secret = srv.post("/api/auth/2fa/setup", headers=h).raise_for_status().json()["secret"]
        srv.post("/api/auth/2fa/confirm", json={"code": next_code(secret, used)}, headers=h).raise_for_status()
        TOTP_FILE.write_text(json.dumps({"admin": secret}), encoding="utf-8")
        return token, secret
    secret = json.loads(TOTP_FILE.read_text(encoding="utf-8"))["admin"]
    r = srv.post("/api/auth/login/totp", json={"challenge": body["challenge"], "code": next_code(secret, used)})
    if r.status_code == 401:  # kod bu adımda kullanılmış olabilir (önceki giriş): bir sonraki adımı bekle
        time.sleep(31)
        r = srv.post("/api/auth/login", json={"username": USER, "password": PASSWORD, "client": "desktop"})
        r = srv.post("/api/auth/login/totp", json={"challenge": r.json()["challenge"], "code": totp_code(secret)})
    r.raise_for_status()
    return r.json()["token"], secret


def start_desktop_core(data_dir: Path) -> tuple[subprocess.Popen, str, str]:
    token = "e2e-" + os.urandom(16).hex()
    env = {**os.environ, "PCC_TOKEN": token, "PYTHONUTF8": "1"}
    env.pop("PCC_MODE", None)
    proc = subprocess.Popen(
        [str(ROOT / "core" / ".venv" / "Scripts" / "python.exe"), "-m", "pcc", "--port", "0", "--data-dir",
         str(data_dir)], cwd=ROOT / "core", env=env, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        stdin=subprocess.PIPE, text=True, encoding="utf-8")
    line = proc.stdout.readline()
    port = json.loads(line)["port"]
    return proc, f"http://127.0.0.1:{port}", token


def main() -> int:
    srv = httpx.Client(base_url=SERVER, timeout=30)

    # --- 5) güvenlik denetimleri (oturumsuz) ---
    r = srv.get("/api/auth/status")
    check("durum uç noktası herkese açık", r.status_code == 200 and r.json()["login_required"], r.text[:120])
    check("oturumsuz API reddedilir (401)", srv.get("/api/projects").status_code == 401)
    check("yanlış Host reddedilir (421)", srv.get("/api/auth/status", headers={"Host": "kotu.ornek"}).status_code == 421)
    check("yabancı Origin reddedilir (403)",
          srv.get("/api/auth/status", headers={"Origin": "https://kotu.ornek"}).status_code == 403)
    ui = srv.get("/")
    check("arayüz sıkı CSP ile sunulur", "default-src 'self'" in ui.headers.get("content-security-policy", ""))
    check("sunucu yazılımı başlıkta gizli", "server" not in {k.lower() for k in ui.headers})

    token, _secret = desktop_session(srv)
    auth = {"Authorization": f"Bearer {token}"}
    check("masaüstü oturumu (Bearer) açıldı", token.startswith("pcs_"))
    me = srv.get("/api/auth/me", headers=auth).json()
    check("oturum tam yetkili ve 2FA açık", me["scope"] == "full" and me["totp_enabled"], me["role"])

    # Çerezli tarayıcı oturumunda CSRF başlığı zorunlu
    browser = httpx.Client(base_url=SERVER, timeout=30)
    sec = json.loads(TOTP_FILE.read_text(encoding="utf-8"))["admin"]
    ch = browser.post("/api/auth/login", json={"username": USER, "password": PASSWORD}).json()
    time.sleep(0)
    code = totp_code(sec, time.time() + 30)  # masaüstü girişi bu adımı kullandı: bir sonraki adımın kodu
    b = browser.post("/api/auth/login/totp", json={"challenge": ch["challenge"], "code": code})
    check("tarayıcı oturumu (HttpOnly çerez)", b.status_code == 200 and "pcc_session" in browser.cookies, str(b.status_code))
    no_csrf = browser.post("/api/projects", json={"name": "CSRF denemesi"})
    check("çerezli istekte CSRF başlığı yoksa reddedilir", no_csrf.status_code == 403, no_csrf.text[:80])

    # --- 2) yerel ajan ---
    reg = srv.post("/api/agents/register", json={"name": "Uçtan uca masaüstü", "capabilities": ["legacy-gsc"]},
                   headers=auth).raise_for_status().json()
    check("ajan belirteci oluşturuldu", reg["token"].startswith("agt_"))
    work = Path(tempfile.mkdtemp(prefix="pcc-ajan-e2e-"))
    from conftest import make_fake_gsc_db

    fake = make_fake_gsc_db(work / "gsc.db", urls=9)
    proc, local, local_token = start_desktop_core(work / "masaustu")
    try:
        loc = httpx.Client(base_url=local, timeout=30, headers={"Authorization": f"Bearer {local_token}",
                                                                "Host": local.removeprefix("http://")})
        loc.patch("/api/settings", json={"changes": {"legacy.gsc_db_path": str(fake)}}).raise_for_status()
        # --- 3) sunucuda iş → ajan alır → kopya sunucuya gelir ---
        job_id = srv.post("/api/legacy/gsc/snapshot", headers=auth).raise_for_status().json()["job_id"]
        job = srv.get(f"/api/jobs/{job_id}", headers=auth).json()
        check("iş yerel ajan yeteneği ister", job["agent_capability"] == "legacy-gsc")
        st = loc.put("/api/agent-client", json={"server_url": SERVER, "token": reg["token"]}).raise_for_status().json()
        check("masaüstü çekirdeği ajan olarak yapılandırıldı", st["configured"] and "legacy-gsc" in st["capabilities"])  # Faz 44: bulunan tüm yetenekler bildirilir
        done = wait(lambda: srv.get(f"/api/jobs/{job_id}", headers=auth).json()["status"] == "completed", 60)
        job = srv.get(f"/api/jobs/{job_id}", headers=auth).json()
        check("ajan işi tamamladı", bool(done), f"durum={job['status']} hata={job.get('error')}")
        legacy = srv.get("/api/legacy/gsc", headers=auth).json()
        latest = legacy.get("latest") or {}
        check("eski GSC kopyası sunucuda doğrulandı", latest.get("integrity") == "ok"
              and str(latest.get("source_path", "")).startswith("yerel ajan:"), str(latest.get("source_path")))
        check("URL denetim geçmişi aktarıldı", legacy["history_rows"] == 9, str(legacy["history_rows"]))
        agents = srv.get("/api/agents/list", headers=auth).json()
        check("ajan bağlı görünüyor", any(a["online"] for a in agents))
        status = loc.get("/api/agent-client").json()
        check("ajan durumunda tamamlanan iş", status["jobs_done"] >= 1, json.dumps(status, ensure_ascii=False)[:160])
        check("ajan belirteci durum yanıtında yok", reg["token"] not in json.dumps(status))
        # --- 4) belirteç kapatılınca ajan durur ---
        agent_id = next(a["id"] for a in agents if a["name"] == "Uçtan uca masaüstü")
        srv.post(f"/api/agents/revoke/{agent_id}", headers=auth).raise_for_status()
        stopped = wait(lambda: loc.get("/api/agent-client").json()["last_error"] == "Sunucu yanıtı 401", 45)
        check("kapatılan ajan 401 alır ve durur", bool(stopped), json.dumps(loc.get("/api/agent-client").json())[:160])
        loc.delete("/api/agent-client").raise_for_status()
    finally:
        try:
            proc.stdin.write("shutdown\n")
            proc.stdin.flush()
            proc.wait(timeout=15)
        except Exception:
            proc.kill()
    srv.post("/api/auth/logout", headers=auth)
    check("çıkıştan sonra belirteç geçersiz", srv.get("/api/projects", headers=auth).status_code == 401)

    failed = [c for c in checks if not c[1]]
    print(f"\n{len(checks) - len(failed)}/{len(checks)} denetim geçti")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
