# Integrations

Every integration is optional. DevKubbe never shows an unmeasured value as healthy: a service that is not connected
shows "not connected" or "—", never "0" or "OK".

All credentials are stored only through the core's credential store: DPAPI on the desktop, AES-256-GCM with
`PCC_SECRET_KEY` on a server. The API never returns a stored secret, and secrets are redacted from logs.

| Integration | Used for | Access | Page |
|---|---|---|---|
| Google Search Console | Clicks/impressions, URL inspection, index report, sitemaps | Your own OAuth client | [search-console.md](search-console.md) |
| Bing Webmaster, Yandex Webmaster | Traffic, sitemaps, URL submission | API key / OAuth token | [bing-yandex.md](bing-yandex.md) |
| Claude Code, Ollama, other AI CLIs | Fixes, calendar tasks, article drafts, news evaluation, translation | Local CLIs on your PC | [ai-assistants.md](ai-assistants.md) |
| Coolify | Deploy tracking, one-click redeploy | API token: read (+ deploy) | [coolify.md](coolify.md) |
| cPanel, WHM, Plesk, DirectAdmin | Import domains as projects | Read-only API token | [hosting-panels.md](hosting-panels.md) |
| App Store Connect, Google Play | App status, reviews, stats | Read-only API keys | [app-stores.md](app-stores.md) |
| GitHub | Commit/push tracking on a server | Fine-grained read-only token | [github.md](github.md) |
| Site inbox endpoint | Contact/lead form messages from your sites | Bearer token you generate | below |

## Where to configure

- **Indexing & sitemap › Connections:** Google OAuth client and sign-in, Chrome sign-in check, Bing keys, Yandex
  token, engine sync.
- **Settings › Keys and services:** API keys, GitHub read token, local AI (Ollama).
- **System › Setup › Hosting:** Coolify servers and hosting panels.
- **Apps › Accounts:** App Store Connect and Google Play (admin only on a server).
- **Inbox › Connections:** per-site inbox tokens.

## Site inbox (contact forms)

DevKubbe can pull form submissions from your own sites every 10 minutes. Your site exposes a read-only endpoint:

```
GET https://<site>/api/devkubbe/inbox?since=<ISO-8601>&limit=<1..500>
Authorization: Bearer <DEVKUBBE_INBOX_TOKEN>
```

- DevKubbe generates a random 48-character token (**Inbox › Connections › Connect**); you put the same value in the
  site's `DEVKUBBE_INBOX_TOKEN` environment variable. A custom full URL per project is also possible.
- The site must return **404** if the token is missing or shorter than 32 characters (feature hidden), **401** for a
  wrong token (compared in constant time), GET only, `Cache-Control: no-store`, `X-Robots-Tag: noindex`, no CORS.
- Response: `{"version": 1, "site": "...", "items": [...], "has_more": false}`. Each item needs `id` (stable, ≤100
  chars), `kind` (`iletisim` contact · `talep` request/quote · `basvuru` application · `kurban` · `bildirim`
  complaint/report · `diger` other) and `created_at` (ISO-8601 with zone); optional `form`, `name`, `email`, `phone`,
  `subject`, `message`, `page`, `site_status`, `extra` (flat string map, ≤20 keys). Sort by `created_at`, then `id`.
- Never return passport/ID data, payment data, passwords or IP addresses. Test and deleted records are excluded.
- DevKubbe pages with `since` = last `created_at` and skips repeated ids. Read state lives only in DevKubbe; nothing
  is written back to the site. Records removed from the site are not deleted in DevKubbe.

The `kind` values are Turkish by design (stable wire format).

## Not enabled in this release

Some engines are implemented but deliberately switched off and show "Disabled in this version": PageSpeed, Telegram
delivery, PDF reports, dependency scanning, isolated clones, Cloudflare records, AI visibility, real UI testing and
IndexNow (list as of the 0.8.x README; check the app for the current state).
