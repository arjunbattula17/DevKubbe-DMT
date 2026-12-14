# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Sunucu kipi uç noktaları: giriş + 2FA, oturumlar (cihazlar), kullanıcı yönetimi, yerel ajanlar ve ajan iş akışı.
Masaüstü kipinde bu uç noktalar kullanılmaz (giriş yoktur); yalnızca /api/auth/status ve /api/agent-client çalışır."""

from __future__ import annotations

import json
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field

from pcc import compat
from pcc.auth import SESSION_TTL, AuthError, AuthInputError, SessionInfo
from pcc.context import current_agent, current_user
from pcc.server_guard import SESSION_COOKIE
from pcc.services import Services

router = APIRouter(prefix="/api")
MAX_UPLOAD = 300 * 1024 * 1024


def svc_of(request: Request) -> Services:
    return request.app.state.svc


def _server(svc: Services) -> None:
    if not svc.cfg.server:
        raise AuthInputError("Bu işlem yalnızca DevKubbe sunucusunda kullanılabilir")


def _me() -> SessionInfo:
    info = current_user.get()
    if info is None:
        raise AuthError("Oturum açmanız gerekiyor")
    return info


def _ip(request: Request) -> str | None:
    return request.client.host if request.client else None


def _set_cookie(svc: Services, response: Response, token: str, kind: str, scope: str) -> None:
    secure = (svc.cfg.public_url or "").startswith("https://")
    max_age = 15 * 60 if scope == "enroll" else int(SESSION_TTL[kind].total_seconds())
    response.set_cookie(SESSION_COOKIE, token, max_age=max_age, httponly=True, secure=secure, samesite="strict",
                        path="/")


def _session_reply(svc: Services, response: Response, result: dict[str, Any], kind: str) -> dict[str, Any]:
    """Tarayıcıya belirteç gövdede verilmez (HttpOnly çerez); masaüstü uygulaması belirteci gövdeden alır."""
    if result.get("stage") in ("enroll", "done") and kind == "browser":
        _set_cookie(svc, response, result["token"], kind, result["scope"])
        return {k: v for k, v in result.items() if k != "token"}
    return result


# --- giriş ---------------------------------------------------------------------------------------------
class LoginIn(BaseModel):
    username: str = Field(min_length=1, max_length=60)
    password: str = Field(min_length=1, max_length=256)
    client: Literal["browser", "desktop"] = "browser"
    device_name: str | None = Field(None, max_length=80)


class TotpIn(BaseModel):
    challenge: str = Field(min_length=10, max_length=100)
    code: str = Field(min_length=6, max_length=20)
    client: Literal["browser", "desktop"] = "browser"


class CodeIn(BaseModel):
    code: str = Field(min_length=6, max_length=20)


class PasswordIn(BaseModel):
    current: str = Field(min_length=1, max_length=256)
    new: str = Field(min_length=1, max_length=256)


@router.get("/auth/status")
def auth_status(request: Request) -> dict[str, Any]:
    svc = svc_of(request)
    return {"mode": svc.cfg.mode, "version": svc.cfg.version, "login_required": svc.cfg.server,
            "setup_done": svc.auth.count_users() > 0 if svc.cfg.server else True,
            "min_client_version": compat.MIN_CLIENT_VERSION}


@router.post("/auth/login")
def login(request: Request, response: Response, body: LoginIn) -> dict[str, Any]:
    svc = svc_of(request)
    _server(svc)
    if body.client == "browser" and not svc.cfg.browser_access:
        raise AuthInputError("Bu sunucuda tarayıcıdan giriş kapalı; DevKubbe masaüstü uygulamasını kullanın")
    result = svc.auth.login(body.username, body.password, kind=body.client, device_name=body.device_name,
                            user_agent=request.headers.get("user-agent"), ip=_ip(request))
    return _session_reply(svc, response, result, body.client)


@router.post("/auth/login/totp")
def login_totp(request: Request, response: Response, body: TotpIn) -> dict[str, Any]:
    svc = svc_of(request)
    _server(svc)
    result = svc.auth.login_second_factor(body.challenge, body.code, ip=_ip(request))
    return _session_reply(svc, response, result, result["kind"])


@router.post("/auth/logout")
def logout(request: Request, response: Response) -> dict[str, Any]:
    svc = svc_of(request)
    svc.auth.logout(_me())
    response.delete_cookie(SESSION_COOKIE, path="/")
    return {"ok": True}


@router.get("/auth/me")
def me(request: Request) -> dict[str, Any]:
    return svc_of(request).auth.me(_me())


@router.post("/auth/2fa/setup")
def totp_setup(request: Request) -> dict[str, Any]:
    return svc_of(request).auth.enroll_begin(_me())


@router.post("/auth/2fa/confirm")
def totp_confirm(request: Request, body: CodeIn) -> dict[str, Any]:
    return svc_of(request).auth.enroll_confirm(_me(), body.code)


@router.get("/auth/sessions")
def my_sessions(request: Request) -> list[dict[str, Any]]:
    info = _me()
    return svc_of(request).auth.sessions(info.user_id, info.session_id)


@router.delete("/auth/sessions/{session_id}")
def revoke_my_session(request: Request, session_id: int) -> dict[str, Any]:
    svc_of(request).auth.revoke_session(_me(), session_id)
    return {"ok": True}


@router.post("/auth/password")
def change_password(request: Request, body: PasswordIn) -> dict[str, Any]:
    svc_of(request).auth.change_password(_me(), body.current, body.new)
    return {"ok": True}


# --- kullanıcı yönetimi (yönetici) -------------------------------------------------------------------
class UserIn(BaseModel):
    username: str = Field(min_length=3, max_length=40)
    password: str = Field(min_length=1, max_length=256)
    role: Literal["admin", "editor", "viewer"] = "editor"
    display_name: str | None = Field(None, max_length=80)


class UserPatch(BaseModel):
    role: Literal["admin", "editor", "viewer"] | None = None
    disabled: bool | None = None
    display_name: str | None = Field(None, max_length=80)
    github_login: str | None = Field(None, max_length=40)
    git_emails: list[str] | None = Field(None, max_length=10)


@router.get("/users")
def users(request: Request) -> list[dict[str, Any]]:
    return svc_of(request).auth.list_users()


@router.post("/users", status_code=201)
def create_user(request: Request, body: UserIn) -> dict[str, Any]:
    svc = svc_of(request)
    _server(svc)
    return svc.auth.create_user(body.username, body.password, role=body.role, display_name=body.display_name,
                                actor=_me().username, must_change_password=True)


@router.patch("/users/{user_id}")
def update_user(request: Request, user_id: int, body: UserPatch) -> dict[str, Any]:
    return svc_of(request).auth.update_user(user_id, role=body.role, disabled=body.disabled,
                                            display_name=body.display_name, github_login=body.github_login,
                                            git_emails=body.git_emails, actor=_me().username)


@router.post("/users/{user_id}/reset-password")
def reset_password(request: Request, user_id: int) -> dict[str, Any]:
    return {"temporary_password": svc_of(request).auth.reset_password(user_id, actor=_me().username)}


@router.post("/users/{user_id}/reset-2fa")
def reset_2fa(request: Request, user_id: int) -> dict[str, Any]:
    svc_of(request).auth.reset_2fa(user_id, actor=_me().username)
    return {"ok": True}


@router.get("/users/{user_id}/sessions")
def user_sessions(request: Request, user_id: int) -> list[dict[str, Any]]:
    return svc_of(request).auth.sessions(user_id)


@router.delete("/users/{user_id}/sessions/{session_id}")
def revoke_user_session(request: Request, user_id: int, session_id: int) -> dict[str, Any]:
    svc_of(request).auth.revoke_session(_me(), session_id, any_user=True)
    return {"ok": True}


# --- yerel ajanlar: kayıt ve yönetim -------------------------------------------------------------------
class AgentRegisterIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    capabilities: list[str] = Field(default_factory=list, max_length=300)


class AgentCapsIn(BaseModel):
    capabilities: list[str] = Field(default_factory=list, max_length=300)


@router.post("/agents/register", status_code=201)
def register_agent(request: Request, body: AgentRegisterIn) -> dict[str, Any]:
    svc = svc_of(request)
    _server(svc)
    return svc.auth.register_agent(_me(), body.name, body.capabilities)


@router.get("/agents/list")
def agents(request: Request) -> list[dict[str, Any]]:
    return svc_of(request).auth.list_agents()


@router.post("/agents/revoke/{agent_id}")
def revoke_agent(request: Request, agent_id: int) -> dict[str, Any]:
    svc_of(request).auth.revoke_agent(agent_id, actor=_me().username)
    return {"ok": True}


@router.put("/agents/{agent_id}/capabilities")
def agent_capabilities(request: Request, agent_id: int, body: AgentCapsIn) -> dict[str, Any]:
    """Yönetici: ajana verilen yetkiler (ör. Google işleri için 'chrome-gsc' yalnız burada verilir)."""
    return svc_of(request).auth.set_agent_capabilities(agent_id, body.capabilities, actor=_me().username)


# --- kişinin kendi bilgisayarları (Faz 44) --------------------------------------------------------------
@router.get("/auth/agents")
def my_agents(request: Request) -> list[dict[str, Any]]:
    svc = svc_of(request)
    _server(svc)
    return svc.auth.my_agents(_me())


@router.post("/auth/agents", status_code=201)
def register_my_agent(request: Request, body: AgentRegisterIn) -> dict[str, Any]:
    svc = svc_of(request)
    _server(svc)
    return svc.auth.register_agent(_me(), body.name, body.capabilities)


@router.delete("/auth/agents/{agent_id}")
def revoke_my_agent(request: Request, agent_id: int) -> dict[str, Any]:
    svc = svc_of(request)
    me = _me()
    svc.auth.revoke_agent(agent_id, actor=me.username, owner_id=me.user_id)
    return {"ok": True}


@router.get("/team/agents")
def team_agents(request: Request) -> list[dict[str, Any]]:
    """Ekipte bağlı bilgisayarlar ("Deniz'in bilgisayarı çevrimiçi"); belirteç ve klasör yolu içermez."""
    svc = svc_of(request)
    _server(svc)
    return svc.auth.team_agents()


# --- ajan iş akışı (ajan belirteciyle) ----------------------------------------------------------------
class HeartbeatIn(BaseModel):
    capabilities: list[str] = Field(default_factory=list, max_length=300)
    version: str | None = Field(None, max_length=40)


class ClaimIn(BaseModel):
    capabilities: list[str] = Field(default_factory=list, max_length=300)


class NextIn(BaseModel):
    capabilities: list[str] = Field(default_factory=list, max_length=300)
    version: str | None = Field(None, max_length=40)
    wait: float = Field(25, ge=0, le=25)


class EventsIn(BaseModel):
    events: list[dict[str, Any]] = Field(default_factory=list, max_length=200)


class CompleteIn(BaseModel):
    result: Any = None
    capabilities: list[str] | None = Field(None, max_length=300)


class ProgressIn(BaseModel):
    progress: float | None = Field(None, ge=0, le=1)
    text: str | None = Field(None, max_length=300)


class FailIn(BaseModel):
    error: str = Field(min_length=1, max_length=2000)


def _check_agent_version(version: str | None) -> None:
    """Faz 46: eski ajan iş almaz; masaüstü uygulaması bu iletiyi "Son hata" olarak gösterir."""
    if compat.older(version, compat.MIN_CLIENT_VERSION):
        raise HTTPException(426, compat.outdated_tr(version))


def _agent():
    agent = current_agent.get()
    if agent is None:
        raise AuthError("Geçersiz ajan belirteci")
    return agent


@router.post("/agent/heartbeat")
def agent_heartbeat(request: Request, body: HeartbeatIn) -> dict[str, Any]:
    svc = svc_of(request)
    _check_agent_version(body.version)
    svc.auth.agent_seen(_agent(), capabilities=body.capabilities, version=body.version)
    return {"ok": True, "server_version": svc.cfg.version, "min_client_version": compat.MIN_CLIENT_VERSION}


@router.post("/agent/claim", response_model=None)
def agent_claim(request: Request, body: ClaimIn) -> dict[str, Any] | Response:
    svc = svc_of(request)
    agent = _agent()
    svc.auth.agent_seen(agent)
    allowed = [c for c in body.capabilities if c in agent.capabilities]  # boş yetki listesi = hiçbir iş
    job = svc.queue.claim_for_agent(agent.agent_id, allowed)
    return job if job else Response(status_code=204)


@router.post("/agent/next", response_model=None)
def agent_next(request: Request, body: NextIn) -> dict[str, Any] | Response:
    """Faz 44: uzun yoklama — ajana uygun bekleyen çağrı varsa hemen, yoksa en çok `wait` sn sonra 204."""
    svc = svc_of(request)
    _server(svc)
    agent = _agent()
    _check_agent_version(body.version)
    svc.auth.agent_seen(agent, capabilities=body.capabilities, version=body.version)
    call = svc.hub.next_call(agent, wait=body.wait)
    return call if call else Response(status_code=204)


def _call_guard(fn, *args):
    try:
        return fn(*args)
    except PermissionError as exc:
        raise AuthInputError(str(exc)) from exc


@router.post("/agent/calls/{call_id}/events")
def agent_call_events(request: Request, call_id: int, body: EventsIn) -> dict[str, Any]:
    return _call_guard(svc_of(request).hub.post_events, _agent().agent_id, call_id, body.events)


@router.post("/agent/calls/{call_id}/complete")
def agent_call_complete(request: Request, call_id: int, body: CompleteIn) -> dict[str, Any]:
    svc = svc_of(request)
    agent = _agent()
    if body.capabilities is not None:
        svc.hub.touch(agent, reported=body.capabilities)
    _call_guard(svc.hub.complete, agent.agent_id, call_id, body.result)
    return {"ok": True}


@router.post("/agent/calls/{call_id}/fail")
def agent_call_fail(request: Request, call_id: int, body: FailIn) -> dict[str, Any]:
    _call_guard(svc_of(request).hub.fail, _agent().agent_id, call_id, body.error)
    return {"ok": True}


@router.post("/agent/jobs/{job_id}/progress")
def agent_progress(request: Request, job_id: int, body: ProgressIn) -> dict[str, Any]:
    cancel = svc_of(request).queue.agent_progress(job_id, _agent().agent_id, body.progress, body.text)
    return {"cancel": cancel}


@router.post("/agent/jobs/{job_id}/fail")
def agent_fail(request: Request, job_id: int, body: FailIn) -> dict[str, Any]:
    status = svc_of(request).queue.agent_fail(job_id, _agent().agent_id, body.error)
    return {"status": status}


@router.post("/agent/jobs/{job_id}/legacy-gsc")
async def agent_legacy_upload(request: Request, job_id: int) -> dict[str, Any]:
    """Ajanın aldığı eski gsc.db kopyası akışla diske yazılır (bellekte tutulmaz), sunucuda doğrulanıp içe alınır."""
    import anyio

    svc = svc_of(request)
    agent = _agent()
    await anyio.to_thread.run_sync(svc.queue.agent_progress, job_id, agent.agent_id, 0.5, "Sunucuda doğrulanıyor")
    try:
        counts = json.loads(request.headers.get("x-pcc-source-counts") or "{}")
        if not isinstance(counts, dict) or not all(isinstance(v, int) for v in counts.values()):
            raise ValueError
    except ValueError as exc:
        raise AuthInputError("X-PCC-Source-Counts başlığı geçersiz") from exc
    dest = svc.legacy.new_snapshot_path()
    size = 0
    try:
        with dest.open("wb") as fh:
            async for chunk in request.stream():
                size += len(chunk)
                if size > MAX_UPLOAD:
                    raise AuthInputError("Gönderilen kopya çok büyük")
                fh.write(chunk)
        result = await anyio.to_thread.run_sync(
            lambda: svc.legacy.ingest(dest, counts, source_label=f"yerel ajan: {agent.name}"))
    except Exception:
        dest.unlink(missing_ok=True)
        raise
    await anyio.to_thread.run_sync(svc.queue.agent_complete, job_id, agent.agent_id, result)
    return result


# --- bu bilgisayar yerel ajan olarak (masaüstü çekirdeği) ----------------------------------------------
class AgentClientIn(BaseModel):
    server_url: str = Field(min_length=8, max_length=300)
    token: str = Field(min_length=10, max_length=200)


def _desktop(svc: Services) -> None:
    if svc.cfg.server:
        raise AuthInputError("Yerel ajan ayarı yalnızca masaüstü uygulamasında yapılır")


@router.get("/agent-client")
def agent_client_status(request: Request) -> dict[str, Any]:
    svc = svc_of(request)
    _desktop(svc)
    return svc.agent_client.status()


@router.put("/agent-client")
def agent_client_configure(request: Request, body: AgentClientIn) -> dict[str, Any]:
    svc = svc_of(request)
    _desktop(svc)
    return svc.agent_client.configure(body.server_url, body.token)


@router.delete("/agent-client")
def agent_client_disable(request: Request) -> dict[str, Any]:
    svc = svc_of(request)
    _desktop(svc)
    return svc.agent_client.disable()


class RepoMapIn(BaseModel):
    slug: str = Field(min_length=1, max_length=100)
    path: str | None = Field(None, max_length=500)


@router.put("/agent-client/repos")
def agent_client_map_repo(request: Request, body: RepoMapIn) -> dict[str, Any]:
    """Bu bilgisayardaki klasörü sunucudaki projeye bağlar (`path` boş: bağı kaldırır); yol yalnız burada durur."""
    svc = svc_of(request)
    _desktop(svc)
    svc.agent_client.map_repo(body.slug, body.path or None)
    return svc.agent_client.status()
