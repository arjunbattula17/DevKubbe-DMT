# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Kontrol Takvimi oturumlarının kendiliğinden kapanması (2026-11-02): Claude turu `DONE_MARKER` ile bitirince CLI'nin
HTTP Stop hook'u PCC'ye haber verir, PCC pencereyi kapatır ve sıradaki takvim oturumu açılabilir. Gerçek `claude` ve
konsol açılmaz — hook isteği yerel dinleyiciye testten gönderilir, `subprocess.Popen` ve `_kill_tree` sahtelenir."""

from __future__ import annotations

import json
import subprocess
import urllib.error
import urllib.request
import uuid
from pathlib import Path
from typing import Any

import pytest

from pcc.claude import runner as runner_mod
from pcc.claude.runner import (
    DONE_MARKER,
    ClaudeRunError,
    CliClaudeRunner,
    _StopHookListener,
    build_interactive_command,
    setting_sources,
)

SID = "0f8c2a4e-1111-4222-8333-944455556666"


def _stop(text: str, *, sid: str = SID) -> dict[str, Any]:
    return {"session_id": sid, "hook_event_name": "Stop", "permission_mode": "auto", "stop_hook_active": False,
            "last_assistant_message": text}


def _post(url: str, payload: dict[str, Any]) -> int:
    req = urllib.request.Request(url, data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                                 headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            return resp.status
    except urllib.error.HTTPError as exc:
        return exc.code


@pytest.fixture
def listener() -> Any:
    lst = _StopHookListener(SID, grace_s=0)
    yield lst
    lst.close()


def test_isaretle_biten_tur_pencereyi_kapatir(listener: _StopHookListener) -> None:
    assert listener.done() is False
    hook = json.loads(listener.settings_json())["hooks"]["Stop"][0]["hooks"][0]
    assert hook["type"] == "http" and hook["url"] == listener.url and listener.url.startswith("http://127.0.0.1:")
    # Claude bir şey sorup turu işaretsiz bitirirse pencere açık kalır.
    assert _post(listener.url, _stop("Hangi dosyayı düzenleyeyim?")) == 200
    assert listener.done() is False and listener.final_text is None
    assert _post(listener.url, _stop(f"[SONUÇ] kod-isi: yapıldı — yenileme bilgisi eklendi.\n\n{DONE_MARKER}")) == 200
    assert listener.done() is True
    assert listener.final_text == "[SONUÇ] kod-isi: yapıldı — yenileme bilgisi eklendi."


def test_baska_oturum_ve_yanlis_yol_reddedilir(listener: _StopHookListener) -> None:
    assert _post(listener.url, _stop(DONE_MARKER, sid=str(uuid.uuid4()))) == 404
    base = listener.url.rsplit("/", 1)[0]
    assert _post(f"{base}/tahmin", _stop(DONE_MARKER)) == 404
    assert listener.done() is False


def test_bekleme_suresinde_yeni_tur_isareti_iptal_eder() -> None:
    lst = _StopHookListener(SID, grace_s=60)
    try:
        lst.feed(_stop(f"Bitti.\n{DONE_MARKER}"))
        assert lst.done() is False and lst.marker_at is not None  # bekleme süresi dolmadı
        lst.feed(_stop("Bir şey daha soracağım: başlık da değişsin mi?"))
        assert lst.marker_at is None
    finally:
        lst.close()


class _HangingPopen:
    """Kendiliğinden kapanmayan konsol penceresi: yalnız `_kill_tree` ile biter. İkinci beklemede Claude'un işi
    bitirdiğini, CLI'nin yaptığı gibi `--settings` içindeki hook adresine POST ederek taklit eder."""

    def __init__(self, cmd: list[str], **kwargs: Any) -> None:
        self.cmd = cmd
        self.pid = 4242
        self.returncode: int | None = None
        self.waits = 0

    def wait(self, timeout: float | None = None) -> int:
        if self.returncode is not None:
            return self.returncode
        self.waits += 1
        if self.waits == 2:
            settings = json.loads(self.cmd[self.cmd.index("--settings") + 1])
            url = settings["hooks"]["Stop"][0]["hooks"][0]["url"]
            sid = self.cmd[self.cmd.index("--session-id") + 1]
            assert _post(url, _stop(f"[SONUÇ] canli: sorun yok.\n{DONE_MARKER}", sid=sid)) == 200
        raise subprocess.TimeoutExpired(self.cmd, timeout or 0)


