# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Uygulama Mağazası uç noktaları.

- Faz 47: proje başına Android/iOS kaydı, halka açık kaynaktan elle/otomatik kontrol.
- Faz 48: Uygulamalar bölümü (`/api/apps…`) ve mağaza geliştirici hesapları (`/api/appstore/accounts…`, sunucuda
  yalnız yönetici). Gizli değerler yalnız yazılır, hiçbir yanıtta dönmez.
- Faz 48b: Play Console okuması (`/api/apps/console/read`, `/api/apps/{id}/console/read`) ve uygulamanın Play
  Console adresini elle bağlama (`/api/apps/{id}/console-link`) — yalnız yönetici (ortak Chrome profili).
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from pcc.appstore.service import AppStoreError
from pcc.context import current_user
from pcc.services import Services
from pcc.team.access import can_see

router = APIRouter(prefix="/api")


def svc_of(request: Request) -> Services:
    return request.app.state.svc


def _require_admin_for_account(needed: bool = True) -> None:
    """Hesaba bağlamak dış hesabı kullanmaktır: sunucuda yalnız yönetici (masaüstünde kullanıcı yok, serbest)."""
    user = current_user.get()
    if needed and user is not None and user.role != "admin":
        raise HTTPException(403, "Uygulamayı mağaza hesabına yalnız yönetici bağlayabilir")


def _visible_listing(svc: Services, listing_id: int) -> dict[str, Any]:
    row = svc.db.one("SELECT id, project_id FROM app_store_listings WHERE id=? AND archived_at IS NULL",
                     (listing_id,))
    if row is None or not can_see(svc.db, row["project_id"]):
        raise HTTPException(404, "Uygulama bulunamadı")
    return row


class AppStoreListingCreate(BaseModel):
    platform: str
    store_id: str = Field(max_length=200)
    label: str | None = Field(default=None, max_length=120)
    account_id: int | None = None


class AppCreate(AppStoreListingCreate):
    project_id: int


@router.get("/projects/{project_id}/appstore")
def appstore_list(request: Request, project_id: int) -> list[dict[str, Any]]:
    return svc_of(request).appstore.list_for_project(project_id)


def _add(svc: Services, project_id: int, body: AppStoreListingCreate) -> dict[str, Any]:
    _require_admin_for_account(body.account_id is not None)
    try:
        listing = svc.appstore.add(project_id, body.platform, body.store_id, body.label, account_id=body.account_id)
    except AppStoreError as exc:
        raise HTTPException(400, str(exc)) from exc
    svc.audit.record("appstore.add", f"Mağaza kaydı eklendi: {body.platform}:{body.store_id}", actor_type="user",
                     actor="kullanici", project_id=project_id, risk="B",
                     details={"listing_id": listing["id"], "account_id": body.account_id})
    if body.account_id is not None:
        svc.queue.enqueue("appstore.sync", payload={"listing_id": listing["id"]}, project_id=project_id,
                          dedupe_key=f"appstore.sync:{listing['id']}", title_tr="Uygulama: ilk eşitleme")
    svc.queue.enqueue("appstore.check", payload={"listing_id": listing["id"]}, project_id=project_id,
                      dedupe_key=f"appstore.check:{listing['id']}", title_tr="Uygulama mağazası: ilk kontrol")
    return listing


@router.post("/projects/{project_id}/appstore", status_code=201)
def appstore_add(request: Request, project_id: int, body: AppStoreListingCreate) -> dict[str, Any]:
    return _add(svc_of(request), project_id, body)


@router.delete("/appstore/{listing_id}", status_code=204)
def appstore_remove(request: Request, listing_id: int) -> None:
    svc = svc_of(request)
    row = _visible_listing(svc, listing_id)
    svc.appstore.remove(listing_id)
    svc.audit.record("appstore.remove", "Mağaza kaydı kaldırıldı (arşivlendi; geçmiş korunur)", actor_type="user",
                     actor="kullanici", project_id=row["project_id"], risk="B", details={"listing_id": listing_id})


@router.post("/appstore/{listing_id}/check", status_code=202)
def appstore_check(request: Request, listing_id: int) -> dict[str, Any]:
    svc = svc_of(request)
    row = _visible_listing(svc, listing_id)
    job_id, created = svc.queue.enqueue("appstore.check", payload={"listing_id": listing_id},
                                        project_id=row["project_id"], dedupe_key=f"appstore.check:{listing_id}",
                                        title_tr="Uygulama mağazası: şimdi kontrol et")
    svc.audit.record("appstore.check", "Mağaza kontrolü başlatıldı (elle)", actor_type="user", actor="kullanici",
                     risk="B", details={"job_id": job_id, "listing_id": listing_id})
    return {"job_id": job_id, "created": created}


# --- Faz 48: Uygulamalar bölümü -----------------------------------------------------------------------------
@router.get("/apps")
def apps_list(request: Request) -> list[dict[str, Any]]:
    return svc_of(request).appstore.views.list_apps()


