# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Raporlar servisi: proje bazlı tam rapor, CSV/JSON/Excel/PDF biçiminde."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from pcc.reports import render
from pcc.reports.collect import collect
from pcc.reports.model import CONTENT_TYPES, EXTENSIONS, REPORT_FORMATS
from pcc.reports.pdf import PdfError

if TYPE_CHECKING:
    from pcc.services import Services


class ReportsError(ValueError):
    pass


class Reports:
    def __init__(self, svc: Services) -> None:
        self.svc = svc

    def generate(self, project_id: int, fmt: str, *, actor: str = "kullanici") -> dict[str, Any]:
        if fmt not in REPORT_FORMATS:
            raise ReportsError(f"Desteklenmeyen rapor biçimi: {fmt}")
        project = self.svc.projects.get(project_id)
        data = collect(self.svc, project_id)
        if fmt == "json":
            payload = render.to_json_bytes(data)
        elif fmt == "csv":
            payload = render.to_csv_bytes(data)
        elif fmt == "excel":
            payload = render.to_excel_bytes(data)
        else:
            try:
                payload = self.svc.pdf_renderer.render(render.to_html(data))
            except PdfError as exc:
                raise ReportsError(str(exc)) from exc
        slug = "".join(c if c.isalnum() else "-" for c in project["name"].lower()).strip("-") or "proje"
        filename = f"pcc-rapor-{slug}.{EXTENSIONS[fmt]}"
        self.svc.audit.record(
            "report.generate", f"Rapor üretildi ({fmt}): {project['name']}", actor_type="user", actor=actor,
            entity_type="project", entity_id=project_id, project_id=project_id, details={"format": fmt})
        return {"content_type": CONTENT_TYPES[fmt], "filename": filename, "data": payload}
