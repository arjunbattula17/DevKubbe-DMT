# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Gündem Radarı (Faz 69): umre/hac haber kaynakları, konular, proje önerileri, günlük raporlar ve "Makale yazdır".

Yetki (server_guard): konu durumu, makale yazdırma, yazı bağlama (Faz 75) ve "şimdi tara" düzenleyiciye açık;
kaynak ekleme/düzenleme, proje ayarları ve "şimdi değerlendir" (Claude maliyeti) yalnız yönetici.
"""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from pcc.claude.fix_service import ClaudeFixError
from pcc.projects import ProjectNotFound
from pcc.radar import model
from pcc.radar.service import RadarError, RadarNotFound
from pcc.services import Services

router = APIRouter(prefix="/api/radar")

Kind = Literal["rss", "sitemap", "page"]
Lang = Literal["tr", "ar", "en"]
Filter = Literal["anahtar", "hepsi"]
UserStatus = Literal["yeni", "izleniyor", "yoksayildi", "taslak", "yayinda"]


def svc_of(request: Request) -> Services:
    return request.app.state.svc


def _run(fn: Any, *args: Any, **kwargs: Any) -> Any:
    try:
        return fn(*args, **kwargs)
    except (RadarNotFound, ProjectNotFound) as exc:
        raise HTTPException(404, str(exc)) from exc
    except (RadarError, ClaudeFixError) as exc:
        raise HTTPException(400, str(exc)) from exc


class SourceIn(BaseModel):
    name: str = Field(max_length=120)
    kind: Kind
    url: str = Field(max_length=500)
    link_prefix: str | None = Field(default=None, max_length=200)
    lang: Lang = "tr"
    filter: Filter = "anahtar"
    official: bool = False
    enabled: bool = True


class SourcePatch(BaseModel):
    name: str | None = Field(default=None, max_length=120)
    link_prefix: str | None = Field(default=None, max_length=200)
    lang: Lang | None = None
    filter: Filter | None = None
    official: bool | None = None
    enabled: bool | None = None


class SourceTestIn(BaseModel):
    kind: Kind
    url: str = Field(max_length=500)
    link_prefix: str | None = Field(default=None, max_length=200)


class ProjectIn(BaseModel):
    enabled: bool | None = None
    keywords: list[str] | None = Field(default=None, max_length=model.KEYWORDS_MAX * 2)
    reset_keywords: bool = False
    focus: str | None = Field(default=None, max_length=model.FOCUS_MAX + 100)


class StatusIn(BaseModel):
    project_id: int
    status: UserStatus
    # Gönderilmezse not değişmez; boş metin notu temizler.
    note: str | None = Field(default=None, max_length=model.NOTE_MAX)


class ArticleIn(BaseModel):
    project_id: int
    agent_id: int | None = None


class FetchIn(BaseModel):
    source_id: int | None = None


@router.get("")
def radar_overview(request: Request) -> dict[str, Any]:
    return svc_of(request).radar.overview()


@router.get("/topics")
def radar_topics(request: Request, project_id: int | None = None, status: str | None = None, q: str | None = None,
                 days: int | None = None, min_relevance: int | None = None, limit: int = 50,
                 offset: int = 0) -> dict[str, Any]:
    return _run(svc_of(request).radar.topics, project_id=project_id, status=status, q=(q or "")[:200] or None,
                days=days, min_relevance=min_relevance, limit=limit, offset=offset)


@router.get("/topics/{topic_id}")
def radar_topic(request: Request, topic_id: int) -> dict[str, Any]:
    return _run(svc_of(request).radar.topic, topic_id)


@router.post("/topics/{topic_id}/status")
def radar_topic_status(request: Request, topic_id: int, body: StatusIn) -> dict[str, Any]:
    sent = body.model_dump(exclude_unset=True)
    return _run(svc_of(request).radar.set_status, topic_id, body.project_id, body.status, note=body.note,
                set_note="note" in sent)


class DismissIn(BaseModel):
    dismissed: bool = True


@router.post("/topics/{topic_id}/dismiss")
def radar_topic_dismiss(request: Request, topic_id: int, body: DismissIn) -> dict[str, Any]:
    """Faz 70: konuyu listeden kaldırır / geri alır (silinmez)."""
    return _run(svc_of(request).radar.set_dismissed, topic_id, body.dismissed)


@router.post("/topics/{topic_id}/article")
def radar_topic_article(request: Request, topic_id: int, body: ArticleIn) -> dict[str, Any]:
    return _run(svc_of(request).radar.start_article, topic_id, body.project_id, agent_id=body.agent_id)


class PostIn(BaseModel):
    project_id: int
    slug: str = Field(min_length=1, max_length=300)
    kind: Literal["yeni", "guncelleme"] = "yeni"


class PostRemoveIn(BaseModel):
    project_id: int
    slug: str = Field(min_length=1, max_length=300)


@router.post("/topics/{topic_id}/posts")
def radar_topic_post_link(request: Request, topic_id: int, body: PostIn) -> dict[str, Any]:
    """Faz 75: "Yazıyı bağla" — Blog Merkezi'ndeki yazı bu konu için yazıldı/güncellendi (yalnız DevKubbe kaydı)."""
    return _run(svc_of(request).radar.link_post, topic_id, body.project_id, body.slug, body.kind)


