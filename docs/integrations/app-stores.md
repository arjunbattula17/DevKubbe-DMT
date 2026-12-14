# App stores: App Store Connect and Google Play

The **Apps** page shows your mobile apps: store versions and review status, builds, customer reviews, installs and
ratings, crash/ANR rates. Accounts are added in **Apps › Accounts** (admin only on a team server). All access is
read-only.

## App Store Connect

Create a team API key in App Store Connect: **Users and Access › Integrations › App Store Connect API**. A key with
the least role that can read the data you need (e.g. *Sales* + *Customer Support*, or *Developer*) is enough.

You enter:

- **Issuer ID** (UUID) and **Key ID** (10 characters),
- the **`.p8` private key** file contents,
- optionally the **Vendor Number** (for the daily sales summary).

DevKubbe signs short-lived (under 20 minutes) ES256 JWTs in memory and reads: apps, App Store versions and states,
review submissions, builds, customer reviews with responses, daily sales summary (downloads/updates/re-downloads) and
Analytics Reports.

The only call that is not a pure read is `create_analytics_request`: it asks Apple to start generating analytics
reports. It changes nothing in the app or the store listing and only runs when you explicitly start it.

## Google Play

Create a **service account** in Google Cloud, enable the *Google Play Android Developer API* and *Play Developer
Reporting API*, then invite the service account e-mail in Play Console (**Users and permissions**) with view-only
permissions for the apps. Paste the service account JSON in DevKubbe. Optionally add the Cloud Storage **reports
bucket** (`pubsite_prod_…`) for install and store statistics.

DevKubbe reads:

- release tracks (it opens an *edit* session, reads and deletes it; **`commit` is never called**, so nothing in Play
  Console changes),
- reviews (Google returns only the last 7 days; DevKubbe fetches daily and keeps older ones),
- crash and ANR rates from the Reporting API,
- install, rating and store performance CSV reports from the bucket.

The access token comes from the JSON's private key and lives only in memory. A `token_uri` pointing anywhere but
Google is rejected.

Secrets (`.p8`, service account JSON) are stored only in the encrypted credential store; the API returns only
non-secret fields (Issuer ID, Key ID, Vendor Number, service account e-mail, bucket).

## Play Console reading via Chrome (experimental)

Some status shown in the Play Console UI (app status, publishing overview, policy status) has no API. When both the
experimental
switch **Use Search Console and Play Console automatically via Chrome** (`experimental.chrome_automation`) and
`appstore.console_enabled` are on, DevKubbe reads Play Console pages each morning in the same Chrome profile used for
Search Console.

- Only `play.google.com/console` pages are opened; it navigates and reads, never clicks, types or submits.
- Pages it does not recognise are reported as "not read"; "no problems" is shown only when Play Console says so.
- On a team server it runs on an agent with the `chrome-gsc` capability.
- Automating Google's UI may violate Google's terms of service; you turn it on at your own risk. It depends on the
  current Play Console layout and may break without notice.
