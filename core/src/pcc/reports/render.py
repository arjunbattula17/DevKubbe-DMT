# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Toplanmış rapor verisinin (bkz. pcc.reports.collect.collect) biçime çevrilmesi: CSV, JSON, Excel, HTML.

Hiçbiri ağ erişimi yapmaz; girdi zaten bellekteki bir `dict`tir.
"""

from __future__ import annotations

import csv
import html
import io
import json
from typing import Any

from pcc.reports.model import SECTION_TITLES_TR


def to_json_bytes(data: dict[str, Any]) -> bytes:
    return json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8")


def _flatten(prefix: str, value: Any, out: list[tuple[str, str]]) -> None:
    if isinstance(value, dict):
        for k, v in value.items():
            _flatten(f"{prefix}.{k}" if prefix else str(k), v, out)
    elif isinstance(value, list):
        out.append((prefix, f"{len(value)} öğe"))
    else:
        out.append((prefix, "" if value is None else str(value)))


def to_csv_bytes(data: dict[str, Any]) -> bytes:
    """Her bölümün özet anahtar/değer çiftlerini tek bir tabloya düzleştirir (liste alanları öğe
    sayısı olarak gösterilir — ayrıntı için JSON/Excel kullanılır)."""
    buf = io.StringIO(newline="")
    writer = csv.writer(buf)
    writer.writerow(["bolum", "anahtar", "deger"])
    writer.writerow(["proje", "ad", data["proje"]["ad"]])
    writer.writerow(["proje", "olusturulma_zamani", data["olusturulma_zamani"]])
    for section_key, section in data["bolumler"].items():
        title = SECTION_TITLES_TR.get(section_key, section_key)
        rows: list[tuple[str, str]] = []
        _flatten("", section, rows)
        for key, val in rows:
            writer.writerow([title, key, val])
    return buf.getvalue().encode("utf-8-sig")


_EXCEL_INVALID_CHARS = str.maketrans({c: "-" for c in "[]:*?/\\"})


def _excel_sheet_name(title: str) -> str:
    return title.translate(_EXCEL_INVALID_CHARS)[:31]


def to_excel_bytes(data: dict[str, Any]) -> bytes:
    import xlsxwriter

    buf = io.BytesIO()
    wb = xlsxwriter.Workbook(buf, {"in_memory": True})
    bold = wb.add_format({"bold": True})

    overview = wb.add_worksheet("Proje")
    overview.write(0, 0, "Ad", bold)
    overview.write(0, 1, data["proje"]["ad"])
    overview.write(1, 0, "Alan adı", bold)
    overview.write(1, 1, data["proje"].get("alan_adi") or "")
    overview.write(2, 0, "Durum", bold)
    overview.write(2, 1, data["proje"]["durum"])
    overview.write(3, 0, "Oluşturulma", bold)
    overview.write(3, 1, data["olusturulma_zamani"])

    for section_key, section in data["bolumler"].items():
        title = _excel_sheet_name(SECTION_TITLES_TR.get(section_key, section_key))
        sheet = wb.add_worksheet(title)
        sheet.write(0, 0, "Anahtar", bold)
        sheet.write(0, 1, "Değer", bold)
        if not section.get("available", False):
            sheet.write(1, 0, "Durum")
            sheet.write(1, 1, "Ölçülmedi / veri yok")
            sheet.write(2, 0, "Neden")
            sheet.write(2, 1, section.get("reason_tr", ""))
            continue
        rows: list[tuple[str, str]] = []
        _flatten("", {k: v for k, v in section.items() if k != "available"}, rows)
        for i, (key, val) in enumerate(rows, start=1):
            sheet.write(i, 0, key)
            sheet.write(i, 1, val)
    wb.close()
    return buf.getvalue()


def to_html(data: dict[str, Any]) -> str:
    """PDF üretimi için (bkz. pcc.reports.pdf) yerel rapor HTML'i. Dış kaynak (CSS/JS/font) çekmez,
    tamamen gömülü/sade stil kullanır."""
    parts = [
        "<!doctype html><html lang='tr'><head><meta charset='utf-8'>"
        "<style>body{font-family:sans-serif;font-size:13px}"
        "h1{font-size:18px}h2{font-size:15px;margin-top:24px;border-bottom:1px solid #ccc}"
        "table{border-collapse:collapse;width:100%}td,th{border:1px solid #ddd;padding:4px 6px;"
        "text-align:left;vertical-align:top}.yok{color:#999}</style></head><body>",
        f"<h1>{html.escape(data['proje']['ad'])} — Proje Raporu</h1>",
        f"<p>Oluşturulma: {html.escape(data['olusturulma_zamani'])}</p>",
    ]
    for section_key, section in data["bolumler"].items():
        title = html.escape(SECTION_TITLES_TR.get(section_key, section_key))
        parts.append(f"<h2>{title}</h2>")
        if not section.get("available", False):
            reason = html.escape(section.get("reason_tr", ""))
            parts.append(f"<p class='yok'>Ölçülmedi / veri yok — {reason}</p>")
            continue
        rows: list[tuple[str, str]] = []
        _flatten("", {k: v for k, v in section.items() if k != "available"}, rows)
        parts.append("<table>")
        for key, val in rows:
            parts.append(f"<tr><td>{html.escape(key)}</td><td>{html.escape(val)}</td></tr>")
        parts.append("</table>")
    parts.append("</body></html>")
    return "".join(parts)