@router.post("/topics/{topic_id}/posts/remove")
def radar_topic_post_unlink(request: Request, topic_id: int, body: PostRemoveIn) -> dict[str, Any]:
    """Faz 75: yazı bağlantısını kaldırır (silinmez; depodaki kayıt onu yeniden açmaz)."""
    return _run(svc_of(request).radar.unlink_post, topic_id, body.project_id, body.slug)


@router.get("/sources")
def radar_sources(request: Request) -> list[dict[str, Any]]:
    return svc_of(request).radar.sources()


@router.post("/sources")
def radar_source_add(request: Request, body: SourceIn) -> dict[str, Any]:
    return _run(svc_of(request).radar.add_source, body.model_dump())


@router.post("/sources/test")
def radar_source_test(request: Request, body: SourceTestIn) -> dict[str, Any]:
    return _run(svc_of(request).radar.test_source, body.model_dump())


@router.patch("/sources/{source_id}")
def radar_source_update(request: Request, source_id: int, body: SourcePatch) -> dict[str, Any]:
    return _run(svc_of(request).radar.update_source, source_id, body.model_dump(exclude_unset=True))


@router.get("/projects")
def radar_projects(request: Request) -> list[dict[str, Any]]:
    return svc_of(request).radar.projects()


@router.post("/projects/{project_id}")
def radar_project(request: Request, project_id: int, body: ProjectIn) -> dict[str, Any]:
    return _run(svc_of(request).radar.set_project, project_id, enabled=body.enabled, keywords=body.keywords,
                reset_keywords=body.reset_keywords, focus=body.focus)


@router.get("/reports")
def radar_reports(request: Request, limit: int = 30) -> list[dict[str, Any]]:
    return svc_of(request).radar.reports(limit)


@router.get("/reports/{day}")
def radar_report(request: Request, day: str) -> dict[str, Any]:
    return _run(svc_of(request).radar.report, day[:10])


@router.post("/fetch", status_code=202)
def radar_fetch(request: Request, body: FetchIn) -> dict[str, Any]:
    svc = svc_of(request)
    if body.source_id is not None:
        src = _run(svc.radar._source, body.source_id)
        title = f"Gündem Radarı: {src['name']} şimdi oku"
    else:
        title = "Gündem Radarı: tüm kaynakları şimdi oku"
    job_id, created = svc.queue.enqueue("radar.fetch", payload={"manual": True, "source_id": body.source_id},
                                        title_tr=title, dedupe_key=f"radar.fetch:{body.source_id or 'all'}")
    svc.audit.record("radar.fetch", title, actor_type="user", actor="kullanici", details={"job_id": job_id})
    return {"job_id": job_id, "created": created}


@router.post("/evaluate", status_code=202)
def radar_evaluate(request: Request) -> dict[str, Any]:
    svc = svc_of(request)
    job_id, created = svc.queue.enqueue("radar.evaluate", payload={}, title_tr="Gündem Radarı: şimdi değerlendir",
                                        dedupe_key="radar.evaluate:manual")
    svc.audit.record("radar.evaluate", "Gündem Radarı: Claude değerlendirmesi elle başlatıldı", actor_type="user",
                     actor="kullanici", details={"job_id": job_id})
    return {"job_id": job_id, "created": created}
