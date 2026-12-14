# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""İş kuyruğu: oluşturma, yineleme önleme, çalışma, hata/yeniden deneme, iptal, açılışta kurtarma."""

import time

from conftest import wait_for
from pcc.jobs.queue import backoff_seconds
from pcc.services import Services


def _status(svc: Services, job_id: int) -> str:
    return svc.queue.get(job_id)["status"]


def test_dedupe_ayni_anahtarla_ikinci_is_olusmaz(svc: Services) -> None:
    a, created_a = svc.queue.enqueue("system.ping", dedupe_key="tek")
    b, created_b = svc.queue.enqueue("system.ping", dedupe_key="tek")
    assert created_a and not created_b and a == b
    svc.queue.request_cancel(a)
    c, created_c = svc.queue.enqueue("system.ping", dedupe_key="tek")
    assert created_c and c != a  # bitmiş iş yeni işi engellemez


def test_is_calisir_ve_tamamlanir(running: Services) -> None:
    job_id, _ = running.queue.enqueue("system.ping", payload={"steps": 2, "delay": 0.01})
    assert wait_for(lambda: _status(running, job_id) == "completed")
    job = running.queue.get(job_id)
    assert job["result"] == {"pong": True, "steps": 2}
    assert job["progress"] == 1.0
    assert job["attempts"] == 1


def test_hata_yeniden_deneme_sonra_basarisiz(running: Services) -> None:
    job_id, _ = running.queue.enqueue("system.ping", payload={"steps": 1, "delay": 0, "fail": True})
    assert wait_for(lambda: _status(running, job_id) == "retrying")
    # Bekleme süresini beklemeden yeniden denemeyi hızlandır
    with running.db.tx() as c:
        c.execute("UPDATE jobs SET run_after='2000-01-01T00:00:00.000Z' WHERE id=?", (job_id,))
    running.queue.wake_event.set()
    assert wait_for(lambda: _status(running, job_id) == "failed")
    job = running.queue.get(job_id)
    assert job["attempts"] == 2 and "test hatası" in job["error"]
    assert any(n["kind"] == "job.failed" for n in running.notifications.list())


def test_kuyruktaki_is_iptal_edilir(svc: Services) -> None:
    job_id, _ = svc.queue.enqueue("system.ping")
    assert svc.queue.request_cancel(job_id) == "cancelled"
    assert _status(svc, job_id) == "cancelled"


def test_calisan_is_isbirlikli_iptal(running: Services) -> None:
    job_id, _ = running.queue.enqueue("system.ping", payload={"steps": 50, "delay": 0.05})
    assert wait_for(lambda: _status(running, job_id) == "running")
    assert running.queue.request_cancel(job_id) == "cancelling"
    assert wait_for(lambda: _status(running, job_id) == "cancelled")


def test_onceki_acilistan_kalan_isler_kurtarilir(svc: Services) -> None:
    job_id, _ = svc.queue.enqueue("system.ping")
    with svc.db.tx() as c:
        c.execute("UPDATE jobs SET status='running', owner_boot='eskiacilis', attempts=1 WHERE id=?", (job_id,))
    assert svc.queue.recover(svc.cfg.boot_id) == {"retried": 1, "interrupted": 0}
    assert _status(svc, job_id) == "retrying"


def test_kendi_acilisindaki_calisan_is_kurtarilmaz(svc: Services) -> None:
    job_id, _ = svc.queue.enqueue("system.ping")
    with svc.db.tx() as c:
        c.execute("UPDATE jobs SET status='running', owner_boot=?, attempts=1 WHERE id=?", (svc.cfg.boot_id, job_id))
    assert svc.queue.recover(svc.cfg.boot_id) == {"retried": 0, "interrupted": 0}


def test_kaynak_kilidi_ayni_kaynakta_tek_is(svc: Services) -> None:
    a, _ = svc.queue.enqueue("legacy.gsc_snapshot")
    first = svc.queue.claim("b1", exclude_kinds=set(), busy_resources=set())
    assert first and first["id"] == a and first["resource_key"] == "legacy-gsc"
    b, _ = svc.queue.enqueue("legacy.gsc_snapshot", dedupe_key="ikinci")
    assert svc.queue.claim("b1", exclude_kinds=set(), busy_resources={"legacy-gsc"}) is None
    assert svc.queue.claim("b1", exclude_kinds=set(), busy_resources=set())["id"] == b


def test_cevrimdisi_ag_isleri_alinmaz(svc: Services) -> None:
    svc.queue.enqueue("system.ping")
    assert svc.queue.claim("b1", exclude_kinds={"system.ping"}, busy_resources=set()) is None


def test_zamanlayici_varsayilan_planlari_ve_tetikleme(svc: Services) -> None:
    svc.scheduler.ensure_defaults()
    keys = {s["key"] for s in svc.scheduler.list()}
    assert {"legacy.gsc_snapshot", "backup.scheduled"} <= keys
    with svc.db.tx() as c:
        c.execute("UPDATE schedules SET next_run_at='2000-01-01T00:00:00.000Z' WHERE key='backup.scheduled'")
    started = svc.scheduler.run_due()
    assert len(started) == 1
    job = svc.queue.get(started[0])
    assert job["kind"] == "backup.create" and job["payload"] == {"kind": "scheduled"}
    # Aynı plan bekleyen işi varken ikinci kez kuyruğa girmez
    with svc.db.tx() as c:
        c.execute("UPDATE schedules SET next_run_at='2000-01-01T00:00:00.000Z' WHERE key='backup.scheduled'")
    assert svc.scheduler.run_due() == started


