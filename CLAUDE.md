# CLAUDE.md — mail-mcp

Guidance for AI agents working in this repository. See `README.md` for user-facing
install/OAuth steps and `PLAN.md` for the full design rationale and status.

## What this is

A local **stdio MCP server** (Python) that exposes multiple mailboxes — Gmail and
personal Outlook — to any MCP client (Claude Code, Codex, …), routed by a nickname.
Current capabilities: **read-only + create drafts**. It never sends, deletes, or
relabels mail.

## Architecture (where things live)

```
src/mail_mcp/
  server.py         # FastMCP instance + all @mcp.tool defs (thin) + capability gating
  __main__.py       # `python -m mail_mcp` -> server.serve() ; this is what clients launch
  cli.py            # mail-mcp {init,accounts,auth,serve}
  routing.py        # Router: nickname -> provider instance; account status
  config.py         # parse config.toml into Account objects
  capabilities.py   # Capability enum (read/draft/send/modify) + parsing
  models.py         # normalized dataclasses (Message, Thread, ...) with to_dict()
  storage.py        # path resolution + 0600 secure read/write
  attachments.py    # download dir, safe filenames, size guards
  errors.py         # MailMcpError hierarchy
  providers/
    base.py         # MailProvider ABC — the contract (read/draft used, send declared+gated)
    registry.py     # provider-type string -> class (extension point)
    gmail.py graph.py
  auth/
    google_auth.py graph_auth.py
```

Data flow: MCP tool → `Router.get_provider(nickname)` → a `MailProvider` → returns a
`models.py` dataclass → tool calls `.to_dict()`. **The tool layer is provider-agnostic:
it imports no concrete provider and only knows the ABC.**

## Invariants — do not break these

1. **No send path is reachable today.** `send_message`/`send_draft` exist on providers
   but are gated: `server.py` registers the `send_message` tool *only if some account
   grants `Capability.SEND`*, and every tool calls `_require(router, account, cap)`
   first. Never expose a write tool that bypasses `_require`.
2. **Gmail cannot block send by scope** (`gmail.compose` includes send). For Gmail,
   "no send" is app-layer only — never call `drafts.send`/`messages.send` from a
   read/draft code path. Graph is safe by scope (no `Mail.Send`); keep it that way.
3. **Token/secret paths never depend on cwd.** Resolve everything from
   `storage.home_dir()` (`$MAIL_MCP_HOME` or `~/.config/mail-mcp`). Credentials live
   *outside* the repo and are gitignored — never read/write them relative to the project.
4. **Never commit secrets.** `secrets/`, `tokens/`, `config.toml` are gitignored;
   only `config.example.toml` (placeholders) is tracked. Don't add real emails,
   client IDs, tokens, or absolute user paths to tracked files.
5. **Keep the tool surface normalized.** New provider behavior returns `models.py`
   types; don't leak provider-specific dicts into tool return values.

## Extension points

- **New mailbox, existing provider type** → pure config: add `[accounts.<nick>]` to
  `config.toml` + run `mail-mcp auth <nick>`. No code change.
- **New provider type** (e.g. IMAP) → implement `MailProvider` in `providers/`,
  register it in `providers/registry.py`. `server.py`/`routing.py`/tools stay unchanged.
- **Enable sending later** → add `"send"` to an account's `capabilities`. For Graph
  also add the `Mail.Send` scope and re-auth; Gmail needs no scope change.

## Dev workflow

```bash
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python -e ".[dev]"
.venv/bin/pytest        # unit tests — offline, mock APIs, no network/credentials
.venv/bin/ruff check .
.venv/bin/mypy src
```

Requires Python ≥ 3.11 (uses `tomllib`; tool schemas evaluate `X | None` hints at
runtime). Tests must stay offline — mock provider API calls; never hit a real mailbox
or require tokens in CI.

## Conventions

- `from __future__ import annotations` at the top of every module.
- Dataclasses expose `to_dict()`; the summary/message dicts use `"from"` as the key
  (the field is named `sender` to avoid the Python keyword).
- Raise the typed errors in `errors.py`; `AuthError(needs_login=True)` signals the fix
  is `mail-mcp auth <nickname>`.
- MCP tool functions need real type hints + a docstring (FastMCP builds the schema
  from them).
