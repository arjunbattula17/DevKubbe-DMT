# Bing Webmaster and Yandex Webmaster

Both are configured in **Indexing & sitemap › Connections**. After adding credentials, use **Sync engines**: sitemap
lists, engine index counts and Bing/Yandex daily quotas are read, and sites are matched to projects by domain.

## Bing Webmaster Tools

- Create an API key in Bing Webmaster Tools: **Settings › API access**. Paste it with **Add key**.
- A key belongs to a Bing account and works for every verified site in that account. Sites spread over several
  accounts? Add several keys; DevKubbe remembers which key serves which site.
- Used for: traffic, page and query stats, crawl stats, sitemap (feed) list/submission and URL submission
  (`SubmitUrlBatch`).
- DevKubbe's own daily cap per site and engine: `indexing.engine_daily_limit` (default 20). The same URL is not
  re-submitted within `indexing.rerequest_days` (default 14). Bing's quota responses (ThrottleUser/ThrottleHost) stop
  the batch for the day.

## Yandex Webmaster

> **Not tested against the real Yandex API.** Field names follow the official documentation and an earlier internal
> tool. Reports and fixes are welcome.

- Get an OAuth token from
  `https://oauth.yandex.com/authorize?response_type=token&client_id=<your app's client ID>` (create an app at
  [oauth.yandex.com](https://oauth.yandex.com/) with Webmaster permissions).
- Paste the token, or the whole redirect URL containing `#access_token=…`.
- Uses Yandex Webmaster API v4: hosts and their summary, sitemaps (list/add), recrawl requests and the daily recrawl
  quota.
- Optional: Setup and the Connections summary treat Yandex as not required.

## Notes

- Bing and Yandex do not provide a country breakdown, so the visitor world map uses Google data only.
- Credentials are stored as `bing:<n>` and `yandex` in the encrypted credential store; on a server, re-enter them
  there (desktop DPAPI values cannot be decrypted on the server).
- Submission endpoints are admin-only on a server.