def test_bekleme_suresi_ustel_ve_sinirli() -> None:
    assert 24 <= backoff_seconds(1) <= 36
    assert 48 <= backoff_seconds(2) <= 72
    assert backoff_seconds(30) <= 3600 * 1.2


def test_api_elle_baslatma_yalniz_izinli_turler(client, svc: Services) -> None:
    r = client.post("/api/jobs", json={"kind": "system.ping"})
    assert r.status_code == 202
    assert client.post("/api/jobs", json={"kind": "yok.boyle"}).status_code == 400
    time.sleep(0.01)
    assert client.get(f"/api/jobs/{r.json()['job_id']}").json()["kind"] == "system.ping"


def test_ayardan_yonetilen_plan_ayari_da_degistirir(svc: Services) -> None:
    """Gece taraması planı Arka Plan İşleri'nden kapatılınca ayar da kapanır; açılışta eski haline dönmez."""
    import json

    svc.scheduler.ensure_defaults()
    nightly = next(s for s in svc.scheduler.list() if s["key"] == "crawl.nightly")
    assert nightly["setting_key"] == "crawl.enabled" and nightly["last_skipped_tr"] is None
    svc.scheduler.update(nightly["id"], enabled=False)
    assert svc.settings.get("crawl.enabled") is False
    svc.scheduler.ensure_defaults()
    assert next(s for s in svc.scheduler.list() if s["key"] == "crawl.nightly")["enabled"] == 0
    # Son işin "atlandı" gerekçesi listede görünür.
    job_id, _ = svc.queue.enqueue("system.ping")
    with svc.db.tx() as c:
        c.execute("UPDATE jobs SET status='completed', result_json=? WHERE id=?",
                  (json.dumps({"skipped_tr": "Gece penceresi dışında"}), job_id))
        c.execute("UPDATE schedules SET last_job_id=? WHERE key='crawl.nightly'", (job_id,))
    row = next(s for s in svc.scheduler.list() if s["key"] == "crawl.nightly")
    assert row["last_skipped_tr"] == "Gece penceresi dışında" and row["last_job_status"] == "completed"


def test_zamanlayici_faz26_planlari_varsayilanlari_ve_ayar_esitlemesi(svc: Services) -> None:
    """Faz 26: gsc.sync_all / indexing.sync_engines_all (var olan indexing.engine_sync işini yeniden kullanır,
    yeni iş türü gerekmez) / indexing.auto_index planları varsayılanlarda var; auto_index'in açık/kapalılığı
    `indexing.auto_approve` ayarından gelir ve ayar değişince `ensure_defaults` ile yeniden eşitlenir."""
    svc.scheduler.ensure_defaults()
    by_key = {s["key"]: s for s in svc.scheduler.list()}
    assert by_key["gsc.sync_all"]["job_kind"] == "gsc.sync_all" and by_key["gsc.sync_all"]["enabled"] == 1
    assert by_key["indexing.sync_engines_all"]["job_kind"] == "indexing.engine_sync"
    assert by_key["indexing.sync_engines_all"]["enabled"] == 1
    assert by_key["indexing.auto_index"]["job_kind"] == "indexing.auto_index"
    assert by_key["indexing.auto_index"]["enabled"] == 1  # indexing.auto_approve varsayılan açık
    assert by_key["indexing.auto_index"]["setting_key"] == "indexing.auto_approve"

    svc.settings.update({"indexing.auto_approve": False})
    svc.scheduler.ensure_defaults()
    assert next(s for s in svc.scheduler.list() if s["key"] == "indexing.auto_index")["enabled"] == 0


def test_son_24_saat_ozeti_ve_api(client, svc: Services) -> None:
    """Arka Plan İşleri özeti: çalışan/kuyruk anlık; başarısız/tamamlanan yalnız son 24 saatte bitenler."""
    from pcc.timeutil import in_seconds

    ids = [svc.queue.enqueue("system.ping", dedupe_key=f"ozet-{i}")[0] for i in range(4)]
    with svc.db.tx() as c:
        c.execute("UPDATE jobs SET status='failed', finished_at=? WHERE id=?", (in_seconds(-3600), ids[0]))
        c.execute("UPDATE jobs SET status='failed', finished_at=? WHERE id=?", (in_seconds(-3 * 86400), ids[1]))
        c.execute("UPDATE jobs SET status='completed', finished_at=? WHERE id=?", (in_seconds(-60), ids[2]))
    out = svc.queue.recent()
    assert out["failed"] == 1 and out["completed"] == 1 and out["queued"] == 1 and out["running"] == 0
    assert out["hours"] == 24
    assert client.get("/api/jobs/recent").json() == out
    assert client.get("/api/jobs/recent", params={"hours": 96}).json()["failed"] == 2
    assert client.get("/api/jobs/recent", params={"hours": 0}).status_code == 422
