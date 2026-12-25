# AI assistants: Claude Code, Ollama and other CLIs

DevKubbe does not ship or proxy any AI model and holds no AI API keys. It starts **command-line tools you installed
and signed in to yourself**, on your own PC, under your own subscription.

## Claude Code (required for AI fixes)

Install and sign in once so that `claude` works in a terminal:

```powershell
npm install -g @anthropic-ai/claude-code
claude          # sign in, then exit
```

Features that use it:

| Feature | Where | Tool profile |
|---|---|---|
| **Fix issue** for findings, GSC indexing reasons and deploy problems | Findings, Indexing, Commit & Push & Deploy | `fix` |
| **Run task** / "Run all due tasks" | Check Calendar ([calendar-files.md](../calendar-files.md)) | `fix` (code) or `check` (live check) |
| **Have article written** (draft only) | News Radar | `check` |
| Growth experiment preparation | Traffic › Growth Experiments | `fix` |
| **Have Claude review** a page | Review Queue | `inspect` |
| Daily news evaluation (one batched call, no tools) | News Radar | none |

Claude always runs in the project's local working copy, in a visible terminal window you can watch and continue. On
a team server these jobs run on the local agent of the person who started them (capability `claude`).

### Guardrails

Three layers apply together, plus a check afterwards:

1. **`--tools`** opens only `Read, Edit, Write, Glob, Grep, Bash` (+ `ToolSearch`, which only searches tool
   definitions). The `check` profile adds `WebFetch`, `WebSearch` and the read-only tools of the browser MCP servers
   `chrome-devtools` / `brave-canli` if you configured one in Claude Code (navigate, snapshot, screenshot,
   console/network listing). The `inspect` profile
   has no `Edit`, `Write` or `Bash` at all.
2. **`--allowedTools` / `--disallowedTools`.** Without asking, Bash may only run read-only Git (`git status`, `git
   diff`, `git log`, `git branch --show-current`) and common build/lint/typecheck/test commands (npm/pnpm/yarn build
   and lint, `tsc`, `ruff check`, `uv run pytest`). In web-reading profiles even build commands are not pre-approved
   (web content is untrusted input). Always **denied**: `git commit/push/reset/checkout/switch/restore/stash/branch/
   rebase/merge/clean/tag`, `rm`, `rd`, `del`, `Remove-Item`.
3. **Permission mode.** Anything not on the allowlist is asked in Claude's own window. `--dangerously-skip-permissions`
   and `bypassPermissions` are never used. Check Calendar sessions use `--permission-mode auto` (Claude's classifier
   decides for unlisted tools; the deny list still applies) and a fresh session id each time.
4. **Before/after comparison.** DevKubbe records `HEAD` and `git status` before and after the run. A commit, branch
   change or deletion is flagged as an error. Revert only touches files that were clean before Claude started, and the
   full patch is saved under `data\claude-runs\<id>.patch` first.

DevKubbe **never commits or pushes**. You review the diff in DevKubbe, then commit and push yourself from
**Commit & Push & Deploy** (which also refuses to commit obvious secret files such as `.env`, `.pem`, `.p8` or
databases). Run time is capped by `claude.fix_timeout_minutes` (default 30).

### Kill switch

**Settings › Claude › Stop all Claude automation** (`claude.automation_kill_switch`) blocks every Claude start from
DevKubbe: fixes, calendar tasks, article drafts, news evaluation and the growth autopilot. Already running windows are
yours to close.

### News evaluation details

The daily News Radar evaluation runs `claude -p` with no tools (`--tools ""`), no MCP servers
(`--strict-mcp-config`), no user hooks (`--setting-sources project`), no session persistence, in an empty working
folder, with the prompt on stdin. Only the returned JSON is read; news text is passed as data, not instructions. The
model is `radar.model` (`haiku` / `sonnet` / `opus`, default `sonnet`).

## Ollama (local models)

Optional. Install [Ollama](https://ollama.com/) and pull the model you want, e.g.:

```powershell
ollama pull qwen3.5:9b
```

Used for:

- **News Radar title translation** (`radar.translate_enabled`, model `radar.translate_model`, default `qwen3.5:9b`):
  foreign headlines are translated right after fetching. Never sent to Claude.
- **AI judgement rules** (`rules.ai.enabled`, default off; `rules.ai.endpoint` default `http://127.0.0.1:11434`,
  `rules.ai.model`). AI-judged rules are informational only until calibrated; they are never used for automation.

Configure in **Settings › Keys and services**. On a server, translation runs on an agent that reports the `ollama`
capability (no grant needed: it only translates text).

## Other AI CLIs

Codex CLI, Gemini CLI, OpenCode, Qwen Code, GitHub Copilot CLI, Amp and Aider (and any CLI you add) can be launched in
DevKubbe's [Terminals](../terminals.md). They are interactive tools there; DevKubbe's automated features (fixes,
calendar, radar) use Claude Code only.

## Language

If the UI language is English, prompts are prefixed with an instruction to write user-facing text in English, while
the machine-read markers (`[SONUÇ]`, verdict words, JSON field names) stay as specified.
