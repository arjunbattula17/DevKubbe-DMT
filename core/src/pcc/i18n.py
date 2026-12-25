# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Türkçe dil yardımcıları (çekirdekte üretilen kullanıcı metinleri için)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

# Sayıların okunuşundaki son hece → bulunma eki ('de/'da/'te/'ta). Ünlü uyumu ve sert ünsüz kuralı.
_LAST_DIGIT = {1: "de", 2: "de", 3: "te", 4: "te", 5: "te", 6: "da", 7: "de", 8: "de", 9: "da"}
_TENS = {1: "da", 2: "de", 3: "da", 4: "ta", 5: "de", 6: "ta", 7: "te", 8: "de", 9: "da"}


def locative(n: int) -> str:
    """Sayıya bulunma eki: 2 → "'de", 4 → "'te", 9 → "'da", 40 → "'ta", 100 → "'de"."""
    n = abs(int(n))
    if n == 0:
        return "'da"
    if n % 10:
        return "'" + _LAST_DIGIT[n % 10]
    if n % 100:
        return "'" + _TENS[(n % 100) // 10]
    return "'de"  # yüz, bin, milyon… hepsi ince ünlülü ve yumuşak ünsüzle biter


def tr_int(n: int) -> str:
    """Türkçe binlik ayırıcı: 1000000 → "1.000.000"."""
    return f"{n:,}".replace(",", ".")


def tr_dec(x: float, digits: int = 1) -> str:
    """Türkçe ondalık: 71.6 → "71,6", 1234.5 → "1.234,5"."""
    return f"{x:,.{digits}f}".translate(str.maketrans(",.", ".,"))


TR_MONTHS = ("Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım",
             "Aralık")


def tr_day(iso_date: str) -> str:
    """'2026-10-14' → '14 Ekim' (bildirim başlıkları için; yıl yazılmaz)."""
    _y, m, d = (int(x) for x in iso_date[:10].split("-"))
    return f"{d} {TR_MONTHS[m - 1]}"


# Türkçe alfabe sırası (büyük/küçük harf duyarsız). Türkçede olmayan q, w, x Latin sırasındaki yerinde durur;
# şapkalı harfler (â, î, û) yalın harfle aynı sayılır. Listede olmayan karakterler harflerden sonra gelir.
_TR_ORDER = " 0123456789abcçdefgğhıijklmnoöpqrsştuüvwxyz"
_TR_RANK = {ch: i for i, ch in enumerate(_TR_ORDER)}
_TR_RANK |= {"â": _TR_RANK["a"], "î": _TR_RANK["i"], "û": _TR_RANK["u"]}


def tr_sort_key(text: str) -> tuple[tuple[int, ...], str]:
    """Türkçe sıralama anahtarı: "İnci Tur" I/İ harfinde, "Çelik" C'den sonra yer alır (SQLite'ın ikili sırası
    bunları Z'den sonraya atıyordu). Eşit görünen adlar özgün metinle ayrılır; sıra her zaman aynıdır."""
    low = text.replace("I", "ı").replace("İ", "i").lower()
    return tuple(_TR_RANK.get(ch, len(_TR_ORDER) + ord(ch)) for ch in low), text


def tr_collate(a: str, b: str) -> int:
    """SQLite `COLLATE TR` karşılaştırması (bağlantılara `Database._open` ekler)."""
    ka, kb = tr_sort_key(a), tr_sort_key(b)
    return (ka > kb) - (ka < kb)


# --- doğrulama hataları (pydantic) → Türkçe; strateji belgeleri ve API istekleri ortak kullanır ----
_ERROR_MESSAGES = {
    "missing": "zorunlu alan eksik",
    "extra_forbidden": "bilinmeyen alan (yazım hatası olabilir)",
    "string_type": "metin olmalı",
    "bool_type": "doğru/yanlış (true/false) olmalı",
    "bool_parsing": "doğru/yanlış (true/false) olmalı",
    "int_type": "tam sayı olmalı",
    "int_parsing": "tam sayı olmalı",
    "int_from_float": "tam sayı olmalı",
    "float_type": "sayı olmalı",
    "float_parsing": "sayı olmalı",
    "list_type": "liste olmalı",
    "dict_type": "nesne (anahtar: değer) olmalı",
    "model_type": "nesne (anahtar: değer) olmalı",
    "model_attributes_type": "nesne (anahtar: değer) olmalı",
    "too_short": "en az {min_length} öğe/karakter olmalı",
    "too_long": "en fazla {max_length} öğe/karakter olmalı",
    "string_too_short": "en az {min_length} karakter olmalı",
    "string_too_long": "en fazla {max_length} karakter olmalı",
    "greater_than": "{gt} değerinden büyük olmalı",
    "greater_than_equal": "en az {ge} olmalı",
    "less_than": "{lt} değerinden küçük olmalı",
    "less_than_equal": "en fazla {le} olmalı",
    "string_pattern_mismatch": "biçim hatalı",
    "json_invalid": "istek gövdesi geçerli JSON değil",
    "json_type": "geçerli JSON olmalı",
    "date_parsing": "geçerli bir tarih olmalı (YYYY-AA-GG)",
    "date_from_datetime_parsing": "geçerli bir tarih olmalı (YYYY-AA-GG)",
    "datetime_parsing": "geçerli bir tarih-saat olmalı",
    "datetime_from_date_parsing": "geçerli bir tarih-saat olmalı",
    "url_parsing": "geçerli bir URL olmalı",
    "url_scheme": "URL http ya da https olmalı",
}


def error_path(loc: Sequence[Any], root: str = "(belge)") -> str:
    """('rules', 3, 'detector') → "rules[3].detector"; boş konum → root."""
    out = ""
    for part in loc:
        if isinstance(part, int):
            out += f"[{part}]"
        else:
            name = "schema" if part == "schema_" else str(part)
            out += f".{name}" if out else name
    return out or root


def error_message(err: Mapping[str, Any], pattern_hints: Mapping[str, str] | None = None) -> str:
    """Pydantic hata kaydını Türkçe cümleye çevirir. Bilinmeyen tipte İngilizce mesaj yerine tip kodu gösterilir."""
    kind = str(err.get("type", ""))
    ctx = dict(err.get("ctx") or {})
    if kind in ("literal_error", "enum"):
        expected = str(ctx.get("expected", "")).replace(" or ", " ya da ")
        return f"geçersiz değer '{err.get('input')}'; izin verilenler: {expected}"
    if kind == "string_pattern_mismatch" and pattern_hints:
        hint = pattern_hints.get(str(ctx.get("pattern", "")))
        if hint:
            return hint
    if kind in ("value_error", "assertion_error"):
        # Kendi doğrulayıcılarımızın mesajı (Türkçe yazılır)
        return str(err.get("msg", "")).removeprefix("Value error, ").removeprefix("Assertion failed, ")
    template = _ERROR_MESSAGES.get(kind)
    if template is None:
        return f"geçersiz değer ({kind})" if kind else "geçersiz değer"
    values = {k: tr_int(v) if isinstance(v, int) and not isinstance(v, bool) else v for k, v in ctx.items()}
    try:
        return template.format(**values)
    except (KeyError, IndexError):
        return template


# --- Faz 92: İngilizce yanıt (açık kaynak) ---------------------------------------------------------------------
# Çekirdek metinleri Türkçe üretilir. İstemci `Accept-Language: en` gönderirse JSON yanıttaki kullanıcı metinleri
# (`detail`, `problems`, `*_tr` alanları) `locales/en.json` kataloğuyla çevrilir. Katalog anahtarı kaynaktaki kalıptır
# (f-string ifadeleri `{}`; scripts/extract_core_messages.py üretir). Çevirisi olmayan metin Türkçe kalır (uydurma yok).
import json  # noqa: E402
import re  # noqa: E402
from contextvars import ContextVar  # noqa: E402
from functools import lru_cache  # noqa: E402
from pathlib import Path  # noqa: E402

CATALOG_PATH = Path(__file__).parent / "locales" / "en.json"
_LANG: ContextVar[str] = ContextVar("pcc_lang", default="tr")
_TRANSLATED_KEYS = frozenset({"detail", "problems", "message", "error", "sample_message", "content_scope", "scope",
                              "last_error", "progress_text", "skipped", "changelog"})
# Kullanıcının yazdığı metin de olabilen alanlar: yalnız katalogdaki bir metnin birebir aynısıysa çevrilir.
_EXACT_KEYS = frozenset({"label", "description"})


def lang_from_header(value: str | None) -> str:
    """`Accept-Language` başlığından dil: ilk tercih İngilizceyse "en", değilse "tr"."""
    first = (value or "").split(",")[0].strip().lower()
    return "en" if first.startswith("en") else "tr"


def set_lang(lang: str) -> None:
    _LANG.set("en" if lang == "en" else "tr")


def current_lang() -> str:
    return _LANG.get()


@lru_cache(maxsize=1)
def _catalog() -> tuple[dict[str, str], dict[str, list[tuple[re.Pattern[str], str]]]]:
    try:
        raw: dict[str, str] = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raw = {}
    exact: dict[str, str] = {}
    buckets: dict[str, list[tuple[re.Pattern[str], str]]] = {}
    for src, dst in raw.items():
        if not dst or src.count("{}") != dst.count("{}"):
            continue
        plain = src.replace("{{", "{").replace("}}", "}")
        if "{}" not in src:
            exact[plain] = dst.replace("{{", "{").replace("}}", "}")
            continue
        parts = src.split("{}")
        pattern = "^" + "(.*?)".join(re.escape(p.replace("{{", "{").replace("}}", "}")) for p in parts) + "$"
        buckets.setdefault(parts[0][:4], []).append((re.compile(pattern, re.S), dst))
    for items in buckets.values():
        items.sort(key=lambda it: -len(it[0].pattern))  # uzun (daha belirgin) kalıp önce
    return exact, buckets


# Kural mesajları parçalardan kurulur ("Canonical sorunlu: https değil; göreli adres: /a"). Bütünü katalogda yoksa bu
# ayraçlardan (genişten dara, yalnız parantez dışında) bölünüp parçalar ayrı ayrı çevrilir.
_SEPARATORS = (" · ", "; ", " — ", " – ", ": ", ", ")
_TAIL = re.compile(r"^(.+?) \((.+)\)$", re.S)
# Kaynakta değişkenle gelen cümle başları (f"{yer} 1/3 görsel ..."): kalıp eşlenirken tek işaretle temsil edilir.
_LEADS = (("Ana içerikte (OG görseli dahil) ", "Main content (including the OG image):"),
          ("Ana içerikte ", "Main content:"), ("Sayfada ", "Page:"))
_LEAD_MARK = "\x02"
_MAX_DEPTH = 7


def _top_level(text: str, sep: str) -> list[int]:
    """`sep`'in parantez dışındaki konumları."""
    out, depth = [], 0
    for i, ch in enumerate(text):
        depth += (ch == "(") - (ch == ")")
        if depth <= 0 and text.startswith(sep, i):
            out.append(i)
    return out


def _balanced(text: str) -> bool:
    depth = 0
    for ch in text:
        depth += (ch == "(") - (ch == ")")
        if depth < 0:
            return False
    return depth == 0


def _swallows(m: re.Match[str], dst: str, *, anchored: bool) -> bool:
    """Kalıp birden çok parçayı tek metin sanıp yutuyor mu ("{} yok" ← "A yok; B yok")? Sabit metinle başlayan kalıpta
    (`anchored`) yalnız "; " sayılır ve metnin sonuna uzanan parça serbesttir."""
    spans = [m.span(g) for g in range(1, len(m.groups()) + 1)]
    if anchored:
        spans = [s for s in spans if s[1] < len(m.string)]
    elif not all(_balanced(g) for g in m.groups()):   # "atlandı (anahtar yok)" → "{} yok)" değil
        return True
    seps = [s for s in (("; ",) if anchored else (" · ", "; ", ": ")) if s not in dst and s in m.string]
    return any(a <= i < b for sep in seps for i in _top_level(m.string, sep) for a, b in spans)


def _fill(m: re.Match[str], dst: str, depth: int) -> str:
    out = dst.replace("{{", "\0").replace("}}", "\1")
    for g in m.groups():
        out = out.replace("{}", translate(g, "en", depth + 1).replace("{}", "{ }"), 1)
    return out.replace("\0", "{").replace("\1", "}")


def translate(text: str, lang: str | None = None, _depth: int = 0) -> str:
    """Türkçe metni seçili dile çevirir; katalogda karşılığı yoksa olduğu gibi döner."""
    if (lang or current_lang()) != "en" or not text or _depth > _MAX_DEPTH:
        return text
    exact, buckets = _catalog()
    hit = exact.get(text)
    if hit is not None:
        return hit
    for key in (text[:4], text[:3], text[:2], text[:1]):
        for pattern, dst in buckets.get(key, ()):
            m = pattern.match(text)
            if m and not _swallows(m, dst, anchored=True):
                return _fill(m, dst, _depth)
    for lead, en in _LEADS:
        if text.startswith(lead):
            marked = _LEAD_MARK + " " + text[len(lead):]
            done = translate(marked, "en", _depth + 1)
            if done != marked:
                return done.replace(_LEAD_MARK, en)
    for pattern, dst in buckets.get("", ()):
        m = pattern.match(text)
        if m and not _swallows(m, dst, anchored=False):
            return _fill(m, dst, _depth)
    for sep in _SEPARATORS:
        cuts = _top_level(text, sep)
        if cuts:
            cuts = cuts[:1] if sep == ": " else cuts
            ends = [*cuts, len(text)]
            parts = [text[a:b] for a, b in zip([0, *(c + len(sep) for c in cuts)], ends, strict=True)]
            done_parts = [translate(part, "en", _depth + 1) for part in parts]
            return sep.join(done_parts) if done_parts != parts else text
    if m := _TAIL.match(text):
        return f"{translate(m[1], 'en', _depth + 1)} ({translate(m[2], 'en', _depth + 1)})"
    return text


def _extra_keys(obj: Mapping[Any, Any]) -> frozenset[str]:
    """Genel adlı alanlar (name, note, text) yalnız biçiminden tanınan kayıtlarda çevrilir: kural, strateji, uyarı."""
    if "detector" in obj:
        return frozenset({"name", "recommendation", "note"})
    if "rules" in obj and "applies_to" in obj:
        return frozenset({"name"})
    if "level" in obj and "code" in obj:
        return frozenset({"text"})
    return frozenset()


def translate_payload(obj: Any, lang: str | None = None) -> Any:
    """JSON yanıtındaki kullanıcı metinlerini çevirir (`*_tr`, `_TRANSLATED_KEYS`, tanınan kayıtların metinleri)."""
    if (lang or current_lang()) != "en":
        return obj
    if isinstance(obj, dict):
        out: dict[Any, Any] = {}
        extra = _extra_keys(obj)
        for k, v in obj.items():
            if k in _EXACT_KEYS and isinstance(v, str):
                out[k] = _catalog()[0].get(v.strip(), v)
                continue
            if isinstance(k, str) and (k.endswith("_tr") or k in _TRANSLATED_KEYS or k in extra):
                if isinstance(v, str):
                    out[k] = translate(v, "en")
                    continue
                if isinstance(v, list):
                    out[k] = [translate(x, "en") if isinstance(x, str) else translate_payload(x, "en") for x in v]
                    continue
            out[k] = translate_payload(v, "en")
        return out
    if isinstance(obj, list):
        return [translate_payload(x, "en") for x in obj]
    return obj


def prompt_language(lang: Any) -> str:
    """Claude/Ollama istemlerinin başına eklenen dil yönergesi (Faz 92). İstemler Türkçe yazılıdır; İngilizce seçiliyse
    kullanıcıya dönecek metinler İngilizce istenir, okunan işaretler ([SONUÇ], karar sözcükleri, JSON alanları) aynen
    kalır."""
    if lang != "en":
        return ""
    return ("LANGUAGE: Write every text meant for the user (summaries, explanations, reasons, notes) in English. "
            "Keep all required markers, keywords, verdict words and JSON field names exactly as specified below.\n\n")
