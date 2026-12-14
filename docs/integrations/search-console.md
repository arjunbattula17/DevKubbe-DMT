# Google Search Console

DevKubbe reads Search Console through the official API with **your own Google OAuth client**. No shared DevKubbe
client is distributed: every installation (or server) brings its own Google Cloud project, so quotas, consent and
revocation stay under your control.

## What it does

- Search Analytics (clicks, impressions, CTR, position; page/query/country/device breakdowns).
- URL Inspection, automatically up to `indexing.inspect_daily_limit` (default 1500) per property per day, refreshing
  results older than `indexing.inspect_refresh_days` (default 7).
- Sitemap list and sitemap submission.
- Property list, matched to projects by domain.

## 1. Create an OAuth client

1. In [Google Cloud Console](https://console.cloud.google.com/) create (or pick) a project.
2. **APIs & Services › Library:** enable **Google Search Console API**.
3. **OAuth consent screen:** user type *External* (or *Internal* for Workspace), add yourself as a test user while
   testing.
4. **Credentials › Create credentials › OAuth client ID › Application type: Desktop app.** Download the JSON. It
   must contain an `installed` block; service-account files and "Web application" clients are rejected.
5. **Publish the consent screen to "In production".** In "Testing" status Google expires refresh tokens after 7 days
   and you would have to sign in again every week.

## 2. Connect in DevKubbe

**Indexing & sitemap › Connections › Google (Search Console):**

1. Paste the `client_secret.json` contents ("Paste the client file manually").
2. **Sign in to Google.** Your browser opens Google's consent page; the code comes back to a temporary
   `127.0.0.1:<random port>` listener (PKCE, 5 minute timeout).
3. The token (including refresh token) is stored encrypted and renewed automatically.

Requested scopes: `https://www.googleapis.com/auth/webmasters`, `openid`, `email`. The `webmasters` scope is
Google's read **and** write scope for Search Console; DevKubbe needs the write part only to **submit sitemaps**. It
does not change property settings, users or verification. If you grant read-only access, DevKubbe keeps reading and
shows "Permission is read-only; sign in again to submit sitemaps".

### On a team server

The OAuth client secret and the token stay on the server. Sign-in is performed through the admin's **local agent**:
the agent opens the browser on the admin's PC and only relays the authorization code from its loopback listener; the
server exchanges the code with the client secret and PKCE verifier, which never leave the server. The desktop app must
be open and connected as an agent, otherwise sign-in is refused with an explanatory error.

## 3. Map properties to projects

Use **Sync engines** on the same tab. Properties are matched to projects by domain; you can also set the GSC property
explicitly in the project form (`sc-domain:example.com` or `https://www.example.com/`). Setup's Search Console section
shows how many properties are matched.

## Chrome-based features (experimental, off by default)

Google offers no API for some Search Console actions. DevKubbe can perform them in a Chrome profile where you are
signed in to Google:

- reading the **Page indexing** report and example URLs per reason (daily),
- pressing **Request indexing** for selected URLs (account-wide quota of roughly 11 per day, shared with anything else
  you do manually; `indexing.google_daily_limit`),
- pressing **Validate fix**, once, after your explicit confirmation.

These run only when **Settings › General › Experimental features › Use Search Console and Play Console automatically
via Chrome** (`experimental.chrome_automation`) is on. Turning it on asks for confirmation: automating Google's UI may
be considered a violation of Google's terms of service and your account could be restricted. You are responsible.

Details:

- DevKubbe uses a dedicated Chrome profile over the DevTools protocol (default port 9333,
  `indexing.chrome_port`; profile folder `indexing.chrome_profile_dir`). Sign in once with **Open Chrome (to sign in
  once)**, then **Check sign-in**.
- Apart from the two buttons above it only navigates and reads; it never fills forms or changes settings.
- On a server, these jobs run on an agent with the `chrome-gsc` capability, which only an admin can grant.
- Indexing submissions can require manual approval per batch (`indexing.auto_approve`, default off).

## Troubleshooting

| Symptom | Fix |
|---|---|
| "This is a service account file" | Create a *Desktop app* OAuth client instead. |
| Signed out after a week | Consent screen is in "Testing"; publish it to production and sign in again. |
| Search Console permission missing | You unticked the Search Console scope on the consent page; sign in again. |
| Quota errors (429) | DevKubbe backs off automatically; reduce `indexing.inspect_daily_limit`. |
| Chrome jobs never run | Experimental flag off, Chrome not signed in, or (server) no online agent with `chrome-gsc`. |

The Chrome integration is verified against the Search Console UI as it looked during development; Google can change
its UI at any time and break reading. Unrecognised pages are reported as "not read", never as "no problems".