# `/apps/{listing_id}` yolundan önce tanımlı kalmalı; yoksa "overview" uygulama kimliği sanılır (422).
@router.get("/apps/overview")
def apps_overview(request: Request, days: int = 30) -> dict[str, Any]:
    return svc_of(request).appstore.views.overview(days)


@router.post("/apps", status_code=201)
def apps_add(request: Request, body: AppCreate) -> dict[str, Any]:
    svc = svc_of(request)
    if not can_see(svc.db, body.project_id):
        raise HTTPException(404, "Proje bulunamadı")
    return _add(svc, body.project_id, body)


@router.get("/apps/{listing_id}")
def apps_detail(request: Request, listing_id: int) -> dict[str, Any]:
    svc = svc_of(request)
    _visible_listing(svc, listing_id)
    out = svc.appstore.views.detail(listing_id)
    if out is None:
        raise HTTPException(404, "Uygulama bulunamadı")
    return out


@router.get("/apps/{listing_id}/metrics")
def apps_metrics(request: Request, listing_id: int, days: int = 90) -> dict[str, Any]:
    svc = svc_of(request)
    _visible_listing(svc, listing_id)
    return svc.appstore.views.metrics(listing_id, days)


@router.get("/apps/{listing_id}/reviews")
def apps_reviews(request: Request, listing_id: int, rating: int | None = None, q: str | None = None,
                 unanswered: bool = False, limit: int = 50, offset: int = 0) -> dict[str, Any]:
    svc = svc_of(request)
    _visible_listing(svc, listing_id)
    return svc.appstore.views.reviews(listing_id, rating=rating, q=(q or "")[:100], unanswered=unanswered,
                                      limit=limit, offset=offset)


class AppSync(BaseModel):
    sections: list[str] | None = None


@router.post("/apps/{listing_id}/sync", status_code=202)
def apps_sync(request: Request, listing_id: int, body: AppSync | None = None) -> dict[str, Any]:
    svc = svc_of(request)
    row = _visible_listing(svc, listing_id)
    account = svc.db.scalar("SELECT account_id FROM app_store_listings WHERE id=?", (listing_id,))
    if account is None:
        raise HTTPException(400, "Bu uygulama bir mağaza hesabına bağlı değil (Uygulamalar → Hesaplar)")
    payload: dict[str, Any] = {"listing_id": listing_id}
    if body is not None and body.sections:
        payload["sections"] = body.sections[:10]
    job_id, created = svc.queue.enqueue("appstore.sync", payload=payload, project_id=row["project_id"],
                                        dedupe_key=f"appstore.sync:{listing_id}",
                                        title_tr="Uygulama: şimdi eşitle")
    svc.audit.record("appstore.sync", "Uygulama eşitlemesi başlatıldı (elle)", actor_type="user", actor="kullanici",
                     project_id=row["project_id"], risk="A", details={"job_id": job_id, "listing_id": listing_id})
    return {"job_id": job_id, "created": created}


class AppUpdate(BaseModel):
    label: str | None = Field(default=None, max_length=120)
    enabled: bool | None = None
    account_id: int | None = None
    unlink: bool = False


@router.patch("/apps/{listing_id}")
def apps_update(request: Request, listing_id: int, body: AppUpdate) -> dict[str, Any]:
    svc = svc_of(request)
    row = _visible_listing(svc, listing_id)
    _require_admin_for_account(body.account_id is not None or body.unlink)
    try:
        svc.appstore.update(listing_id, label=body.label, enabled=body.enabled, account_id=body.account_id,
                            unlink=body.unlink)
    except AppStoreError as exc:
        raise HTTPException(400, str(exc)) from exc
    svc.audit.record("appstore.update", "Uygulama kaydı güncellendi", actor_type="user", actor="kullanici",
                     project_id=row["project_id"], risk="B",
                     details={"listing_id": listing_id, **body.model_dump(exclude_none=True)})
    if body.account_id is not None:
        svc.queue.enqueue("appstore.sync", payload={"listing_id": listing_id}, project_id=row["project_id"],
                          dedupe_key=f"appstore.sync:{listing_id}", title_tr="Uygulama: ilk eşitleme")
    out = svc.appstore.views.detail(listing_id)
    assert out is not None
    return out


@router.post("/apps/{listing_id}/analytics/start")
def apps_analytics_start(request: Request, listing_id: int) -> dict[str, Any]:
    svc = svc_of(request)
    _visible_listing(svc, listing_id)
    _require_admin_for_account()
    return svc.appstore.sync.start_analytics(listing_id)


# --- Faz 48b: Play Console (Chrome ile salt-okunur) — tetikleme ve elle bağlama yalnız yönetici --------------
def _require_admin(message: str) -> None:
    user = current_user.get()
    if user is not None and user.role != "admin":
        raise HTTPException(403, message)


