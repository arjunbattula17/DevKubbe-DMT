# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Faz 36: "Sorunu çöz" ile başlatılan Claude düzeltmesi. Gerçek `claude` çalıştırılmaz — her testte
`FakeClaudeRunner` geçici bir git deposunda dosya değiştirir; `--dangerously-skip-permissions` hiç
kullanılmadığı ve izin listelerinin doğru olduğu `test_claude_runner_flags` ile ayrıca denetlenir."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

from pcc.claude.fix_service import ClaudeFixError
from pcc.claude.runner import (
    ALLOWED_TOOLS,
    DISALLOWED_TOOLS,
    ClaudeRunError,
    CliClaudeRunner,
    FakeClaudeRunner,
    build_command,
    build_interactive_command,
)
from pcc.services import Services
from pcc.timeutil import now_iso
from test_indexing import PROPERTY, make_project


@pytest.fixture(autouse=True)
def _claude_cli_present(monkeypatch: pytest.MonkeyPatch) -> None:
    """`start()` önce `claude`'un PATH'te olduğunu denetler; testler sahte çalıştırıcı kullandığı için Claude kurulu
    olmayan makinede (CI, Linux imajı) de sonraki denetimler sınanabilsin. Yalnız "claude" adı taklit edilir."""
    real_which = shutil.which
    monkeypatch.setattr("shutil.which", lambda n, *a, **k: "claude" if n == "claude" else real_which(n, *a, **k))


def _git(path: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(path), *args], check=True, stdin=subprocess.DEVNULL,
                   capture_output=True)


def make_repo(tmp_path: Path, *, branch: str = "main") -> Path:
    repo = tmp_path / "depo"
    repo.mkdir()
    _git(repo, "init", "-b", branch)
    _git(repo, "config", "user.email", "test@ornek.com")
    _git(repo, "config", "user.name", "Test")
    (repo / "dosya.txt").write_text("ilk\n", encoding="utf-8")
    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "ilk")
    return repo


def make_project_with_repo(svc: Services, repo: Path) -> int:
    pid = make_project(svc)
    svc.projects.update(pid, {"local_repo_path": str(repo)})
    return pid


def open_code_task(svc: Services, pid: int, *, key: str = "redirect_page", urls: int = 1) -> int:
    task = svc.tasks.create_direct(
        pid, cluster_key=f"gsc.reason:{pid}:{key}", title_tr="GSC: yönlendirmeli sayfa (3 sayfa)",
        description_tr="Örnek açıklama", category="indexing", risk="B", action_channel="code_change",
        actor="pcc")
    now = "2026-10-20T08:00:00.000Z"
    with svc.db.tx() as c:
        reason_id = c.execute(
            "INSERT INTO gsc_index_reasons(project_id, property, reason_key, reason_tr, page_count, in_report,"
            " pcc_state, task_id, created_at, updated_at) VALUES (?, 'sc-domain:ornek.com', ?, 'Neden', 3, 1,"
            " 'acik', ?, ?, ?)", (pid, key, task["id"], now, now)).lastrowid
        for i in range(urls):
            c.execute("INSERT INTO gsc_index_reason_urls(reason_id, url, first_seen, last_seen, present)"
                      " VALUES (?, ?, ?, ?, 1)", (reason_id, f"https://ornek.com/s{i}", now, now))
    return task["id"]


def make_failed_deploy_app(svc: Services, pid: int | None, *, status: str = "failed") -> int:
    """Faz 50: Coolify sunucu + uygulama + son deploy (sahte, API'ye çıkılmaz) — "Sorunu çöz" testleri için."""
    now = now_iso()
    with svc.db.tx() as c:
        server_id = c.execute(
            "INSERT INTO coolify_servers(name, base_url, credential_label, created_at, updated_at)"
            " VALUES ('test', 'https://coolify.ornek.com', 'coolify:test', ?, ?)", (now, now)).lastrowid
        app_id = c.execute(
            "INSERT INTO coolify_apps(server_id, uuid, name, project_id, first_seen_at, last_seen_at)"
            " VALUES (?, 'app-uuid', 'ornek-app', ?, ?, ?)", (server_id, pid, now, now)).lastrowid
        c.execute(
            "INSERT INTO coolify_deployments(app_id, deployment_uuid, status, commit_sha, commit_message,"
            " created_at, log_tail, first_seen_at, updated_at) VALUES (?, 'dep-uuid', ?, 'abc123',"
            " 'test commit', ?, 'npm run build\\nError: derleme başarısız', ?, ?)",
            (app_id, status, now, now, now))
    return int(app_id)


