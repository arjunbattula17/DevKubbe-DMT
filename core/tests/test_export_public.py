# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Açık depoya aktarım: neyin gideceği, neyin taranacağı ve açık depodaki katkıların ezilmemesi."""

import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
if not (ROOT / "scripts" / "export_public.py").is_file():
    pytest.skip("depo kökündeki betikler bu imajda yok", allow_module_level=True)
sys.path.insert(0, str(ROOT / "scripts"))

import check_personal_traces as traces  # noqa: E402
import export_public as export  # noqa: E402

MIG = "core/src/pcc/db/migrations/"


def test_ic_belgeler_ve_eski_migrationlar_secilmez():
    files = ["README.md", "CLAUDE.md", ".claude/takvim.json", "docs/internal/x.txt", "docs/phases/faz-01.md",
             "scratch/a.py", MIG + "0046_a.sql", MIG + "0066_b.sql"]
    assert export.selected(files, 65) == ["README.md", MIG + "0066_b.sql"]


@pytest.mark.parametrize("name", ["core/pcc.db", "AuthKey_X.p8", ".env", "deploy/.env.prod", "a/b.key", "Kur.exe"])
def test_yasak_dosya_turu(name):
    assert export.FORBIDDEN.search(name)


@pytest.mark.parametrize("name", ["deploy/sunucu.env.ornek", "core/src/pcc/environment.py", "docs/keys.md"])
def test_yasak_olmayan_dosya(name):
    assert not export.FORBIDDEN.search(name)


def test_acik_depoya_giden_migration_taranir():
    assert traces.skipped(MIG + "0046_a.sql")
    assert not traces.skipped(MIG + "0066_b.sql")


def test_dosya_adi_ve_bozuk_kodlama_da_taranir(tmp_path):
    (tmp_path / "gizlimarka.txt").write_text("temiz", encoding="utf-8")
    (tmp_path / "b.txt").write_bytes(b"\xff gizlimarka")
    hits = traces.scan(tmp_path, [re.compile("gizlimarka")], [])
    assert {(r, n) for r, n, _ in hits} == {("gizlimarka.txt", 0), ("b.txt", 1)}


def test_iki_satira_bolunmus_ad_yakalanir(tmp_path):
    (tmp_path / "a.py").write_text("# ilk denemede (Gizli\n    # Marka) oldu\n", encoding="utf-8")
    assert [(r, n) for r, n, _ in traces.scan(tmp_path, [re.compile("Gizli ?Marka")], [])] == [("a.py", 0)]


def _git(cwd, *a):
    return subprocess.run(["git", "-C", str(cwd), "-c", "user.name=t", "-c", "user.email=t@example.com", *a],
                          capture_output=True, text=True, encoding="utf-8", check=True, stdin=subprocess.DEVNULL).stdout


def test_acik_depodaki_katki_ezilmez_once_alinir(tmp_path, monkeypatch, capsys):
    public, private = tmp_path / "acik", tmp_path / "ozel"
    for repo in (public, private):
        repo.mkdir()
        _git(repo, "init", "-q", "-b", "main")
        (repo / "a.txt").write_text("bir\n", encoding="utf-8", newline="\n")
        _git(repo, "add", "-A")
        _git(repo, "commit", "-q", "-m", "ilk")
    state = private / "docs" / "internal" / "acik-depo-son.txt"
    state.parent.mkdir(parents=True)
    state.write_text(_git(public, "rev-parse", "HEAD"), encoding="utf-8")
    _git(private, "add", "-A")
    _git(private, "commit", "-q", "-m", "son aktarım")
    monkeypatch.setattr(export, "ROOT", private)
    monkeypatch.setattr(export, "STATE", state)

    (public / "a.txt").write_text("bir\niki\n", encoding="utf-8", newline="\n")
    _git(public, "commit", "-q", "-am", "dışarıdan katkı")
    monkeypatch.setattr(sys, "argv", ["x", "--out", str(tmp_path / "cikti"), "--base-remote", str(public)])
    assert export.main() == 1
    assert "dışarıdan katkı" in capsys.readouterr().out
    assert not (tmp_path / "cikti").exists()

    monkeypatch.setattr(sys, "argv", ["x", "--import", "--base-remote", str(public)])
    assert export.main() == 0
    assert (private / "a.txt").read_text(encoding="utf-8") == "bir\niki\n"
    assert export.last_exported() == export.public_head(str(public))
