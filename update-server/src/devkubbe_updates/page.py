# SPDX-License-Identifier: MIT
# Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
"""Herkese açık indirme sayfası (tek dosya, betiksiz, dış kaynaksız)."""

from __future__ import annotations

from html import escape
from typing import Any

_CSS = """
:root{--bg:#f4f6fb;--panel:#fff;--ink:#101828;--muted:#5b6475;--line:#d9deea;--accent:#2563eb;--accent-ink:#fff;--ok:#0f8a4f}
@media (prefers-color-scheme:dark){:root{--bg:#0a0f1c;--panel:#111a2e;--ink:#e8edf8;--muted:#9aa6c0;--line:#22304f;--accent:#4d8dff;--accent-ink:#04122e;--ok:#3ecf8e}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.55 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif}
main{max-width:46rem;margin:0 auto;padding:2.5rem 1rem 4rem}
h1{font-size:2rem;margin:0 0 .25rem}
h2{font-size:1.1rem;margin:2rem 0 .5rem}
p{margin:.4rem 0}
.sub{color:var(--muted)}
.card{background:var(--panel);border:1px solid var(--line);border-radius:14px;padding:1.25rem;margin-top:1.5rem}
.btn{display:inline-block;background:var(--accent);color:var(--accent-ink);text-decoration:none;font-weight:600;
padding:.8rem 1.4rem;border-radius:10px}
.btn:focus-visible{outline:3px solid var(--ink);outline-offset:2px}
.meta{display:flex;flex-wrap:wrap;gap:.4rem 1.5rem;color:var(--muted);font-size:.9rem;margin-top:.9rem}
code{font:.8rem ui-monospace,Consolas,monospace;word-break:break-all}
ol,ul{padding-left:1.2rem;margin:.4rem 0}
li{margin:.25rem 0}
.notes{white-space:pre-wrap;margin-top:.6rem}
.warn{border-left:4px solid var(--accent);padding-left:.8rem;color:var(--muted)}
footer{margin-top:2.5rem;color:var(--muted);font-size:.85rem}
"""


def _size(n: object) -> str:
    try:
        return f"{int(n) / (1024 * 1024):.1f} MB"  # type: ignore[call-overload]
    except (TypeError, ValueError):
        return "—"


def render_page(info: dict[str, Any], base_url: str) -> str:
    if info.get("available"):
        version = escape(str(info["version"]))
        notes = escape(str(info.get("notes") or "")).strip()
        date = escape(str(info.get("pub_date") or "")[:10])
        release = (
            f'<p><a class="btn" href="{escape(base_url)}/indir">DevKubbe {version} indir (Windows)</a></p>'
            f'<div class="meta"><span>Sürüm {version}</span><span>{_size(info.get("size"))}</span>'
            f"{f'<span>{date}</span>' if date else ''}</div>"
            f"{f'<p class=\"notes\">{notes}</p>' if notes else ''}"
            f'<p class="sub">SHA-256: <code>{escape(str(info.get("sha256") or ""))}</code></p>'
        )
    else:
        release = f'<p class="sub">{escape(str(info.get("reason_tr") or "İndirme şu an kullanılamıyor"))}</p>'
    return f"""<!doctype html>
<html lang="tr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>DevKubbe indir</title>
<meta name="description" content="DevKubbe: tüm web projelerini tek yerden izleyen masaüstü uygulaması. Windows için indir.">
<style>{_CSS}</style>
</head>
<body>
<main>
<h1>DevKubbe</h1>
<p class="sub">Tüm projeler tek kubbe altında: SEO, Google Search Console, içerik, güvenlik, performans ve otomasyon.</p>
<section class="card" aria-labelledby="indir">
<h2 id="indir" style="margin-top:0">Masaüstü uygulaması</h2>
{release}
</section>
<h2>Kurulumdan sonra</h2>
<ol>
<li>DevKubbe'yi aç, sol menüde <b>Sistem → Kurulum</b> sayfasına git.</li>
<li><b>Projeler</b> başlığından bir proje klasörü ekle; proje hemen taranır ve paneller dolar. Sunucu gerekmez.</li>
<li>İstersen Google Search Console, kendi sunucun ve diğer bağlantıları aynı sayfadan tek tek kur.</li>
</ol>
<h2>Windows uyarısı</h2>
<p class="warn">Uygulama henüz ücretli bir kod imzalama sertifikasıyla imzalanmadı. Windows SmartScreen
"Bilgisayarınızı korudu" uyarısı gösterirse <b>Ek bilgi → Yine de çalıştır</b> seç. Uygulama içi güncellemeler ayrıca
imza anahtarıyla doğrulanır; imzası tutmayan paket kurulmaz.</p>
<h2>Gizlilik</h2>
<p>Bu sunucu yalnızca güncelleme dosyalarını dağıtır. Kim indirdiği, hangi sürümü kullandığı ya da adresin ne olduğu
kaydedilmez. Projelerin ve verilerin bu bilgisayarda kalır.</p>
<footer>DevKubbe güncelleme sunucusu</footer>
</main>
</body>
</html>
"""
