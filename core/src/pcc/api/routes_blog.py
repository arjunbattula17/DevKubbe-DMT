# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Blog Merkezi: sitelerin blog yazıları (kaynak + canlı analiz), akıllı canlı kontrol ve taslakları yayına alma.

Sunucuda kaynak GitHub ana dalının kopyasından okunur (Faz 43), canlı kontrol sunucunun tarayıcısıyla yapılır,
yayına alma isteyenin ajanına gider (Faz 44); bu yüzden uç noktalar iki kipte de açıktır (Faz 67)."""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from pcc.projects import ProjectError
from pcc.services import Services

router = APIRouter(prefix="/api")


def svc_of(request: Request) -> Services:
    return request.app.state.svc


def _run(fn: Any, *args: Any, **kwargs: Any) -> Any:
    try:
        return fn(*args, **kwargs)
    except ProjectError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.get("/blog/overview")
def blog_overview(request: Request) -> list[dict[str, Any]]:
    return svc_of(request).blog.overview()


@router.post("/blog/refresh-all")
def blog_refresh_all(request: Request) -> list[dict[str, Any]]:
    """Sayfa açılışı: tüm sitelerin kaynakları yeniden okunur, gereken yazılar canlı kontrole alınır."""
    return svc_of(request).blog.refresh_all()


@router.get("/blog/{project_id}/posts")
def blog_posts(request: Request, project_id: int) -> dict[str, Any]:
    return _run(svc_of(request).blog.posts, project_id)


@router.get("/blog/{project_id}/posts/{slug:path}")
def blog_post(request: Request, project_id: int, slug: str) -> dict[str, Any]:
    return _run(svc_of(request).blog.detail, project_id, slug)


@router.post("/blog/{project_id}/refresh")
def blog_refresh(request: Request, project_id: int) -> dict[str, Any]:
    return _run(svc_of(request).blog.refresh, project_id)


class ConfirmIn(BaseModel):
    confirm: bool = False


@router.post("/blog/{project_id}/recheck-all")
def blog_recheck_all(request: Request, project_id: int, body: ConfirmIn) -> dict[str, Any]:
    svc = svc_of(request)
    if not body.confirm:
        raise HTTPException(400, "Tüm yazıların canlı kontrolü siteye istek gönderir; onaylayarak başlatın")
    return _run(svc.blog.refresh, project_id, everything=True)


class SourceIn(BaseModel):
    adapter: Literal["auto", "ts_metadata", "frontmatter_md", "ts_post_files", "ts_array", "crawl_only"]


@router.put("/blog/{project_id}/source")
def blog_source(request: Request, project_id: int, body: SourceIn) -> dict[str, Any]:
    return _run(svc_of(request).blog.set_source, project_id, body.adapter)


class PublishIn(BaseModel):
    slugs: list[str] = Field(min_length=1, max_length=200)
    confirm: bool = False
    allow_no_image: bool = False   # Faz 70: kapak görseli gerekli taslağı yine de yayına al (açık onay)


@router.post("/blog/{project_id}/publish")
def blog_publish(request: Request, project_id: int, body: PublishIn) -> dict[str, Any]:
    """confirm=false önizleme döner (dosyaya dokunmaz); confirm=true yerel dosyaları değiştirir (push yok). Sunucuda
    dosya isteyenin bilgisayarındaki çalışma kopyasında, o bilgisayarın ajanıyla değişir (Faz 44)."""
    return _run(svc_of(request).blog.publish, project_id, body.slugs, confirm=body.confirm,
                allow_no_image=body.allow_no_image)


class ImageIn(BaseModel):
    # Base64 (arayüz görseli hedef biçime dönüştürüp küçültür; en çok 2,5 MB görsel).
    data: str = Field(min_length=8, max_length=3_500_000)


@router.post("/blog/{project_id}/posts/{slug:path}/image")
def blog_post_image(request: Request, project_id: int, slug: str, body: ImageIn) -> dict[str, Any]:
    """Faz 70: taslağın kapak görselini yazar (yalnız görsel dosyası; sunucuda isteyenin ajanında). Push yok."""
    return _run(svc_of(request).blog.put_image, project_id, slug, body.data)


class StrategyIn(BaseModel):
    content: str = Field(min_length=1, max_length=200_000)


@router.get("/blog-strategies")
def blog_strategies(request: Request) -> list[dict[str, Any]]:
    """Faz 70: projelerin makale stratejisi (MAKALE-STRATEJISI.md) durumu."""
    return svc_of(request).blog.strategies()


@router.get("/blog-strategies/{project_id}")
def blog_strategy(request: Request, project_id: int) -> dict[str, Any]:
    return _run(svc_of(request).blog.strategy, project_id)


@router.put("/blog-strategies/{project_id}")
def blog_strategy_save(request: Request, project_id: int, body: StrategyIn) -> dict[str, Any]:
    return _run(svc_of(request).blog.save_strategy, project_id, body.content)
