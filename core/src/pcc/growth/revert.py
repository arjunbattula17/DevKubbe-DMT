# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Faz 80: deneyin değişikliğini geri alma — Claude oturumunun kaydedilmiş diff'i tek dosyada TERS uygulanır.

`git apply -R` Windows'ta satır sonu dönüşümü (CRLF çalışma kopyası, LF diff) yüzünden güvenilir değil; bu yüzden
küçük, saf bir ters uygulayıcı kullanılır: her parçanın "sonra" satırları dosyada (satır sonu farkı yok sayılarak)
aranır ve "önce" satırlarıyla değiştirilir. Bir parça bile bulunamazsa (dosya deneyden sonra başka biçimde
değişmiş) hiçbir şey yazılmaz — tahminle geri alma yapılmaz; kullanıcıya "elle/Claude ile geri al" önerilir.
BOM ve satır sonu biçimi korunur; yazım atomiktir.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path

_HUNK = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")
SEARCH_RADIUS = 400  # dosya deneyden sonra başka yerinden değiştiyse parça bu kadar satır kaymış olabilir


class RevertConflict(ValueError):
    """Ters uygulanamadı; ileti Türkçe."""


@dataclass
class Hunk:
    new_start: int
    old_lines: list[str]
    new_lines: list[str]


def file_hunks(diff: str, path: str) -> list[Hunk]:
    """`diff` içinden yalnız `path` dosyasının parçaları."""
    want = path.replace("\\", "/").lstrip("./")
    hunks: list[Hunk] = []
    current: Hunk | None = None
    in_file = False
    for line in diff.splitlines():
        if line.startswith("diff --git "):
            parts = line.split(" b/", 1)
            in_file = len(parts) == 2 and parts[1].strip().strip('"') == want
            current = None
            continue
        if not in_file or line.startswith(("--- ", "+++ ", "index ", "new file", "deleted file", "similarity",
                                           "rename ", "old mode", "new mode")):
            continue
        m = _HUNK.match(line)
        if m:
            current = Hunk(int(m.group(3)), [], [])
            hunks.append(current)
            continue
        if current is None or line.startswith("\\"):
            continue
        tag, text = line[:1], line[1:]
        if tag == " ":
            current.old_lines.append(text)
            current.new_lines.append(text)
        elif tag == "-":
            current.old_lines.append(text)
        elif tag == "+":
            current.new_lines.append(text)
    return hunks


def file_section(diff: str, path: str) -> str:
    """`diff` içinden yalnız `path` dosyasının bölümü (başlıklarıyla); yoksa boş."""
    want = path.replace("\\", "/").lstrip("./")
    out: list[str] = []
    keep = False
    for line in diff.splitlines(keepends=True):
        if line.startswith("diff --git "):
            parts = line.rstrip("\r\n").split(" b/", 1)
            keep = len(parts) == 2 and parts[1].strip().strip('"') == want
        if keep:
            out.append(line)
    return "".join(out)


def reverse_apply(text: str, diff: str, path: str) -> str:
    hunks = file_hunks(diff, path)
    if not hunks:
        raise RevertConflict(f"Kayıtlı değişiklikte {path} dosyasına ait parça yok")
    newline = "\r\n" if "\r\n" in text else "\n"
    trailing = text.endswith(("\n", "\r"))
    lines = [ln.rstrip("\r") for ln in text.split("\n")]
    if trailing:
        lines = lines[:-1]
    # Sondan başa: önceki parçaların satır numaraları kaymaz.
    for h in sorted(hunks, key=lambda h: -h.new_start):
        target = [ln.rstrip("\r") for ln in h.new_lines]
        guess = max(0, h.new_start - 1)
        pos = _find(lines, target, guess)
        if pos is None:
            raise RevertConflict(f"{path} dosyası deneyden sonra değişmiş; değişiklik otomatik geri alınamadı"
                                 f" (satır {h.new_start} civarı)")
        lines[pos:pos + len(target)] = [ln.rstrip("\r") for ln in h.old_lines]
    out = newline.join(lines)
    return out + newline if trailing else out


def _find(lines: list[str], target: list[str], guess: int) -> int | None:
    n = len(target)
    if n == 0:
        return guess if guess <= len(lines) else None
    for delta in range(SEARCH_RADIUS + 1):
        for pos in ((guess,) if delta == 0 else (guess - delta, guess + delta)):
            if 0 <= pos <= len(lines) - n and lines[pos:pos + n] == target:
                return pos
    return None


def revert_file(repo: Path, rel: str, diff: str, *, backup: Path) -> dict[str, str]:
    """Çalışma kopyasında `rel` dosyasına ters yamayı uygular (commit yok). Önce mevcut hâl `backup`'a yazılır."""
    root = repo.resolve()
    target = (repo / rel).resolve()
    if Path(rel).is_absolute() or ".." in Path(rel).parts or not target.is_relative_to(root) or target == root:
        raise RevertConflict(f"Depo dışı yol: {rel}")
    if not target.is_file():
        raise RevertConflict(f"Dosya bulunamadı: {rel}")
    raw = target.read_bytes()
    bom = raw.startswith(b"\xef\xbb\xbf")
    text = raw[3:].decode("utf-8") if bom else raw.decode("utf-8")
    new_text = reverse_apply(text, diff, rel)
    backup.parent.mkdir(parents=True, exist_ok=True)
    backup.write_bytes(raw)
    data = (b"\xef\xbb\xbf" if bom else b"") + new_text.encode("utf-8")
    tmp = target.with_name(target.name + ".pcc-tmp")
    tmp.write_bytes(data)
    os.replace(tmp, target)
    if target.read_bytes() != data:
        raise RevertConflict(f"{rel} yazıldıktan sonra doğrulanamadı")
    return {"path": rel, "backup": str(backup)}
