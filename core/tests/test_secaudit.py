# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Faz 12: Security (yalnızca pasif) — başlık/çerez/CORS/TLS/açıkta kalan dosya problama,
gizli anahtar taraması. Aktif saldırı/kaba kuvvet/yük testi yok; testlerde gerçek ağ isteği yok
(StubHttpFetcher/StubTlsProbe deterministiktir). Not: `pcc/security.py` (LocalGuard ASGI ara katmanı)
ile çakışmayı önlemek için bu özellik `pcc.secaudit` paketinde yaşar (bkz. test_security.py = LocalGuard)."""

from __future__ import annotations

from itertools import pairwise

import pytest

from pcc.secaudit.probe import StubHttpFetcher, StubTlsProbe, TlsInfo
from pcc.secaudit.repoaudit import RepoAuditError, scan_secrets
from pcc.services import Services
from test_polite import FakeTime

_counter = [0]


def make_project(svc: Services) -> tuple[int, str]:
    _counter[0] += 1
    host = f"guv{_counter[0]}.com"
    pid = svc.projects.create({"name": f"Güvenlik {_counter[0]}", "primary_domain": host, "connections": []})["id"]
    return pid, host


def _good_headers() -> dict[str, str]:
    return {
        "strict-transport-security": "max-age=63072000",
        "content-security-policy": "default-src 'self'",
        "x-frame-options": "DENY",
        "x-content-type-options": "nosniff",
        "referrer-policy": "no-referrer",
        "permissions-policy": "geolocation=()",
        "set-cookie": "session=abc; Secure; HttpOnly; SameSite=Strict",
    }


def test_scan_classifies_present_headers(svc: Services) -> None:
    pid, host = make_project(svc)
    http = StubHttpFetcher({
        f"https://{host}/": {"status": 200, "headers": _good_headers(), "body": "<html></html>"},
    })
    tls = StubTlsProbe({host: TlsInfo(host, reachable=True, not_after="2027-01-01T00:00:00+00:00",
                                      days_remaining=400, issuer="Let's Encrypt", chain_length=2)})
    result = svc.security.scan(pid, http=http, tls=tls)
    headers = {h["header"]: h["present"] for h in result["headers"]}
    assert headers["strict-transport-security"] == 1
    assert headers["content-security-policy"] == 1
    cookies = {c["cookie_name"]: c for c in result["cookies"]}
    assert cookies["session"]["secure"] == 1
    assert cookies["session"]["http_only"] == 1
    assert cookies["session"]["same_site"] == "Strict"
    tls_row = result["tls"][0]
    assert tls_row["reachable"] == 1
    assert tls_row["days_remaining"] == 400


def test_scan_missing_headers_reported_as_absent(svc: Services) -> None:
    pid, host = make_project(svc)
    http = StubHttpFetcher({f"https://{host}/": {"status": 200, "headers": {}, "body": ""}})
    result = svc.security.scan(pid, http=http, tls=StubTlsProbe({}))
    assert all(h["present"] == 0 for h in result["headers"])
    assert result["cookies"] == []
    tls_row = result["tls"][0]
    assert tls_row["reachable"] == 0


def test_cookie_flags_parsed() -> None:
    from pcc.secaudit.service import _parse_set_cookie

    assert _parse_set_cookie("session=abc; Secure; HttpOnly; SameSite=Strict") == [
        ("session", {"secure": True, "http_only": True, "same_site": "Strict"})]
    assert _parse_set_cookie("tracker=xyz") == [
        ("tracker", {"secure": False, "http_only": False, "same_site": None})]
    assert _parse_set_cookie("") == []


def test_cors_reflection_marked_when_origin_echoed(svc: Services) -> None:
    pid, host = make_project(svc)
    url = f"https://{host}/"
    http = StubHttpFetcher({
        url: {"status": 200, "headers": {"access-control-allow-origin": "https://pcc-security-probe.invalid"}},
    })
    result = svc.security.scan(pid, http=http, tls=StubTlsProbe({}))
    cors_row = result["cors"][0]
    assert cors_row["reflected"] == 1


def test_cors_not_reflected_when_header_absent(svc: Services) -> None:
    pid, host = make_project(svc)
    http = StubHttpFetcher({f"https://{host}/": {"status": 200, "headers": {}}})
    result = svc.security.scan(pid, http=http, tls=StubTlsProbe({}))
    assert result["cors"][0]["reflected"] == 0


def test_exposed_probe_stores_hash_not_content(svc: Services) -> None:
    pid, host = make_project(svc)
    secret_body = "DB_PASSWORD=cok-gizli-bir-deger-123"
    http = StubHttpFetcher({
        f"https://{host}/": {"status": 200, "headers": {}, "body": ""},
        f"https://{host}/.env": {"status": 200, "headers": {}, "body": secret_body},
    })
    result = svc.security.scan(pid, http=http, tls=StubTlsProbe({}))
    env_row = next(r for r in result["exposed"] if r["path"] == "/.env")
    assert env_row["exposed"] == 1
    assert env_row["size_bytes"] == len(secret_body.encode("utf-8"))
    assert env_row["content_hash"] is not None
    raw = svc.db.query("SELECT * FROM security_exposed_results WHERE scan_id=?", (result["id"],))
    dumped = str(raw)
    assert "cok-gizli" not in dumped
    assert secret_body not in dumped


def test_exposed_probe_not_found_marked_false(svc: Services) -> None:
    pid, host = make_project(svc)
    http = StubHttpFetcher({
        f"https://{host}/": {"status": 200, "headers": {}, "body": ""},
        f"https://{host}/.env": {"status": 404, "headers": {}, "body": ""},
    })
    result = svc.security.scan(pid, http=http, tls=StubTlsProbe({}))
    env_row = next(r for r in result["exposed"] if r["path"] == "/.env")
    assert env_row["exposed"] == 0


def test_admin_panel_port_probe_uses_plain_http(svc: Services) -> None:
    pid, host = make_project(svc)
    http = StubHttpFetcher({
        f"https://{host}/": {"status": 200, "headers": {}, "body": ""},
        f"http://{host}:8080/": {"status": 200, "headers": {}, "body": ""},
    })
    result = svc.security.scan(pid, http=http, tls=StubTlsProbe({}))
    panel_row = next(r for r in result["exposed"] if r["kind"] == "panel" and r["path"] == ":8080")
    assert panel_row["exposed"] == 1


def test_repo_audit_missing_clone_path_means_not_checked(svc: Services) -> None:
    # REAL_CLONING_ENABLED=False olduğu için <veri kökü>\clones\<proje>\ diskte asla var olmaz; bu durumda
    # 'kontrol edilmedi' döner, hiçbir dosya okunmaz.
    pid, host = make_project(svc)
    http = StubHttpFetcher({f"https://{host}/": {"status": 200, "headers": {}}})
    result = svc.security.scan(pid, http=http, tls=StubTlsProbe({}))
    assert result["secrets"] == []
    dep = result["dependencies"][0]
    assert dep["checked"] == 0
    assert "kapalı" in dep["reason_tr"]


def test_scan_secrets_raises_when_path_missing(tmp_path) -> None:
    missing = tmp_path / "does-not-exist"
    try:
        scan_secrets(missing)
    except RepoAuditError:
        pass
    else:
        raise AssertionError("beklenen RepoAuditError")


def test_scan_secrets_masks_value_never_stores_raw(tmp_path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    secret_value = "AKIAABCDEFGHIJKLMNOP"
    (repo / "config.py").write_text(f'aws_key = "{secret_value}"\n', encoding="utf-8")
    findings = scan_secrets(repo)
    assert len(findings) == 1
    f = findings[0]
    assert secret_value not in f.masked
    assert f.masked.startswith("AKIA")
    assert f.value_hash and len(f.value_hash) == 64


def test_scan_secrets_skips_node_modules_and_git(tmp_path) -> None:
    repo = tmp_path / "repo"
    (repo / "node_modules").mkdir(parents=True)
    (repo / "node_modules" / "evil.js").write_text('token = "xoxb-1234567890-should-not-match-here"\n')
    (repo / ".git").mkdir()
    (repo / ".git" / "config").write_text('token = "xoxb-1234567890-should-not-match-either"\n')
    (repo / "real.py").write_text('token = "xoxb-1234567890-this-one-counts"\n')
    findings = scan_secrets(repo)
    assert findings
    assert all(f.file_path == "real.py" for f in findings)


def test_live_http_fetcher_blocks_untrusted_host() -> None:
    from pcc.secaudit.probe import LiveHttpFetcher

    class _StubClient:
        def stream(self, *a, **k):  # pragma: no cover - çağrılmamalı
            raise AssertionError("güvenilmeyen host'a istek atılmamalı")

    fetcher = LiveHttpFetcher(_StubClient(), trusted_hosts={"guvenli.com"})
    resp = fetcher.get("https://baska-bir-site.com/")
    assert resp.status == 0
    assert resp.error_kind == "blocked"


def test_live_http_fetcher_blocks_private_host() -> None:
    from pcc.secaudit.probe import LiveHttpFetcher

    class _StubClient:
        def stream(self, *a, **k):  # pragma: no cover
            raise AssertionError("özel ağ adresine istek atılmamalı")

    fetcher = LiveHttpFetcher(_StubClient(), trusted_hosts={"localhost"})
    resp = fetcher.get("https://localhost/")
    assert resp.status == 0
    assert resp.error_kind == "blocked"


def test_live_scan_goes_through_host_budget(svc: Services, monkeypatch: pytest.MonkeyPatch) -> None:
    """Gerçek problar (HTTP + TLS) art arda gönderilmez: başlangıçlar arası en az 1000 ms, aynı anda tek istek;
    beklerken veritabanı yazma kilidi tutulmaz."""
    import pcc.secaudit.service as sec_service

    pid, host = make_project(svc)
    time = FakeTime()
    starts: list[float] = []

    def mark() -> None:
        assert not svc.db.conn().in_transaction
        assert time.gates.get(host).active == 1
        starts.append(time.t)

    class Http(StubHttpFetcher):
        def get(self, url: str, *, headers: dict[str, str] | None = None):
            mark()
            return super().get(url, headers=headers)

    class Tls(StubTlsProbe):
        def probe(self, h: str) -> TlsInfo:
            mark()
            return super().probe(h)

    http = Http({f"https://{host}/": {"status": 200}})
    monkeypatch.setattr(sec_service, "default_http_fetcher", lambda hosts: http)
    monkeypatch.setattr(sec_service, "default_tls_probe", lambda hosts: Tls({}))
    monkeypatch.setattr(sec_service, "shared_budgets", time.shared)
    svc.security.scan(pid)
    assert len(starts) == len(http.requests) + 1 and len(starts) > 10
    assert all(b - a >= 1.0 for a, b in pairwise(starts))
    assert time.gates.get(host).active == 0


def test_live_tls_probe_blocks_untrusted_host() -> None:
    from pcc.secaudit.probe import LiveTlsProbe

    probe = LiveTlsProbe(trusted_hosts={"guvenli.com"})
    info = probe.probe("baska-bir-site.com")
    assert info.reachable is False
    assert "izlenmeyen" in (info.error_tr or "")


def test_security_requires_hosts(svc: Services) -> None:
    pid = svc.projects.create({"name": "Host'suz", "connections": []})["id"]
    try:
        svc.security.scan(pid, http=StubHttpFetcher({}), tls=StubTlsProbe({}))
    except Exception as exc:
        assert "host" in str(exc).lower()
    else:
        raise AssertionError("beklenen hata (host yok)")
