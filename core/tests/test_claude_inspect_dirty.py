# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Ajan kipinde "Claude'a incelet" (profil inspect) commit edilmemiş dosyası olan kopyada da çalışır; dosya yazan
profiller (fix) temiz kopya şartını korur."""

import subprocess
from pathlib import Path
from typing import Any

from pcc.claude.fix_service import execute_local
from pcc.claude.runner import DONE_MARKER, FakeClaudeRunner
from pcc.services import Services
from test_claude_fix import _claude_cli_present, make_repo  # noqa: F401 — Claude CLI taklidi (autouse)
from test_review_queue import make_project


def _git(path: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(path), *args], check=True, capture_output=True, stdin=subprocess.DEVNULL)


class StubRunner:
    def __init__(self) -> None:
        self.calls: list[str] = []

    def run_interactive(self, path: Path, prompt: str, **kw: Any) -> dict[str, Any]:
        self.calls.append(kw.get("profile", ""))
        return {"result_tr": "tamam"}


def _repo(tmp_path: Path) -> Path:
    repo = tmp_path / "site"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "config", "user.email", "t@ornek.com")
    _git(repo, "config", "user.name", "t")
    (repo / "a.txt").write_text("a\n", encoding="utf-8")
    _git(repo, "add", "a.txt")
    _git(repo, "commit", "-q", "-m", "ilk")
    (repo / "baska-oturum.webp").write_bytes(b"RIFF")
    return repo


def test_inspect_runs_on_dirty_team_copy_without_pull(tmp_path: Path) -> None:
    repo, runner = _repo(tmp_path), StubRunner()
    out = execute_local(runner, repo, "incele", timeout_s=60, check_cancel=lambda: False, team=True,
                        profile="inspect")
    assert out["status"] == "tamam", out
    assert runner.calls == ["inspect"]
    assert out["dirty_before"] == ["baska-oturum.webp"] and out["changed_files"][0]["was_dirty_before"]


def test_inspect_does_not_blame_pre_dirty_files(svc: Services, tmp_path: Path) -> None:
    repo = make_repo(tmp_path)
    (repo / "baska-oturum.webp").write_bytes(b"RIFF")  # incelemeden önce başka oturumun işi
    pid = make_project(svc, repo=repo)
    item = svc.review.add(pid, url="/a")["item"]
    run_id = svc.review.inspect([item["id"]])["started"][0]["run_id"]
    result = f"[SONUÇ] #{item['id']} açık/mobil: tamam — düzgün\n{DONE_MARKER}"
    svc.claude_fix.runner = FakeClaudeRunner(result_tr=result)
    svc.claude_fix.run_job(run_id)
    run = svc.claude_fix.get_run(run_id)
    assert not any("İnceleme oturumu dosya değiştirdi" in w for w in run["warnings"])
    kinds = [r["kind"] for r in svc.db.query("SELECT kind FROM notifications WHERE kind LIKE 'claude.inspect%'")]
    assert kinds == ["claude.inspect_done"]


def test_fix_still_refuses_dirty_team_copy(tmp_path: Path) -> None:
    repo, runner = _repo(tmp_path), StubRunner()
    out = execute_local(runner, repo, "duzelt", timeout_s=60, check_cancel=lambda: False, team=True, profile="fix")
    assert out["status"] == "hata" and "commit edilmemiş" in out["error_tr"]
    assert runner.calls == []
