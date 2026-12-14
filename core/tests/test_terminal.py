# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Terminal: ConPTY oturumları, araç kataloğu, çıktı akışı ve sunucu kipi sınırı (gerçek cmd.exe ile)."""

from __future__ import annotations

import base64
import json
import sys
import time
from collections.abc import Callable
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from pcc.paths import AppPaths
from pcc.services import RuntimeConfig, Services
from pcc.terminal import catalog
from pcc.terminal.service import BUFFER_BYTES, Session, TerminalError

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="ConPTY yalnız Windows'ta")


def wait_for(cond: Callable[[], bool], timeout: float = 15.0) -> bool:
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.05)
    return False


def text_of(svc: Services, sid: str) -> str:
    data, _, _ = svc.terminal.session(sid).read_from(0, BUFFER_BYTES)
    return data.decode("utf-8", "replace")


def open_cmd(svc: Services, **kw) -> str:
    s = svc.terminal.open("cmd", **kw)
    assert wait_for(lambda: ">" in text_of(svc, s["id"]))
    return s["id"]


def test_tools_lists_shells_and_marks_missing_ai_unavailable(svc: Services) -> None:
    out = svc.terminal.tools()
    by_id = {t["id"]: t for t in out["tools"]}
    assert by_id["cmd"]["available"] is True and by_id["cmd"]["kind"] == "shell"
    assert out["default_shell"] in {"pwsh", "powershell", "cmd"}
    # Kurulu olmayan araç "kullanılabilir" gösterilmez, kurulum önerisi taşır (kural 6).
    assert by_id["aider"]["kind"] == "ai"
    if not by_id["aider"]["available"]:
        assert by_id["aider"]["path"] is None and "pip" in by_id["aider"]["hint"]


def test_open_write_read_and_exit(svc: Services) -> None:
    sid = open_cmd(svc)
    svc.terminal.send(sid, "echo merhaba-devkubbe\r")
    assert wait_for(lambda: "merhaba-devkubbe" in text_of(svc, sid))
    svc.terminal.send(sid, "exit 3\r")
    assert wait_for(lambda: svc.terminal.get(sid)["state"] == "exited")
    snap = svc.terminal.get(sid)
    assert snap["exit_code"] == 3 and snap["exited_at"]
    with pytest.raises(TerminalError, match="bitmiş"):
        svc.terminal.send(sid, "x")
    actions = [r["action"] for r in svc.db.query("SELECT action FROM audit_logs ORDER BY id")]
    assert "terminal.open" in actions and "terminal.exit" in actions


def test_typed_input_is_never_audited(svc: Services) -> None:
    sid = open_cmd(svc)
    svc.terminal.send(sid, "echo GIZLI-PAROLA-123\r")
    assert wait_for(lambda: "GIZLI-PAROLA-123" in text_of(svc, sid))
    svc.terminal.close(sid)
    assert wait_for(lambda: svc.terminal.get(sid)["state"] == "exited")
    rows = svc.db.query("SELECT summary_tr, details_json FROM audit_logs")
    assert not any("GIZLI-PAROLA" in (r["summary_tr"] + r["details_json"]) for r in rows)