def test_claude_runner_flags_never_skip_permissions() -> None:
    cmd = build_command("claude", "deneme")
    assert "--dangerously-skip-permissions" not in cmd
    assert cmd[1] == "-p"
    assert cmd[2] == "deneme"  # prompt ilk pozisyonel argüman (bkz. runner.py docstring)
    assert "Bash(git commit:*)" in DISALLOWED_TOOLS
    assert "Bash(git push:*)" in DISALLOWED_TOOLS
    assert "Bash(rm:*)" in DISALLOWED_TOOLS
    assert "Bash(git status:*)" in ALLOWED_TOOLS


def test_claude_interactive_runner_flags_visible_and_no_auto_accept() -> None:
    cmd = build_interactive_command("claude", "deneme")
    assert "--dangerously-skip-permissions" not in cmd
    assert "-p" not in cmd
    assert "--output-format" not in cmd
    assert "--permission-mode" not in cmd
    assert "--permission-prompts" not in cmd
    assert cmd[1] == "deneme"  # prompt ilk pozisyonel argüman
    assert "Bash(git commit:*)" in DISALLOWED_TOOLS
    assert "Bash(git push:*)" in DISALLOWED_TOOLS


class _FakePopen:
    """`subprocess.Popen` sahtesi: gerçek konsol açmadan `run_interactive`'in çıkış kodu kontrolünü denetler."""

    def __init__(self, returncode: int) -> None:
        self.pid = 4242
        self.returncode = returncode

    def wait(self, timeout: float | None = None) -> int:
        return self.returncode


