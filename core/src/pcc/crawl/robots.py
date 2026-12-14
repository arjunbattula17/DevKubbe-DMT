# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""robots.txt — Google'ın yorumlama kurallarıyla (RFC 9309 + Google belgesi).

- Gruplar: art arda gelen `User-agent` satırları bir grubu başlatır; kurallar o gruba aittir. Bir tarayıcı için
  yalnızca bir grup geçerlidir: kendi adını taşıyan (aynı adlı gruplar birleştirilir), yoksa `*`.
- Kurallar: `*` herhangi bir dizi, sondaki `$` adres sonu demektir. En uzun eşleşen kural kazanır; eşit uzunlukta
  `Allow` kazanır (en az kısıtlayıcı). Boş `Disallow:` her şeye izin verir. `/robots.txt` her zaman serbesttir.
- Boyut: ilk 500 KiB okunur (Google sınırı); bozuk satırlar yok sayılır.
- HTTP: 4xx (429 hariç) → her şeye izin; 5xx/429/ulaşılamadı → tarama yapılmaz (Google da taramayı durdurur).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from urllib.parse import quote, unquote, urlsplit

MAX_BYTES = 500 * 1024
_FIELD = re.compile(r"^\s*([A-Za-z-]+)\s*:\s*(.*?)\s*$")
_AGENT_TOKEN = re.compile(r"[A-Za-z_\-*]+")


def _normalize_path(value: str) -> str:
    """Yüzde kodlaması tek biçim: ASCII dışı karakterler UTF-8 %XX (büyük harf), mevcut kaçışlar korunur."""
    return quote(unquote(value), safe="/*$?=&;:@!,'()+~%-._")


def _wildcard_match(pattern: str, text: str) -> bool:
    """`*` herhangi bir dizi; kalıp metnin tamamıyla eşleşmeli. Açgözlü iki işaretçi: en kötü O(n·m).
    (Düzenli ifade `.*a.*a…b` biçiminde üstel geri izleme yapabilir; robots.txt üçüncü taraf girdisidir.)"""
    p = i = 0
    star = -1
    mark = 0
    while i < len(text):
        if p < len(pattern) and pattern[p] != "*" and pattern[p] == text[i]:
            p += 1
            i += 1
        elif p < len(pattern) and pattern[p] == "*":
            star, mark = p, i
            p += 1
        elif star != -1:
            p = star + 1
            mark += 1
            i = mark
        else:
            return False
    while p < len(pattern) and pattern[p] == "*":
        p += 1
    return p == len(pattern)


@dataclass(frozen=True, slots=True)
class Rule:
    allow: bool
    pattern: str
    body: str          # sondaki `$` olmadan; ardışık `*` tek yıldıza indirilmiş
    anchored: bool

    @classmethod
    def make(cls, allow: bool, pattern: str) -> Rule:
        p = _normalize_path(pattern)
        anchored = p.endswith("$")
        body = re.sub(r"\*+", "*", p[:-1] if anchored else p)
        return cls(allow, p, body, anchored)

    def matches(self, path: str) -> bool:
        # Önek eşleşmesi: bağlanmamış kural sonunda örtük `*` taşır.
        return _wildcard_match(self.body if self.anchored else self.body + "*", path)


@dataclass(slots=True)
class Group:
    agents: list[str] = field(default_factory=list)
    rules: list[Rule] = field(default_factory=list)


@dataclass(slots=True)
class Robots:
    groups: list[Group] = field(default_factory=list)
    sitemaps: list[str] = field(default_factory=list)
    mode: str = "parsed"              # parsed | allow_all | disallow_all
    truncated: bool = False
    invalid_lines: int = 0

    @classmethod
    def allow_all(cls) -> Robots:
        return cls(mode="allow_all")

    @classmethod
    def disallow_all(cls) -> Robots:
        return cls(mode="disallow_all")

    @classmethod
    def parse(cls, text: str) -> Robots:
        robots = cls()
        data = text.encode("utf-8")
        if len(data) > MAX_BYTES:
            text = data[:MAX_BYTES].decode("utf-8", errors="ignore")
            robots.truncated = True
        current: Group | None = None
        last_was_agent = False
        for raw in text.lstrip("\ufeff").splitlines():
            line = raw.split("#", 1)[0]
            if not line.strip():
                continue
            m = _FIELD.match(line)
            if not m:
                robots.invalid_lines += 1
                continue
            key, value = m.group(1).lower(), m.group(2)
            if key in ("user-agent", "useragent", "user agent"):
                if current is None or not last_was_agent:
                    current = Group()
                    robots.groups.append(current)
                token = _AGENT_TOKEN.match(value)
                current.agents.append(token.group(0).lower() if token else value.lower())
                last_was_agent = True
                continue
            last_was_agent = False
            if key == "sitemap":
                if value:
                    robots.sitemaps.append(value)
            elif key in ("allow", "disallow"):
                if current is None:  # grupsuz kural (Google yok sayar)
                    robots.invalid_lines += 1
                    continue
                if key == "disallow" and not value:
                    continue  # boş Disallow: her şeye izin
                if value:
                    current.rules.append(Rule.make(key == "allow", value))
        return robots

    def rules_for(self, agent: str) -> list[Rule]:
        token = agent.lower()
        specific = [g for g in self.groups if token in g.agents]
        chosen = specific or [g for g in self.groups if "*" in g.agents]
        return [r for g in chosen for r in g.rules]

    def decisive_rule(self, agent: str, url_or_path: str) -> Rule | None:
        """Adres için karar veren kural (en uzun eşleşme; eşit uzunlukta Allow). Kural yoksa ya da robots.txt
        ayrıştırılmadıysa (allow_all/disallow_all) None."""
        if self.mode != "parsed":
            return None
        parts = urlsplit(url_or_path)
        path = (parts.path or "/") + (f"?{parts.query}" if parts.query else "")
        if path == "/robots.txt":
            return None
        path = _normalize_path(path)
        best: Rule | None = None
        for rule in self.rules_for(agent):
            if rule.matches(path) and (best is None or len(rule.pattern) > len(best.pattern)
                                       or (len(rule.pattern) == len(best.pattern) and rule.allow)):
                best = rule
        return best

    def has_group(self, agent: str) -> bool:
        """Bu tarayıcının kendi adını taşıyan bir grup var mı (yoksa '*' grubu geçerlidir)."""
        return any(agent.lower() in g.agents for g in self.groups)

    def allowed(self, agent: str, url_or_path: str) -> bool:
        if self.mode == "allow_all":
            return True
        if self.mode == "disallow_all":
            return False
        best = self.decisive_rule(agent, url_or_path)
        return best is None or best.allow

    def blocks_all(self, agent: str = "googlebot") -> bool:
        """Site kökü bu tarayıcıya kapalı mı? (Felaket: `Disallow: /`.)"""
        return not self.allowed(agent, "/")


def from_response(status: int, text: str | None) -> Robots:
    """HTTP sonucuna göre (Google davranışı): 2xx ayrıştır, 4xx serbest, 5xx/429/ulaşılamadı kapalı."""
    if 200 <= status < 300:
        return Robots.parse(text or "")
    if 400 <= status < 500 and status != 429:
        return Robots.allow_all()
    return Robots.disallow_all()
