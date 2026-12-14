# Security policy

## Reporting a vulnerability

Please **do not open a public issue** for security problems. Report them privately through GitHub:
**Security → Report a vulnerability** on <https://github.com/kubilaytinmaz/DevKubbe-DMT>.

Include the affected version, how to reproduce, and the impact you expect. Reports in English or Turkish are welcome.
You will get an acknowledgement within 7 days. Fixes are released as soon as possible and credited in the release
notes unless you prefer otherwise.

## Supported versions

Only the latest released minor version receives security fixes during the 0.x series.

## Scope notes

- The server is designed to run behind an HTTPS reverse proxy; see [docs/security-model.md](docs/security-model.md).
- Experimental Chrome automation (Search Console / Play Console) is off by default and outside the stability
  guarantees.
- Secrets accidentally committed to a fork must be rotated at the provider immediately; removing the commit is not
  enough.
