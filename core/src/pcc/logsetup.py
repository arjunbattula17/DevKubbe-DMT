# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Yapılandırılmış (JSONL), dönen dosya loglaması ve gizli bilgi maskeleme.

Kural: token, OAuth bilgisi, parola, API anahtarı hiçbir koşulda log dosyasına düşmez.
Çalışma anında üretilen gizli değerler (ör. yerel API token'ı) register_secret() ile
kaydedilir ve geçtikleri her yerde '***' ile değiştirilir.
"""

from __future__ import annotations

import json
import logging
import re
import sys
import threading
from logging.handlers import RotatingFileHandler
from pathlib import Path

from pcc.timeutil import now_iso

_secrets: set[str] = set()
_lock = threading.Lock()

_PATTERNS = [
    re.compile(r"(?i)(bearer\s+)[A-Za-z0-9._~+/=\-]{8,}"),
    re.compile(
        r"(?i)([\"']?(?:access_token|refresh_token|client_secret|password|passwd|api[_-]?key|"
        r"authorization|secret|token)[\"']?\s*[:=]\s*[\"']?)([^\"'\s,}&]{4,})"
    ),
    re.compile(r"(?i)(code=)[A-Za-z0-9/_\-]{10,}"),
    re.compile(r"\b(pcs_|agt_)[A-Za-z0-9_\-]{16,}"),  # PCC oturum ve ajan belirteçleri
    re.compile(r"([a-zA-Z][a-zA-Z0-9+.\-]*://)[^/@\s\"']+@"),  # adrese gömülü kullanıcı:belirteç
    re.compile(r"\b(gh[pousr]_|github_pat_|glpat-|xox[abpr]-|sk-ant-|AIza)[A-Za-z0-9_\-]{12,}"),
]
_PRIVATE_KEY = re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----.*?(?:-----END [A-Z0-9 ]*PRIVATE KEY-----|\Z)",
                          re.DOTALL)


def register_secret(value: str | None) -> None:
    if value and len(value) >= 6:
        with _lock:
            _secrets.add(value)
            # Çok satırlı gizli değer (PEM/.p8 anahtarı) logda tek satır olarak da görünebilir.
            if "\n" in value:
                _secrets.update(ln.strip() for ln in value.splitlines() if len(ln.strip()) >= 20)


def redact(text: str) -> str:
    with _lock:
        secrets = sorted(_secrets, key=len, reverse=True)
    for s in secrets:
        if s in text:
            text = text.replace(s, "***")
    text = _PRIVATE_KEY.sub("***", text)
    text = _PATTERNS[0].sub(r"\1***", text)
    text = _PATTERNS[1].sub(r"\1***", text)
    text = _PATTERNS[2].sub(r"\1***", text)
    text = _PATTERNS[3].sub(r"\1***", text)
    text = _PATTERNS[4].sub(r"\1***@", text)
    text = _PATTERNS[5].sub(r"\1***", text)
    return text


class RedactFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        try:
            message = record.getMessage()
        except Exception:
            message = str(record.msg)
        record.msg = redact(message)
        record.args = None
        if record.exc_info and not record.exc_text:
            record.exc_text = logging.Formatter().formatException(record.exc_info)
        if record.exc_text:
            record.exc_text = redact(record.exc_text)
        return True


_EXTRA_KEYS = ("job_id", "project_id", "kind", "event")


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        entry: dict = {
            "ts": now_iso(),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
        }
        for key in _EXTRA_KEYS:
            if hasattr(record, key):
                entry[key] = getattr(record, key)
        if record.exc_text:
            entry["exc"] = record.exc_text
        return json.dumps(entry, ensure_ascii=False)


def setup(log_dir: Path, *, dev: bool = False, console: bool = False, level: int = logging.INFO) -> None:
    """console=True: sunucu kipi; loglar dosyaya ek olarak stderr'e de yazılır (konteyner/Coolify log ekranı)."""
    log_dir.mkdir(parents=True, exist_ok=True)
    root = logging.getLogger()
    root.setLevel(level)
    for h in list(root.handlers):
        root.removeHandler(h)

    redactor = RedactFilter()
    file_handler = RotatingFileHandler(
        log_dir / "core.jsonl", maxBytes=5 * 1024 * 1024, backupCount=5, encoding="utf-8"
    )
    file_handler.setFormatter(JsonFormatter())
    file_handler.addFilter(redactor)
    root.addHandler(file_handler)

    if dev or console:
        # Windows konsolu varsayılan olarak cp1254/cp857 kullanır; Türkçe karakterler bozulmasın.
        reconfigure = getattr(sys.stderr, "reconfigure", None)
        if reconfigure:
            reconfigure(encoding="utf-8", errors="replace")
        console = logging.StreamHandler(sys.stderr)
        console.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
        console.addFilter(redactor)
        root.addHandler(console)

    # uvicorn kendi loglarını root üzerinden yazsın; erişim logu kapalı (token sızıntısı riski yok).
    for name in ("uvicorn", "uvicorn.error"):
        lg = logging.getLogger(name)
        lg.handlers.clear()
        lg.propagate = True
    logging.getLogger("uvicorn.access").disabled = True
