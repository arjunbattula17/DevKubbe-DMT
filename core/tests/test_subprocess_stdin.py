# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Alt süreçler çekirdeğin stdin'ini miras almamalı.

Masaüstünde çekirdeğin stdin'i kabuğun kontrol kanalıdır ve bir iş parçacığı onu sürekli okur
(`watchdog.start_stdin_control`). Git for Windows açılışta miras aldığı bu boruyu sorgularken kilitlenir: kurulu
uygulamada her git çağrısı zaman aşımına düşüyordu (git izleme 7 depo × 180 sn).

Tek istisna: `creationflags=CREATE_NEW_CONSOLE` ile açılan çağrılar (Faz 39, `claude/runner.py:
run_interactive`). Yeni konsol Windows'ta kendi tazesi stdin'i alır, çekirdeğin boru hâlindeki kontrol
kanalını hiç miras almaz — bu testin koruduğu kilitlenme senaryosu oluşmaz; aksine `stdin=DEVNULL` verilirse
kullanıcı o pencerede hiç yazamaz (etkileşimli oturumun amacı bozulur).
"""

from __future__ import annotations

import ast
import shutil
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parents[1] / "src" / "pcc"
CALLS = {"run", "Popen", "check_output", "check_call", "call"}


def _requests_new_console(node: ast.Call) -> bool:
    """`creationflags=...CREATE_NEW_CONSOLE...` geçen çağrılar istisnadır (bkz. modül docstring'i)."""
    return any(kw.arg == "creationflags" and "CREATE_NEW_CONSOLE" in ast.dump(kw.value) for kw in node.keywords)


def test_every_subprocess_call_sets_stdin() -> None:
    missing = []
    for path in SRC.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in CALLS
                    and isinstance(node.func.value, ast.Name) and node.func.value.id == "subprocess"
                    and not any(k.arg == "stdin" for k in node.keywords)
                    and not _requests_new_console(node)):
                missing.append(f"{path.relative_to(SRC)}:{node.lineno}")
    assert missing == [], f"stdin=subprocess.DEVNULL verilmeyen alt süreç çağrıları: {missing}"


@pytest.mark.skipif(shutil.which("git") is None, reason="git kurulu değil")
def test_git_does_not_hang_while_core_reads_stdin() -> None:
    """Kabuğu taklit et: çekirdek (alt süreç) stdin borusunu bir iş parçacığında okurken git çağrısı takılmamalı."""
    child = textwrap.dedent("""
        import sys, threading, time
        threading.Thread(target=lambda: [None for _ in sys.stdin], daemon=True).start()
        time.sleep(0.3)
        from pcc.crawl.gitwatch import git
        t0 = time.monotonic()
        code, out, _err = git(["--version"], timeout=8)
        print(code, round(time.monotonic() - t0, 1), out[:20], flush=True)
    """)
    p = subprocess.Popen([sys.executable, "-c", child], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                         stderr=subprocess.PIPE)
    try:
        line = p.stdout.readline().decode("utf-8", errors="replace").split()   # kabuk boruya hiç yazmaz
    finally:
        p.stdin.close()
        p.wait(timeout=20)
    code, elapsed = int(line[0]), float(line[1])
    assert code == 0 and elapsed < 5, line
