# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""API istek gövdeleri (pydantic). Yanıtlar servislerden gelen sözlüklerdir."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class ConnectionIn(BaseModel):
    kind: Literal["gsc", "repo", "coolify", "cloudflare", "bing", "indexnow", "psi", "ai", "server", "logs"]
    name: str = "varsayilan"
    config: dict[str, Any] = Field(default_factory=dict)


class ProjectCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    slug: str | None = Field(default=None, max_length=60)
    primary_domain: str | None = None
    aliases: list[str] = Field(default_factory=list)
    description: str | None = None
    server_ref: str | None = None
    notes: str | None = None
    tags: list[str] = Field(default_factory=list)
    connections: list[ConnectionIn] = Field(default_factory=list)


class ProjectUpdate(BaseModel):
    name: str | None = Field(default=None, max_length=120)
    status: Literal["active", "paused", "archived"] | None = None
    primary_domain: str | None = None
    description: str | None = None
    server_ref: str | None = None
    notes: str | None = None
    tags: list[str] | None = None
    local_repo_path: str | None = None


class HostIn(BaseModel):
    host: str
    role: Literal["primary", "alias", "api", "cdn", "other"] = "alias"


class DiscoveryRepo(BaseModel):
    path: str
    remote_name: str | None = None
    remote_url: str | None = None
    default_branch: str | None = None


class DiscoveryItem(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    slug: str | None = None
    primary_domain: str | None = None
    gsc_property: str | None = None
    repo: DiscoveryRepo | None = None
    server_ref: str | None = None
    tags: list[str] = Field(default_factory=list)


class DiscoveryApply(BaseModel):
    items: list[DiscoveryItem]


class JobCreate(BaseModel):
    kind: str
    payload: dict[str, Any] = Field(default_factory=dict)
    project_id: int | None = None


class ScheduleUpdate(BaseModel):
    enabled: bool | None = None
    interval_s: int | None = Field(default=None, ge=60)


class SettingsPatch(BaseModel):
    changes: dict[str, Any]


class CredentialIn(BaseModel):
    kind: str = Field(min_length=1, max_length=40)
    secret: str = Field(min_length=1, max_length=20000)
    meta: dict[str, Any] = Field(default_factory=dict)


class BackupCreate(BaseModel):
    note: str | None = Field(default=None, max_length=200)


class RestoreRequest(BaseModel):
    confirmation: str
    restart: bool = True


class NotificationsRead(BaseModel):
    ids: list[int] | None = None


class NotificationRuleIn(BaseModel):
    enabled: bool
    toast_enabled: bool