def test_core_secrets_are_not_passed_to_child(svc: Services, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PCC_SECRET_KEY", "cok-gizli-anahtar")
    monkeypatch.setenv("PCC_TOKEN", "cekirdek-belirteci")
    sid = open_cmd(svc)
    svc.terminal.send(sid, "echo [%PCC_SECRET_KEY%][%PCC_TOKEN%][%TERM_PROGRAM%]\r")
    assert wait_for(lambda: "[DevKubbe]" in text_of(svc, sid))
    out = text_of(svc, sid)
    assert "cok-gizli-anahtar" not in out and "cekirdek-belirteci" not in out


def test_close_kills_running_then_removes_finished(svc: Services) -> None:
    sid = open_cmd(svc)
    svc.terminal.send(sid, "ping -n 120 127.0.0.1 > nul\r")
    time.sleep(0.8)
    svc.terminal.close(sid)  # çalışan: süreç ağacı sonlanır, kayıt kalır
    assert wait_for(lambda: svc.terminal.get(sid)["state"] == "exited", 10)
    svc.terminal.close(sid)  # bitmiş: listeden kalkar
    with pytest.raises(TerminalError, match="bulunamadı"):
        svc.terminal.get(sid)


def test_restart_reuses_tool_title_and_folder(svc: Services, tmp_path: Path) -> None:
    sid = open_cmd(svc, cwd=str(tmp_path), title="Derleme")
    with pytest.raises(TerminalError, match="çalışıyor"):
        svc.terminal.restart(sid)
    svc.terminal.send(sid, "exit\r")
    assert wait_for(lambda: svc.terminal.get(sid)["state"] == "exited")
    new = svc.terminal.restart(sid)
    assert new["id"] != sid and new["title"] == "Derleme" and new["cwd"] == str(tmp_path)
    assert [s["id"] for s in svc.terminal.list()] == [new["id"]]


def test_open_validates_folder_project_and_tool(svc: Services, tmp_path: Path) -> None:
    with pytest.raises(TerminalError, match="Klasör bulunamadı"):
        svc.terminal.open("cmd", cwd=str(tmp_path / "yok"))
    with pytest.raises(TerminalError, match="Proje bulunamadı"):
        svc.terminal.open("cmd", project_id=9999)
    with pytest.raises(TerminalError, match="Bilinmeyen"):
        svc.terminal.open("yok-boyle-arac")


def test_project_without_local_folder_is_rejected(svc: Services) -> None:
    pid = svc.projects.create({"name": "Klasörsüz", "primary_domain": "klasorsuz-ornek.com"})["id"]
    with pytest.raises(TerminalError, match="klasörü yok"):
        svc.terminal.open("cmd", project_id=pid)


def test_session_is_bound_to_project_folder(svc: Services, tmp_path: Path) -> None:
    pid = svc.projects.create({"name": "Bağlı", "primary_domain": "bagli-ornek.com"})["id"]
    folder = tmp_path / "repo"
    (folder / ".git").mkdir(parents=True)
    svc.projects.update(pid, {"local_repo_path": str(folder)})
    sid = open_cmd(svc, project_id=pid)
    snap = svc.terminal.get(sid)
    assert snap["project_id"] == pid and snap["project_name"] == "Bağlı"
    assert Path(snap["cwd"]) == folder


def test_custom_agent_lifecycle(svc: Services) -> None:
    with pytest.raises(TerminalError, match="bulunamadı"):
        svc.terminal.add_agent("Sahte", "bu-komut-yok-xyz --x")
    with pytest.raises(TerminalError, match="Ad"):
        svc.terminal.add_agent("a/b", "cmd")
    out = svc.terminal.add_agent("Benim Araç", 'cmd /k echo "ozel arac"')
    tool = next(t for t in out["tools"] if t["id"] == "ozel:Benim Araç")
    assert tool["kind"] == "custom" and tool["available"] and tool["removable"]
    sid = svc.terminal.open("ozel:Benim Araç")["id"]
    assert wait_for(lambda: "ozel arac" in text_of(svc, sid))
    svc.terminal.close(sid)
    out = svc.terminal.remove_agent("Benim Araç")
    assert all(t["id"] != "ozel:Benim Araç" for t in out["tools"])
    with pytest.raises(TerminalError, match="yok"):
        svc.terminal.remove_agent("Benim Araç")


def test_cmd_scripts_are_wrapped_for_cmd_exe() -> None:
    assert catalog.build_argv(r"C:\a b\gemini.cmd", ("--x",)) == ["cmd.exe", "/d", "/c", r"C:\a b\gemini.cmd", "--x"]
    assert catalog.build_argv(r"C:\x\claude.exe", ()) == [r"C:\x\claude.exe"]
    assert catalog.split_command_line('node "C:\\a b\\x.js" --k') == ["node", "C:\\a b\\x.js", "--k"]


def test_buffer_rolls_and_reader_is_clamped() -> None:
    s = Session(id="t", tool="cmd", kind="shell", label="x", title="x", cwd=".", command="x", project_id=None,
                project_name=None, created_at="", argv=[])
    s.append(b"A" * BUFFER_BYTES)
    s.append(b"B" * 1000)
    assert s.base == 1000 and s.total == BUFFER_BYTES + 1000
    data, start, nxt = s.read_from(0, 10)
    assert start == 1000 and nxt == 1010 and data == b"A" * 10      # eski konum tamponun başına alınır
    data, start, _ = s.read_from(s.total + 50)
    assert data == b"" and start == s.total                           # ileri konum sona sabitlenir


def test_server_mode_refuses_terminal(paths: AppPaths) -> None:
    cfg = RuntimeConfig(boot_id="srv000000001", token="t" * 20, mode="server", secret_key=bytes(range(32)))
    server = Services(paths, cfg)
    server.init_storage()
    try:
        for call in (server.terminal.tools, server.terminal.list, lambda: server.terminal.open("cmd")):
            with pytest.raises(TerminalError, match="yalnız masaüstü"):
                call()
    finally:
        server.db.close_all()


def test_api_open_stream_and_close(client: TestClient, svc: Services) -> None:
    r = client.post("/api/terminal/sessions", json={"tool": "cmd", "cols": 100, "rows": 30})
    assert r.status_code == 201, r.text
    sid = r.json()["id"]
    assert wait_for(lambda: ">" in text_of(svc, sid))
    r = client.post(f"/api/terminal/sessions/{sid}/input", json={"data": "echo akis-testi\rexit 4\r"})
    assert r.json() == {"ok": True}
    assert client.post(f"/api/terminal/sessions/{sid}/resize", json={"cols": 90, "rows": 20}).status_code == 200
    got, exit_seen = bytearray(), None
    with client.stream("GET", f"/api/terminal/sessions/{sid}/stream?offset=0") as resp:
        assert resp.status_code == 200
        event = ""
        for line in resp.iter_lines():
            if line.startswith("event: "):
                event = line[7:]
            elif line.startswith("data: "):
                payload = json.loads(line[6:])
                if event == "exit":
                    exit_seen = payload["exit_code"]
                    break
                got += base64.b64decode(payload["d"])
            elif not line:
                event = ""
    assert b"akis-testi" in bytes(got) and exit_seen == 4
    # Kaldığı konumdan devam: tüm çıktı okunmuşsa hemen `exit` gelir.
    total = svc.terminal.get(sid)["bytes"]
    with client.stream("GET", f"/api/terminal/sessions/{sid}/stream?offset={total}") as resp:
        assert "event: exit" in "".join(line + "\n" for line in resp.iter_lines())
    assert client.patch(f"/api/terminal/sessions/{sid}", json={"title": "Yeni ad"}).json()["title"] == "Yeni ad"
    assert client.delete(f"/api/terminal/sessions/{sid}").status_code == 200
    assert client.get(f"/api/terminal/sessions/{sid}").status_code == 400
    assert client.get("/api/terminal/sessions").json() == {"sessions": []}


def test_api_rejects_bad_input(client: TestClient) -> None:
    assert client.post("/api/terminal/sessions", json={"tool": "cmd", "cols": 1}).status_code == 422
    assert client.post("/api/terminal/sessions/yok/input", json={"data": "x"}).status_code == 400
    assert client.post("/api/terminal/agents", json={"label": "", "command": "x"}).status_code == 422


def test_shutdown_terminates_all_sessions(svc: Services) -> None:
    ids = [open_cmd(svc), open_cmd(svc)]
    assert svc.terminal.running_count() == 2
    svc.terminal.shutdown()
    assert all(svc.terminal.get(i)["state"] == "exited" for i in ids)
