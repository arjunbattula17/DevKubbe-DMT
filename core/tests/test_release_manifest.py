# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Sürüm yayını: kurulu uygulamaların reddedeceği imza yayından önce yakalanır (scripts/release_manifest.py)."""

import base64
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
if not (SCRIPTS / "release_manifest.py").is_file():
    pytest.skip("depo kökündeki betikler bu imajda yok", allow_module_level=True)
sys.path.insert(0, str(SCRIPTS))

import release_manifest  # noqa: E402

KEY, OTHER = b"anahtar1", b"anahtar2"


def _b64(raw: bytes) -> str:
    return base64.b64encode(raw).decode()


def _pubkey(key_id: bytes) -> str:
    return _b64(f"untrusted comment: minisign public key\n{_b64(b'Ed' + key_id + bytes(32))}\n".encode())


def _signature(key_id: bytes, comment: str) -> str:
    lines = ["untrusted comment: signature", _b64(b"ED" + key_id + bytes(64)), f"trusted comment: {comment}",
             _b64(bytes(64))]
    return _b64("\n".join(lines).encode())


@pytest.mark.parametrize(("signature", "problem"), [
    (_signature(KEY, "timestamp:1\tfile:x.exe\tversion:1.2.3"), None),
    (_signature(KEY, "timestamp:1\tfile:x.exe"), "imzadaki sürüm yok"),
    (_signature(KEY, "timestamp:1\tfile:x.exe\tversion:1.2.2"), "imzadaki sürüm 1.2.2"),
    (_signature(OTHER, "timestamp:1\tfile:x.exe\tversion:1.2.3"), "eşleşmiyor"),
    ("bozuk", "biçimi geçersiz"),
])
def test_imza_denetimi(signature: str, problem: str | None) -> None:
    got = release_manifest.signature_problem(signature, "1.2.3", _pubkey(KEY))
    assert got is None if problem is None else problem in (got or "")
