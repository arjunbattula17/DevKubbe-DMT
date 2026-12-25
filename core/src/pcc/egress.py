# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Sunucu kipi çıkış koruması (SSRF): iç ağ adreslerine giden TCP bağlantıları engellenir.

Tarayıcı, kural laboratuvarı, izleme, görseller… kullanıcının girdiği adreslere istek atar. Sunucuda bu adres
bulut sağlayıcısının meta veri servisine (169.254.169.254), Coolify paneline ya da Docker iç ağına çözülürse sunucu
kendi iç ağını yoklamaya dönerdi. Denetim adı değil, bağlanma anındaki gerçek IP'yi görür (Python `socket.connect`
denetim kancası): yönlendirmeler, DNS yeniden bağlama (rebinding) ve tüm HTTP kitaplıkları aynı noktadan geçer.

Masaüstü kipinde kurulmaz (yerel Ollama, yerel ağdaki siteler). İstisna gerekirse `PCC_EGRESS_ALLOW` (CIDR listesi).
"""

from __future__ import annotations

import ipaddress
import socket
import sys
from typing import Any

_state: dict[str, Any] = {"on": False, "allow": (), "installed": False}


class EgressBlocked(PermissionError):
    """OSError alt sınıfı: HTTP istemcileri bunu bağlantı hatası olarak görür (sonuç 'ulaşılamadı')."""


def blocked(ip_text: str) -> bool:
    try:
        ip = ipaddress.ip_address(ip_text.split("%", 1)[0])
    except ValueError:
        return False  # IP değil (ör. unix soketi yolu)
    if ip.version == 6 and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    if any(ip in net for net in _state["allow"]):
        return False
    return not ip.is_global


def _hook(event: str, args: tuple) -> None:
    if not _state["on"] or event != "socket.connect":
        return
    sock, address = args
    if getattr(sock, "family", None) not in (socket.AF_INET, socket.AF_INET6):
        return
    if isinstance(address, tuple) and address and isinstance(address[0], str) and blocked(address[0]):
        raise EgressBlocked(f"İç ağ adresine bağlantı engellendi: {address[0]}")


def parse_allow(text: str) -> tuple[ipaddress.IPv4Network | ipaddress.IPv6Network, ...]:
    nets = []
    for part in text.split(","):
        part = part.strip()
        if not part:
            continue
        try:
            nets.append(ipaddress.ip_network(part, strict=False))
        except ValueError as exc:
            raise ValueError(f"PCC_EGRESS_ALLOW: '{part}' geçerli bir IP ağı değil (ör. 10.0.5.0/24)") from exc
    return tuple(nets)


def enable(allow: tuple = ()) -> None:
    if not _state["installed"]:
        sys.addaudithook(_hook)  # kancalar kaldırılamaz; açık/kapalı durumu _state tutar
        _state["installed"] = True
    _state["allow"] = tuple(allow)
    _state["on"] = True


def disable() -> None:
    """Yalnız testler için: kanca kalır ama hiçbir şeyi engellemez."""
    _state["on"] = False
    _state["allow"] = ()
