# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Alan adı olmayan proje (yalnız repo, ör. PCC'nin kendisi) için haftalık GEO/güvenlik işi açılmaz."""

from types import SimpleNamespace

from pcc.crawl.jobs import _queue_weekly_scans
from pcc.services import Services


def _queued(svc: Services, pid: int) -> set[str]:
    return {r["kind"] for r in svc.db.query("SELECT kind FROM jobs WHERE project_id=?", (pid,))}


def test_alan_adsiz_projede_haftalik_tarama_kuyruga_girmez(svc: Services) -> None:
    pid = svc.projects.create({"name": "Yalniz Repo"})["id"]
    _queue_weekly_scans(SimpleNamespace(svc=svc), pid)  # type: ignore[arg-type]
    assert not _queued(svc, pid) & {"geo.scan", "security.scan"}


def test_alan_adli_projede_haftalik_tarama_kuyruga_girer(svc: Services) -> None:
    pid = svc.projects.create({"name": "Site", "primary_domain": "ornek.com"})["id"]
    _queue_weekly_scans(SimpleNamespace(svc=svc), pid)  # type: ignore[arg-type]
    expected = {k for k in ("geo.scan", "security.scan") if svc.registry.has(k)}
    assert expected and _queued(svc, pid) >= expected
