## What and why

<!-- Short description. Link the issue: Fixes #123 -->

## Checklist

- [ ] `scripts\check.ps1` (or the CI equivalent) passes
- [ ] UI texts added to **both** `locales/tr.ts` and `locales/en/*.ts`; new backend messages added to
      `core/src/pcc/locales/en.json` (`python scripts/extract_core_messages.py`)
- [ ] No migration edited (new behaviour = new numbered migration)
- [ ] For visible changes: a screenshot made with the demo data (`scripts/demo_data.py`)
- [ ] No secrets, personal data or real customer domains in code, tests or screenshots
- [ ] Commits are signed off (`git commit -s`, DCO)