def test_run_interactive_raises_on_nonzero_exit(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Pencere hemen sıfırdan farklı bir çıkış koduyla kapanırsa artık sessizce "başarılı" sayılmıyor
    (2026-10-19'da canlı kullanımda görüldü: pencere ~5-10 sn içinde kapanıyor, görev yine de 'tamam'
    işaretleniyordu — kök neden incelenemiyordu çünkü çıkış kodu hiç okunmuyordu)."""
    monkeypatch.setattr("pcc.claude.runner.shutil.which", lambda _name: "claude.cmd")
    monkeypatch.setattr("pcc.claude.runner.subprocess.Popen", lambda *a, **k: _FakePopen(1))
    runner = CliClaudeRunner()
    with pytest.raises(ClaudeRunError, match="çıkış kodu 1"):
        runner.run_interactive(tmp_path, "deneme", timeout_s=30)


def test_run_interactive_returns_normally_on_zero_exit(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr("pcc.claude.runner.shutil.which", lambda _name: "claude.cmd")
    monkeypatch.setattr("pcc.claude.runner.subprocess.Popen", lambda *a, **k: _FakePopen(0))
    runner = CliClaudeRunner()
    result = runner.run_interactive(tmp_path, "deneme", timeout_s=30)
    assert result["is_error"] is False


def test_start_skips_when_no_open_tasks(svc: Services, tmp_path: Path) -> None:
    pid = make_project_with_repo(svc, make_repo(tmp_path))
    result = svc.claude_fix.start(pid)
    assert result["run_id"] is None
    assert "görev" in result["skipped_tr"].lower()


def test_start_skips_when_kill_switch_on(svc: Services, tmp_path: Path) -> None:
    pid = make_project_with_repo(svc, make_repo(tmp_path))
    open_code_task(svc, pid)
    svc.claude.set_kill_switch(True)
    result = svc.claude_fix.start(pid)
    assert result["run_id"] is None
    assert "kill switch" in result["skipped_tr"].lower() or "durduruldu" in result["skipped_tr"].lower()


def test_start_skips_when_repo_path_missing(svc: Services) -> None:
    pid = make_project(svc)
    open_code_task(svc, pid)
    result = svc.claude_fix.start(pid)
    assert result["run_id"] is None
    assert "klasör" in result["skipped_tr"].lower()


def test_start_skips_when_branch_not_main(svc: Services, tmp_path: Path) -> None:
    repo = make_repo(tmp_path, branch="gelistirme")
    pid = make_project_with_repo(svc, repo)
    open_code_task(svc, pid)
    result = svc.claude_fix.start(pid)
    assert result["run_id"] is None
    assert "ana dalda değil" in result["skipped_tr"].lower()


def test_start_enqueues_job_with_prompt(svc: Services, tmp_path: Path) -> None:
    pid = make_project_with_repo(svc, make_repo(tmp_path))
    open_code_task(svc, pid)
    result = svc.claude_fix.start(pid)
    assert result["run_id"] is not None
    run = svc.claude_fix.get_run(result["run_id"])
    assert run["status"] == "kuyrukta"
    assert "yönlendirmeli sayfa" in run["prompt_tr"].lower()
    job = svc.db.one("SELECT * FROM jobs WHERE id=?", (run["job_id"],))
    assert job["kind"] == "claude.fix_run"


def test_start_twice_while_active_does_not_duplicate_job(svc: Services, tmp_path: Path) -> None:
    repo = make_repo(tmp_path)
    pid = make_project_with_repo(svc, repo)
    open_code_task(svc, pid)
    first = svc.claude_fix.start(pid)
    assert first["run_id"] is not None
    second = svc.claude_fix.start(pid)
    assert second["run_id"] == first["run_id"]
    assert second["skipped_tr"] is not None and "sürüyor" in second["skipped_tr"]
    jobs = svc.db.query("SELECT id FROM jobs WHERE kind='claude.fix_run' AND project_id=?", (pid,))
    assert len(jobs) == 1
    runs = svc.db.query("SELECT id FROM claude_fix_runs WHERE project_id=?", (pid,))
    assert len(runs) == 1


def test_start_heals_orphaned_queued_run_after_job_already_finished(svc: Services, tmp_path: Path) -> None:
    repo = make_repo(tmp_path)
    pid = make_project_with_repo(svc, repo)
    open_code_task(svc, pid)
    first = svc.claude_fix.start(pid)
    run_id = first["run_id"]
    svc.claude_fix.runner = FakeClaudeRunner(edits={"dosya.txt": "x\n"})
    svc.claude_fix.run_job(run_id)
    completed_job_id = svc.db.scalar("SELECT job_id FROM claude_fix_runs WHERE id=?", (run_id,))
    # `run_job` doğrudan çağrıldığında (test) gerçek iş kuyruğu işçisinin yaptığı 'jobs.status=completed'
    # güncellemesi olmaz; canlı ortamdaki durumu yansıtmak için elle tamamlanmış say.
    with svc.db.tx() as c:
        c.execute("UPDATE jobs SET status='completed' WHERE id=?", (completed_job_id,))
    # İş tamamlandı ama (gerçek olayda görüldüğü gibi) art arda tıklamada aynı kuyruk yuvasını paylaşan
    # ikinci bir çalışma hâlâ 'kuyrukta' kalmış olabilir — bunu simüle et.
    with svc.db.tx() as c:
        c.execute("INSERT INTO claude_fix_runs(project_id, status, task_ids_json, prompt_tr, repo_path, branch,"
                  " job_id, created_at) VALUES (?, 'kuyrukta', '[]', 'p', ?, 'main', ?, ?)",
                  (pid, str(repo), completed_job_id, now_iso()))
    open_code_task(svc, pid, key="baska_gorev")
    result = svc.claude_fix.start(pid)
    assert result["run_id"] is not None
    assert result["run_id"] != run_id
    assert result["skipped_tr"] is None
    orphan = svc.db.one("SELECT status, error_tr FROM claude_fix_runs WHERE project_id=? AND status != 'iptal'"
                        " AND id NOT IN (?, ?)", (pid, run_id, result["run_id"]))
    assert orphan is None  # yukarıdaki 'kuyrukta' kayıt iyileştirilip 'iptal' oldu


def test_run_job_success_marks_tasks_done_and_stores_diff(svc: Services, tmp_path: Path) -> None:
    repo = make_repo(tmp_path)
    pid = make_project_with_repo(svc, repo)
    tid = open_code_task(svc, pid)
    result = svc.claude_fix.start(pid)
    run_id = result["run_id"]
    svc.claude_fix.runner = FakeClaudeRunner(edits={"dosya.txt": "degisti\n"}, result_tr="Düzeltildi.")
    out = svc.claude_fix.run_job(run_id)
    assert out["status"] == "tamam"
    assert svc.claude_fix.runner.calls[0]["auto"] is False  # GSC düzeltmesi: kullanıcı onaylar, pencere açık kalır
    run = svc.claude_fix.get_run(run_id)
    assert run["review_state"] == "bekliyor"
    assert any(f["path"] == "dosya.txt" for f in run["changed_files"])
    assert "dosya.txt" in run["diff_text"]
    task = svc.db.one("SELECT status FROM tasks WHERE id=?", (tid,))
    assert task["status"] == "done"


def test_run_job_no_changes_does_not_mark_task_done(svc: Services, tmp_path: Path) -> None:
    """Gerçek olayda görüldü (2026-10-19, Örnek Umre #9): Claude hiçbir dosya değiştirmeden bitince
    is_error hâlâ False dönüyor; bunu 'done' saymak kural 6'yı ihlal eder (kanıtsız 'tamamlandı')."""
    repo = make_repo(tmp_path)
    pid = make_project_with_repo(svc, repo)
    tid = open_code_task(svc, pid)
    run_id = svc.claude_fix.start(pid)["run_id"]
    svc.claude_fix.runner = FakeClaudeRunner(result_tr="İnceledim ama bu görevi çözemedim.")
    out = svc.claude_fix.run_job(run_id)
    assert out["status"] == "tamam"
    run = svc.claude_fix.get_run(run_id)
    assert run["changed_files"] == []
    task = svc.db.one("SELECT status, note_tr FROM tasks WHERE id=?", (tid,))
    assert task["status"] == "failed"
    assert "değiştirmeden" in (task["note_tr"] or "")


def test_run_job_distinguishes_pre_dirty_files(svc: Services, tmp_path: Path) -> None:
    repo = make_repo(tmp_path)
    (repo / "zaten-kirli.txt").write_text("kullanıcının elle değiştirdiği\n", encoding="utf-8")
    pid = make_project_with_repo(svc, repo)
    open_code_task(svc, pid)
    run_id = svc.claude_fix.start(pid)["run_id"]
    svc.claude_fix.runner = FakeClaudeRunner(edits={"dosya.txt": "claude degisti\n"})
    svc.claude_fix.run_job(run_id)
    run = svc.claude_fix.get_run(run_id)
    by_path = {f["path"]: f for f in run["changed_files"]}
    assert by_path["dosya.txt"]["was_dirty_before"] is False
    assert any("zaten-kirli" in w for w in run["warnings"]) or "zaten-kirli.txt" not in by_path


def test_run_job_sensitive_file_warns(svc: Services, tmp_path: Path) -> None:
    repo = make_repo(tmp_path)
    pid = make_project_with_repo(svc, repo)
    open_code_task(svc, pid)
    run_id = svc.claude_fix.start(pid)["run_id"]
    svc.claude_fix.runner = FakeClaudeRunner(edits={"robots.txt": "User-agent: *\n"})
    svc.claude_fix.run_job(run_id)
    run = svc.claude_fix.get_run(run_id)
    assert any("hassas" in w.lower() for w in run["warnings"])


def test_run_job_claude_error_marks_tasks_failed(svc: Services, tmp_path: Path) -> None:
    repo = make_repo(tmp_path)
    pid = make_project_with_repo(svc, repo)
    tid = open_code_task(svc, pid)
    run_id = svc.claude_fix.start(pid)["run_id"]
    svc.claude_fix.runner = FakeClaudeRunner(raise_error=ClaudeRunError("Claude CLI çıkış kodu 1"))
    out = svc.claude_fix.run_job(run_id)
    assert out["status"] == "hata"
    run = svc.claude_fix.get_run(run_id)
    assert run["status"] == "hata"
    task = svc.db.one("SELECT status FROM tasks WHERE id=?", (tid,))
    assert task["status"] == "failed"


def test_run_job_cancel_stops_cleanly(svc: Services, tmp_path: Path) -> None:
    repo = make_repo(tmp_path)
    pid = make_project_with_repo(svc, repo)
    open_code_task(svc, pid)
    run_id = svc.claude_fix.start(pid)["run_id"]
    svc.claude_fix.runner = FakeClaudeRunner(sleep_s=0.2)

    class Ctx:
        def cancelled(self) -> bool:
            return True

    out = svc.claude_fix.run_job(run_id, Ctx())
    assert out["status"] == "iptal"
    run = svc.claude_fix.get_run(run_id)
    assert run["status"] == "iptal"


def test_run_job_detects_unexpected_commit_as_error(svc: Services, tmp_path: Path) -> None:
    repo = make_repo(tmp_path)
    pid = make_project_with_repo(svc, repo)
    open_code_task(svc, pid)
    run_id = svc.claude_fix.start(pid)["run_id"]

    class CommittingRunner(FakeClaudeRunner):
        def run(self, repo_path: Path, prompt: str, *, timeout_s: int, check_cancel=None) -> dict:
            out = super().run(repo_path, prompt, timeout_s=timeout_s, check_cancel=check_cancel)
            _git(repo_path, "add", ".")
            _git(repo_path, "commit", "-m", "beklenmeyen")
            return out

    svc.claude_fix.runner = CommittingRunner(edits={"dosya.txt": "degisti\n"})
    out = svc.claude_fix.run_job(run_id)
    assert out["status"] == "hata"
    run = svc.claude_fix.get_run(run_id)
    assert "commit" in run["error_tr"].lower()


def test_review_approve_keeps_tasks_done(svc: Services, tmp_path: Path) -> None:
    repo = make_repo(tmp_path)
    pid = make_project_with_repo(svc, repo)
    tid = open_code_task(svc, pid)
    run_id = svc.claude_fix.start(pid)["run_id"]
    svc.claude_fix.runner = FakeClaudeRunner(edits={"dosya.txt": "x\n"})
    svc.claude_fix.run_job(run_id)
    out = svc.claude_fix.review(run_id, True)
    assert out["review_state"] == "onaylandi"
    assert svc.db.one("SELECT status FROM tasks WHERE id=?", (tid,))["status"] == "done"


def test_review_reject_marks_tasks_failed(svc: Services, tmp_path: Path) -> None:
    repo = make_repo(tmp_path)
    pid = make_project_with_repo(svc, repo)
    tid = open_code_task(svc, pid)
    run_id = svc.claude_fix.start(pid)["run_id"]
    svc.claude_fix.runner = FakeClaudeRunner(edits={"dosya.txt": "x\n"})
    svc.claude_fix.run_job(run_id)
    out = svc.claude_fix.review(run_id, False, note_tr="Yanlış yaklaşım")
    assert out["review_state"] == "reddedildi"
    assert svc.db.one("SELECT status FROM tasks WHERE id=?", (tid,))["status"] == "failed"


def test_review_twice_raises(svc: Services, tmp_path: Path) -> None:
    repo = make_repo(tmp_path)
    pid = make_project_with_repo(svc, repo)
    open_code_task(svc, pid)
    run_id = svc.claude_fix.start(pid)["run_id"]
    svc.claude_fix.runner = FakeClaudeRunner(edits={"dosya.txt": "x\n"})
    svc.claude_fix.run_job(run_id)
    svc.claude_fix.review(run_id, True)
    with pytest.raises(ClaudeFixError):
        svc.claude_fix.review(run_id, True)


def test_revert_restores_tracked_file_and_skips_pre_dirty(svc: Services, tmp_path: Path) -> None:
    repo = make_repo(tmp_path)
    (repo / "zaten-kirli.txt").write_text("kullanıcının\n", encoding="utf-8")
    pid = make_project_with_repo(svc, repo)
    open_code_task(svc, pid)
    run_id = svc.claude_fix.start(pid)["run_id"]
    svc.claude_fix.runner = FakeClaudeRunner(edits={"dosya.txt": "claude degisti\n", "yeni.txt": "yeni dosya\n"})
    svc.claude_fix.run_job(run_id)
    assert (repo / "dosya.txt").read_text(encoding="utf-8") == "claude degisti\n"
    out = svc.claude_fix.revert(run_id, confirm=True)
    assert "dosya.txt" in out["reverted"]
    assert (repo / "dosya.txt").read_text(encoding="utf-8") == "ilk\n"
    assert not (repo / "yeni.txt").exists()
    assert any("zaten-kirli" in s for s in out["skipped"])
    assert (repo / "zaten-kirli.txt").read_text(encoding="utf-8") == "kullanıcının\n"
    patch_path = svc.paths.data / "claude-runs" / f"{run_id}.patch"
    assert patch_path.is_file()
    run = svc.claude_fix.get_run(run_id)
    assert run["review_state"] == "geri_alindi"


def test_revert_requires_confirm(svc: Services, tmp_path: Path) -> None:
    repo = make_repo(tmp_path)
    pid = make_project_with_repo(svc, repo)
    open_code_task(svc, pid)
    run_id = svc.claude_fix.start(pid)["run_id"]
    svc.claude_fix.runner = FakeClaudeRunner(edits={"dosya.txt": "x\n"})
    svc.claude_fix.run_job(run_id)
    with pytest.raises(ClaudeFixError):
        svc.claude_fix.revert(run_id, confirm=False)


def test_gsc_reasons_solve_triggers_claude_fix(svc: Services, tmp_path: Path) -> None:
    from pcc.indexing.chrome import FakeRequester

    repo = make_repo(tmp_path)
    pid = make_project_with_repo(svc, repo)
    svc.indexing.requester = FakeRequester(reports={PROPERTY: {
        "indekste": 10, "disinda": 20, "guncelleme": "01.10.2026", "gecmis": [],
        "nedenler": [{"neden": "Kopya - standart sayfa seçilmedi", "kaynak": "Web sitesi", "adet": 5}]}},
        reasons={"Kopya - standart sayfa seçilmedi": {
            "item_key": "CAMYDCAC", "etkilenen": 5, "ornekler": [{"url": "https://ornek.com/a"}]}})
    svc.indexing.read_google_reports([pid])
    reason_id = svc.db.scalar("SELECT id FROM gsc_index_reasons WHERE project_id=?", (pid,))
    result = svc.gsc_reasons.solve(pid, [reason_id])
    assert result["tasks_opened"] >= 1
    assert result["claude"]["run_id"] is not None


def test_gsc_reasons_solve_without_urls_does_not_send_to_claude(svc: Services, tmp_path: Path) -> None:
    """Örnek adresi okunamamış neden için görev açılmaz, Claude'a gönderilmez; kullanıcıya nedeni söylenir
    (2026-10-20, Örnek Tur: "Adresler (0 adet)" ile Claude'a görev gitti)."""
    from pcc.indexing.chrome import FakeRequester

    pid = make_project_with_repo(svc, make_repo(tmp_path))
    svc.indexing.requester = FakeRequester(reports={PROPERTY: {
        "indekste": 10, "disinda": 20, "guncelleme": "01.10.2026", "gecmis": [],
        "nedenler": [{"neden": "Kullanıcı tarafından seçilen standart sayfa olmadan kopya", "kaynak": "Web sitesi",
                      "adet": 5},
                     {"neden": "Kopya, Google kullanıcıdan farklı bir standart sayfa seçti",
                      "kaynak": "Google sistemleri", "adet": 0}]}})
    svc.indexing.read_google_reports([pid])  # ayrıntı okunamıyor (satir_bulunamadi) → örnek adres yok
    result = svc.gsc_reasons.solve(pid)
    assert result["tasks_opened"] == 0
    assert result["no_urls"] == 2
    assert result["claude"]["run_id"] is None
    assert "gönderilecek adres yok" in result["claude"]["skipped_tr"]
    assert svc.db.scalar("SELECT count(*) FROM claude_fix_runs WHERE project_id=?", (pid,)) == 0
    keys = {r["reason_key"] for r in svc.db.query("SELECT reason_key FROM gsc_index_reasons WHERE project_id=?",
                                                  (pid,))}
    assert "duplicate_no_canonical" in keys  # Google'ın gerçek Türkçe metni katalogda


def test_claude_fix_start_skips_open_tasks_without_urls(svc: Services, tmp_path: Path) -> None:
    pid = make_project_with_repo(svc, make_repo(tmp_path))
    open_code_task(svc, pid, urls=0)
    result = svc.claude_fix.start(pid)
    assert result["run_id"] is None
    assert "gönderilecek adres yok" in result["skipped_tr"]


# ==== Faz 50: Yayın Merkezi'nde başarısız deploy için "Sorunu çöz" =============================================

def test_deploy_fix_skips_when_app_not_linked_to_project(svc: Services) -> None:
    app_id = make_failed_deploy_app(svc, None)
    result = svc.claude_fix.start_deploy_fix(app_id)
    assert result["run_id"] is None
    assert "bağlı değil" in result["skipped_tr"]


def test_deploy_fix_skips_when_latest_deploy_not_failed(svc: Services, tmp_path: Path) -> None:
    pid = make_project_with_repo(svc, make_repo(tmp_path))
    app_id = make_failed_deploy_app(svc, pid, status="finished")
    result = svc.claude_fix.start_deploy_fix(app_id)
    assert result["run_id"] is None
    assert "başarısız değil" in result["skipped_tr"]


def test_deploy_fix_skips_when_repo_path_missing(svc: Services) -> None:
    pid = make_project(svc)
    app_id = make_failed_deploy_app(svc, pid)
    result = svc.claude_fix.start_deploy_fix(app_id)
    assert result["run_id"] is None
    assert "klasör" in result["skipped_tr"].lower()


def test_deploy_fix_enqueues_job_with_deploy_prompt(svc: Services, tmp_path: Path) -> None:
    pid = make_project_with_repo(svc, make_repo(tmp_path))
    app_id = make_failed_deploy_app(svc, pid)
    result = svc.claude_fix.start_deploy_fix(app_id)
    assert result["run_id"] is not None
    run = svc.claude_fix.get_run(result["run_id"])
    assert run["status"] == "kuyrukta"
    assert run["kind"] == "deploy"
    assert run["app_id"] == app_id
    assert run["deployment_uuid"] == "dep-uuid"
    assert run["task_ids"] == []
    assert "derleme başarısız" in run["prompt_tr"].lower()
    job = svc.db.one("SELECT * FROM jobs WHERE id=?", (run["job_id"],))
    assert job["kind"] == "claude.fix_run"


def test_deploy_fix_prompt_uses_live_log_when_available(svc: Services, tmp_path: Path) -> None:
    """Faz 50c: saklanan kısa özet yerine Coolify'dan canlı çekilen, katlanmış adımlar dahil daha ayrıntılı
    günlük prompt'a girer — ornekbagis'teki ilk canlı denemede Claude'un asıl hatayı (katlanmış bir adımın
    içindeydi) kendi başına bulmaya çalışırken bağlamı doldurup sıkışmasına yol açan eksikliğin düzeltmesi."""
    import json

    import httpx2

    pid = make_project_with_repo(svc, make_repo(tmp_path))
    app_id = make_failed_deploy_app(svc, pid)
    svc.credentials.put("coolify:test", "coolify_token", "gizli-token", {"base_url": "https://coolify.ornek.com"})
    logs = json.dumps([
        {"output": "Step 5/9 RUN npm run build", "hidden": True},
        {"output": "Error: gerçek derleme hatası burada", "hidden": True},
        {"output": "ERROR: failed to build: failed to solve", "hidden": False},
    ])

    def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(200, json={"deployments": [
            {"deployment_uuid": "dep-uuid", "logs": logs}]})

    svc.coolify.transport = httpx2.MockTransport(handler)
    result = svc.claude_fix.start_deploy_fix(app_id)
    run = svc.claude_fix.get_run(result["run_id"])
    assert "gerçek derleme hatası burada" in run["prompt_tr"]


def test_deploy_fix_and_task_fix_share_dedupe_slot(svc: Services, tmp_path: Path) -> None:
    """Aynı klasörde ikisi birden çalışmasın: GSC görevi için bir çalışma sürerken deploy için tetiklenen
    de aynı 'zaten sürüyor' uyarısını almalı (ve tersi)."""
    repo = make_repo(tmp_path)
    pid = make_project_with_repo(svc, repo)
    open_code_task(svc, pid)
    app_id = make_failed_deploy_app(svc, pid)
    first = svc.claude_fix.start(pid)
    assert first["run_id"] is not None
    second = svc.claude_fix.start_deploy_fix(app_id)
    assert second["run_id"] == first["run_id"]
    assert "zaten" in second["skipped_tr"]