def _enqueue_console(svc: Services, listing_ids: list[int] | None, project_id: int | None) -> dict[str, Any]:
    payload: dict[str, Any] = {"manual": True}
    if listing_ids:
        payload["listing_ids"] = listing_ids
    key = f"appstore.console:{listing_ids[0]}" if listing_ids and len(listing_ids) == 1 else "appstore.console:all"
    job_id, created = svc.queue.enqueue("appstore.console", payload=payload, project_id=project_id, dedupe_key=key,
                                        title_tr="Play Console: şimdi oku")
    svc.audit.record("appstore.console.start", "Play Console okuması başlatıldı (elle, salt-okunur)",
                     actor_type="user", actor="kullanici", project_id=project_id, risk="A",
                     details={"job_id": job_id, "listing_ids": listing_ids})
    return {"job_id": job_id, "created": created}


@router.post("/apps/console/read", status_code=202)
def apps_console_read_all(request: Request) -> dict[str, Any]:
    _require_admin("Play Console okumasını yalnız yönetici başlatabilir")
    return _enqueue_console(svc_of(request), None, None)


@router.post("/apps/{listing_id}/console/read", status_code=202)
def apps_console_read(request: Request, listing_id: int) -> dict[str, Any]:
    svc = svc_of(request)
    row = _visible_listing(svc, listing_id)
    _require_admin("Play Console okumasını yalnız yönetici başlatabilir")
    if svc.db.scalar("SELECT platform FROM app_store_listings WHERE id=?", (listing_id,)) != "android":
        raise HTTPException(400, "Play Console yalnız Android uygulamalarında okunur")
    return _enqueue_console(svc, [listing_id], row["project_id"])


class ConsoleLink(BaseModel):
    url: str | None = Field(default=None, max_length=500)


@router.put("/apps/{listing_id}/console-link")
def apps_console_link(request: Request, listing_id: int, body: ConsoleLink) -> dict[str, Any]:
    svc = svc_of(request)
    row = _visible_listing(svc, listing_id)
    _require_admin("Play Console adresini yalnız yönetici bağlayabilir")
    out = svc.appstore.console.link(listing_id, body.url)
    svc.audit.record("appstore.console.link", "Play Console adresi " + ("bağlandı" if out["linked"] else "kaldırıldı"),
                     actor_type="user", actor="kullanici", project_id=row["project_id"], risk="B",
                     details={"listing_id": listing_id, **out})
    return out


# --- Faz 48: mağaza geliştirici hesapları (sunucuda ADMIN_ONLY) ---------------------------------------------
class IosAccountCreate(BaseModel):
    label: str = Field(default="", max_length=120)
    issuer_id: str = Field(max_length=64)
    key_id: str = Field(max_length=32)
    private_key: str = Field(max_length=4000)
    vendor_number: str | None = Field(default=None, max_length=20)


class AndroidAccountCreate(BaseModel):
    label: str = Field(default="", max_length=120)
    service_account_json: str = Field(max_length=20000)
    bucket: str | None = Field(default=None, max_length=300)


class AccountUpdate(BaseModel):
    label: str | None = Field(default=None, max_length=120)
    vendor_number: str | None = Field(default=None, max_length=20)
    bucket: str | None = Field(default=None, max_length=300)


@router.get("/appstore/accounts")
def accounts_list(request: Request) -> list[dict[str, Any]]:
    return svc_of(request).appstore.accounts.list()


@router.post("/appstore/accounts/ios", status_code=201)
def accounts_add_ios(request: Request, body: IosAccountCreate) -> dict[str, Any]:
    return svc_of(request).appstore.accounts.add_ios(label=body.label, issuer_id=body.issuer_id, key_id=body.key_id,
                                                     private_key=body.private_key, vendor_number=body.vendor_number)


@router.post("/appstore/accounts/android", status_code=201)
def accounts_add_android(request: Request, body: AndroidAccountCreate) -> dict[str, Any]:
    return svc_of(request).appstore.accounts.add_android(label=body.label,
                                                         service_account_json=body.service_account_json,
                                                         bucket=body.bucket)


@router.patch("/appstore/accounts/{account_id}")
def accounts_update(request: Request, account_id: int, body: AccountUpdate) -> dict[str, Any]:
    return svc_of(request).appstore.accounts.update(account_id, label=body.label, vendor_number=body.vendor_number,
                                                    bucket=body.bucket)


@router.delete("/appstore/accounts/{account_id}", status_code=204)
def accounts_remove(request: Request, account_id: int) -> None:
    svc_of(request).appstore.accounts.remove(account_id)


@router.post("/appstore/accounts/{account_id}/test")
def accounts_test(request: Request, account_id: int) -> dict[str, Any]:
    return svc_of(request).appstore.accounts.test(account_id)


@router.get("/appstore/accounts/{account_id}/remote-apps")
def accounts_remote_apps(request: Request, account_id: int) -> list[dict[str, Any]]:
    return svc_of(request).appstore.accounts.remote_apps(account_id)
