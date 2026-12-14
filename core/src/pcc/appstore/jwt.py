# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Mağaza API'leri için JWT imzalama (Faz 48) — yalnız `cryptography` ile, ek paket yok.

- Apple App Store Connect: ES256, `.p8` (PKCS#8 EC P-256) anahtarı. JWS imzası DER değil, 64 baytlık r‖s'tir.
- Google servis hesabı: RS256, JSON dosyasındaki `private_key`; belirteç uç noktasına `jwt-bearer` onayı olarak gider.
"""

from __future__ import annotations

import base64
import json
from typing import Any

from cryptography.exceptions import UnsupportedAlgorithm
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, padding, rsa
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature


class JwtError(ValueError):
    pass


def b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _segments(header: dict[str, Any], claims: dict[str, Any]) -> bytes:
    h = b64url(json.dumps(header, separators=(",", ":")).encode())
    c = b64url(json.dumps(claims, separators=(",", ":")).encode())
    return f"{h}.{c}".encode("ascii")


def _load_private_key(pem: str) -> Any:
    try:
        return serialization.load_pem_private_key(pem.strip().encode("utf-8"), password=None)
    except (ValueError, TypeError, UnsupportedAlgorithm) as exc:
        raise JwtError("Özel anahtar okunamadı (PEM biçiminde değil ya da bozuk)") from exc


def check_es256_key(pem: str) -> None:
    key = _load_private_key(pem)
    if not isinstance(key, ec.EllipticCurvePrivateKey) or key.curve.name != "secp256r1":
        raise JwtError("Bu bir App Store Connect anahtarı değil (P-256 EC anahtarı bekleniyor)")


def check_rs256_key(pem: str) -> None:
    if not isinstance(_load_private_key(pem), rsa.RSAPrivateKey):
        raise JwtError("Servis hesabı anahtarı RSA değil")


def sign_es256(pem: str, header: dict[str, Any], claims: dict[str, Any]) -> str:
    key = _load_private_key(pem)
    if not isinstance(key, ec.EllipticCurvePrivateKey):
        raise JwtError("ES256 için EC anahtarı gerekiyor")
    signing_input = _segments({**header, "alg": "ES256", "typ": "JWT"}, claims)
    r, s = decode_dss_signature(key.sign(signing_input, ec.ECDSA(hashes.SHA256())))
    return f"{signing_input.decode()}.{b64url(r.to_bytes(32, 'big') + s.to_bytes(32, 'big'))}"


def sign_rs256(pem: str, header: dict[str, Any], claims: dict[str, Any]) -> str:
    key = _load_private_key(pem)
    if not isinstance(key, rsa.RSAPrivateKey):
        raise JwtError("RS256 için RSA anahtarı gerekiyor")
    signing_input = _segments({**header, "alg": "RS256", "typ": "JWT"}, claims)
    sig = key.sign(signing_input, padding.PKCS1v15(), hashes.SHA256())
    return f"{signing_input.decode()}.{b64url(sig)}"
