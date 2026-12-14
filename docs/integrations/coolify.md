# Coolify

DevKubbe can watch your [Coolify](https://coolify.io/) servers: applications, their health and deployments, linked
to projects and to the commits you push. It is a **reader** with exactly one write action: a confirmed redeploy.

## Create a token

In Coolify: **Keys & Tokens › API tokens › Create**.

- Permission **`read`** is required.
- Add **`deploy`** only if you want the **Redeploy** button. Without it Coolify answers 403 to redeploys and
  monitoring keeps working.
- Do not grant `write` or root permissions; DevKubbe never needs them.

## Connect

**System › Setup › Hosting** (or the Coolify section of the same page): add a server with a name, its base URL and the
token. Use one entry per Coolify instance. The token is stored encrypted (`coolify:<name>`) and never returned by the
API.

## What it does

- Full sync every 2 minutes (applications + recent deployments). After a push, or while a deployment is running, the
  affected applications are polled every 15 seconds for 15 minutes.
- Notifications: deployment failed (with the last log lines), deployment finished, application stopped/unhealthy and
  recovered, server unreachable. History found on the first sync is not notified.
- The publish pipeline in **Commit & Push & Deploy** shows LOCAL → COMMIT → PUSH → COOLIFY → LIVE per project, and a
  deploy timeline.
- After a deploy finishes, page checks on the live site can start (within the normal crawl budget).

## Redeploy

The only write call is Coolify's redeploy (`POST /deploy`, Coolify 4.7+; older versions used GET). It is:

- available to **admins only** on a team server,
- behind a confirmation dialog,
- for a single application at a time,
- recorded in the audit log.

DevKubbe does **not** add calls that change Coolify settings or environment variables, stop or delete resources. That
is a design rule, not a missing feature.

## Notes

- Coolify panels are often reachable only via IP:port; HTTPS is still recommended because the token travels with
  every request.
- On a team server the Coolify token is entered on the server (admin-only credential endpoint).
- Tested against Coolify 4.x as used during development. Other major versions may differ.
