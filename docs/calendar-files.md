# Project files DevKubbe reads: calendar, radar log, article strategy

Your project repositories can carry small files that DevKubbe reads. It never writes the `.claude/*.json` files
(`MAKALE-STRATEJISI.md` can also be edited inside DevKubbe, after a confirmation). Typically a Claude Code
session working in the repository writes them; you push them, and DevKubbe picks them up (desktop: from the local
working copy; server: from a snapshot of the default branch, so only pushed changes count).

> **Field names are Turkish by design.** These formats were created by a Turkish-speaking team and are already in use
> in many repositories. They are a stable contract, so they are not renamed. Each field is translated below.

| File | Read by | Purpose |
|---|---|---|
| `.claude/takvim.json` | Check Calendar | Dated follow-ups: measurements, checks, deferred work |
| `.claude/gundem-radari.json` | News Radar | Links posts written outside DevKubbe to radar topics |
| `MAKALE-STRATEJISI.md` | News Radar, Have article written | The site's single article strategy |
| `.claude/blog-plani.json` | (not read by DevKubbe 0.9) | Optional planning convention |

All JSON files are UTF-8 without BOM and parsed with size and depth limits.

## `.claude/takvim.json` (calendar, "takvim")

Maximum 512 KB.

```json
{
  "surum": 1,
  "proje": "example-site",
  "isler": [
    {
      "id": "2026-10-14-category-titles",
      "baslik": "Measure CTR after the category title change",
      "aciklama": "Compare GSC clicks for /category/* 28 days before/after.",
      "tur": "olcum",
      "tarih": "2026-11-11",
      "son_tarih": "2026-11-18",
      "durum": "bekliyor",
      "eklendi": "2026-10-14",
      "kapandi": null,
      "sonuc": null,
      "claude": "yok"
    }
  ]
}
```

| Field | Meaning | Values / rules |
|---|---|---|
| `surum` | version | `1` |
| `proje` | project | informational |
| `isler` | items | list |
| `id` | id | **required**, unique in the file; convention `YYYY-MM-DD-short-slug` |
| `baslik` | title | **required** |
| `aciklama` | description | why it waits and how to check it |
| `tur` | type | **required**: `olcum` measurement · `uygulama` implementation · `kontrol` check · `hatirlatma` reminder |
| `tarih` | date | earliest day to start (`YYYY-MM-DD`); **`tarih` or `kosul` required** |
| `son_tarih` | deadline | optional; `tarih`–`son_tarih` is a window ("Today" inside it, "Overdue" after it); must not be before `tarih` |
| `kosul` | condition | free text; items with only a condition are "Conditional" and never notify |
| `bagli` | depends on | list of other ids |
| `durum` | status | `bekliyor` waiting (default) · `yapildi` done · `iptal` cancelled |
| `eklendi` / `kapandi` | added / closed | dates |
| `sonuc` | result | short text when closed |
| `claude` | who executes | `kod` Claude edits repository files · `kontrol` Claude checks the live site with web/browser tools, no file edits · `panel` Claude works in web panels (Search Console, Bing, Coolify…) through your browser MCP server and may click; needs **Settings › General › Experimental features** · `yok` needs a human decision, password or measurement data |
| `istem` | prompt | extra instructions for the Claude session started by **Run task** |
| `kullanici_adimi` | user step | ≤500 chars; one plain sentence telling the human what to do; remove it when done |
| `kod` | legacy | `true` = `claude: "kod"`; `false` only excludes code work |

### How DevKubbe uses it

- Scanned 20 s after start-up, then every 15 minutes. Invalid items are skipped with an error shown on top of the
  page; a completely broken file leaves existing records untouched. Items that disappear from the file are kept
  (marked as no longer in file), never deleted.
- Groups: Overdue, Today, This week, Later, Conditional, Closed. "Today" is the calendar day in the configured time
  zone. One "due" notification per open item per day, and an "upcoming" notification the day before.
- Decisions made in DevKubbe (done, postpone, cancel, reopen, manual items) live only in DevKubbe's database. If the
  file closes an item (`yapildi`/`iptal`), **the file wins**.
- **Panel work is recognised by its wording.** An item marked `yok` or `kontrol` whose title or user step clearly describes
  panel work ("Search Console'da …", "Coolify'da …", "dizine ekle") is treated as `panel`. Decisions, passwords and pushes
  stay with the user. The mode can be changed on the item in DevKubbe.