def test_run_interactive_auto_isaret_gelince_pencereyi_kapatir(monkeypatch: pytest.MonkeyPatch,
                                                               tmp_path: Path) -> None:
    procs: list[_HangingPopen] = []
    killed: list[int] = []

    def popen(cmd: list[str], **kwargs: Any) -> _HangingPopen:
        procs.append(_HangingPopen(cmd, **kwargs))
        return procs[-1]

    def kill(proc: _HangingPopen) -> None:
        killed.append(proc.pid)
        proc.returncode = 1  # taskkill /F ile kapanan süreç sıfırdan farklı kodla çıkar; hata sayılmamalı

    monkeypatch.setattr(runner_mod.shutil, "which", lambda _n: "claude")
    monkeypatch.setattr(runner_mod.subprocess, "Popen", popen)
    monkeypatch.setattr(runner_mod, "_kill_tree", kill)
    monkeypatch.setattr(runner_mod, "DONE_GRACE_S", 0)
    monkeypatch.setattr(runner_mod.uuid, "uuid4", lambda: uuid.UUID(SID))
    out = CliClaudeRunner().run_interactive(tmp_path, "istem", timeout_s=60, profile="check", auto=True)
    assert killed == [4242]
    assert out["result_tr"] == "[SONUÇ] canli: sorun yok." and out["session_id"] == SID
    cmd = procs[0].cmd
    assert cmd[1] == "istem" and cmd[cmd.index("--permission-mode") + 1] == "auto"
    assert "--dangerously-skip-permissions" not in cmd


def test_bozuk_yerel_ayar_dosyasi_atlanir(tmp_path: Path) -> None:
    """Bozuk settings.local.json'da CLI açılışta soru sorup oturumu bekletiyordu (2026-12-22)."""
    folder = tmp_path / ".claude"
    assert setting_sources(tmp_path) is None
    folder.mkdir()
    local = folder / "settings.local.json"
    for text in ("", '\ufeff{"permissions": {}}'):
        local.write_text(text, encoding="utf-8")
        assert setting_sources(tmp_path) is None
    local.write_text('{"permissions": {}\n {"permissions": {}}\n}', encoding="utf-8")
    sources = setting_sources(tmp_path)
    assert sources == "user,project"
    cmd = build_interactive_command("claude", "istem", "check", session_id=SID, sources=sources)
    assert cmd[1] == "istem" and cmd[cmd.index("--setting-sources") + 1] == "user,project"
    assert "--setting-sources" not in build_interactive_command("claude", "istem", "check", session_id=SID)


def test_bozuk_proje_ayar_dosyasi_hata_verir(tmp_path: Path) -> None:
    (tmp_path / ".claude").mkdir()
    (tmp_path / ".claude" / "settings.json").write_text("{", encoding="utf-8")
    with pytest.raises(ClaudeRunError, match="ayar dosyası bozuk"):
        setting_sources(tmp_path)


def test_run_interactive_auto_degilse_hook_ve_auto_kip_yok(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """GSC/deploy düzeltmesi eskisi gibi: varsayılan izin kipi, kullanıcı pencereyi kendisi kapatır."""
    seen: list[list[str]] = []

    class _Done:
        pid = 1
        returncode = 0

        def wait(self, timeout: float | None = None) -> int:
            return 0

    def popen(cmd: list[str], **kwargs: Any) -> _Done:
        seen.append(cmd)
        return _Done()

    monkeypatch.setattr(runner_mod.shutil, "which", lambda _n: "claude")
    monkeypatch.setattr(runner_mod.subprocess, "Popen", popen)
    out = CliClaudeRunner().run_interactive(tmp_path, "istem", timeout_s=60)
    assert out["result_tr"] is None and out["session_id"] is None
    assert not {"--settings", "--session-id", "--permission-mode"} & set(seen[0])
