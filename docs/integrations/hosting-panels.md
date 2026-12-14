# Hosting panels: cPanel, WHM, Plesk, DirectAdmin

If your sites live on shared or reseller hosting, DevKubbe can list the domains in your panel so you can add them as
projects with one click. Shared hosting cannot run the DevKubbe server; those sites are connected as **sites to
monitor** only.

> **Help wanted:** the request/response formats were written from the vendors' documentation and are covered by
> mocked tests only. They have **not been tested against real panels**. If you use one of these panels, please try
> it and open an issue with the result (redact your domain names and tokens).

## Supported kinds

| Kind | Default port | Call (GET only) |
|---|---|---|
| cPanel | 2083 | UAPI `DomainInfo/list_domains` |
| WHM (reseller) | 2087 | `listaccts` |
| Plesk | 8443 | REST `/api/v2/domains` |
| DirectAdmin | 2222 | `CMD_API_SHOW_DOMAINS` |

## Connect

**System › Setup › Hosting › add panel:** kind, panel address, user name (where required) and an API token.

- Address: `https://panel.example.com` with an optional port, **no path**. If you omit the port, the default for the
  kind is added.
- HTTPS is mandatory (plain `http` only for `localhost`), the certificate is verified and redirects are not
  followed, so the token is never sent anywhere else.
- Create a token with the least privilege your panel allows (read access to the domain list).
- There is no "edit": to change the address, delete the entry and add it again, so a saved token is never sent to a
  new address.

## Use

The panel's domain list is shown in Setup. **Add to projects and analyse** re-checks the domain against the panel,
creates the project and queues the first crawl.

## Guarantees

- Read-only: DevKubbe never changes panel settings, files, DNS, mail or accounts.
- The token is stored encrypted (`hosting:<name>`); address, kind and user name are stored with the entry.
- On a team server hosting endpoints are **admin-only, including reads**: a reseller list contains other people's
  domains.

## Adding a new panel kind

See [extending.md](../extending.md#hosting-panel-kind).