- **Run automatically** (off by default) starts due Claude items once a day at the time you choose, for all projects.
- **Owner** (tabs "Your tasks", "Claude's tasks", "Measurements"):
  1. `kullanici_adimi` present, or Claude reported that the user must act → **you**;
  2. else mode `kod`/`kontrol` → **Claude**;
  3. else `tur: "olcum"` → **measurement** (nothing for you to do; read when due);
  4. else → **you**.
  A conditional item in mode `yok` is never shown as overdue.
- Mode decision: `claude` field › `kod: true` › choice made in DevKubbe › a guess from the title.

### Run task (Claude)

On a due (overdue/today), open, project-bound item with mode `kod` or `kontrol`, **Run task** opens a Claude Code
session in the project folder (fresh session id, guardrails in
[integrations/ai-assistants.md](integrations/ai-assistants.md); `kontrol` uses the read-only web/browser profile).
"Run all due tasks" opens one session per project, five items per session. Claude ends its last message with result
lines that DevKubbe parses (the file is still not written by DevKubbe):

```
[SONUÇ] 2026-10-14-category-titles: yapıldı — clicks +12% vs. previous 28 days
[SONUÇ] 2026-11-02-sitemap-check: bekliyor — Google has not recrawled yet [SONRAKİ: 2026-11-20]
[PCC-GOREV-BITTI]
```

Verdicts: `yapıldı` done · `bekliyor` still waiting · `kullanıcı` needs the user · `sorun bulundu` problem found ·
`yapılamadı` could not be done. `[SONRAKİ: date]` sets the next attempt. The final `[PCC-GOREV-BITTI]` line lets
DevKubbe close the window and start the next session.

## `.claude/gundem-radari.json` (News Radar post log)

Links a post to a radar topic so the topic shows "Written · draft/live", even if the post was written outside
DevKubbe's **Have article written** flow. Max 256 KB, 2000 entries.

```json
{"surum": 1, "yazilar": [
  {"konu": 36, "yazi": "new-visa-rules-2027", "tur": "yeni", "tarih": "2026-11-16"},
  {"haber": "https://example.gov/news/885", "yazi": "visa-guide", "tur": "guncelleme"}
]}
```

| Field | Meaning |
|---|---|
| `yazilar` | posts |
| `konu` | radar topic number ("Topic #36" on the card) |
| `haber` | any news URL of the topic, if the number is unknown |
| `yazi` | post slug as shown in Blog Center (a path or full URL also works) |
| `tur` | `yeni` new (default) · `guncelleme` update of an existing post |

Other fields (`tarih`, notes) are ignored. Matching is never done by title similarity. Links you remove in DevKubbe
are not re-created by the file.

## `MAKALE-STRATEJISI.md` (article strategy)

One file per project at the repository root. **Have article written** must read it; tone, language and audience come from
it. It is considered complete when it has all 12 level-2 headings, at least 1200 words, and a `Güncellendi:
YYYY-MM-DD` ("Updated:") line in the first 2000 characters. Headings are matched case- and accent-insensitively but
must be these (Turkish) titles:

| Heading | Meaning |
|---|---|
| `## Site ve hedef kitle` | Site and target audience |
| `## Kanıt: tıklama getiren yazılar` | Evidence: posts that earn clicks |
| `## Konu seçimi ve öncelik` | Topic selection and priority (a line mentioning "Gündem Radarı" starts the rule sent to the radar evaluation) |
| `## Anahtar kelime ve arama niyeti` | Keywords and search intent |
| `## Makale yapısı` | Article structure |
| `## Ton ve dil` | Tone and language |
| `## SEO ve GEO kuralları` | SEO and GEO rules |
| `## Doğruluk ve kaynaklar` | Accuracy and sources |
| `## Görsel kuralları` | Image rules |
| `## Teknik biçim` | Technical format |
| `## Yasaklar` | Prohibitions |
| `## Güncelleme kaydı` | Change log |

**News Radar › Article strategies** can write this file (desktop: the project folder; server: through your agent).
The previous version is backed up; DevKubbe does not commit or push it.

## `.claude/blog-plani.json` (convention only)

Some teams keep a machine-readable list of planned posts here, with a `durum` (status) per item such as `bekliyor`
(waiting), `yazildi` (written) or `guncellendi` (updated), plus optional `slug` and date. DevKubbe 0.9 does **not** read
this file; it is documented only so Claude sessions and humans use consistent names.
