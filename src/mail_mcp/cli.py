"""Command-line entry point: `mail-mcp {init,accounts,auth,serve}`."""

from __future__ import annotations

import argparse
import sys

from .errors import MailMcpError
from .routing import Router
from .server import serve
from .storage import Storage

STARTER_CONFIG = """\
# mail-mcp configuration. One [accounts.<nickname>] block per mailbox.
# Secrets referenced here live under this dir's secrets/ folder (never in git).

[accounts.gmail-personal]
provider = "gmail"
email = "you@gmail.com"
capabilities = ["read", "draft"]
client_secret = "secrets/gmail_client_secret.json"

# [accounts.gmail-uni]
# provider = "gmail"
# email = "you@g.ecc.u-tokyo.ac.jp"
# capabilities = ["read", "draft"]
# client_secret = "secrets/gmail_client_secret.json"

# [accounts.outlook]
# provider = "graph"
# email = "you@outlook.com"
# capabilities = ["read", "draft"]
# client_id = "<azure-application-client-id>"
# authority = "https://login.microsoftonline.com/consumers"
"""


def _cmd_init(storage: Storage) -> int:
    storage.ensure_dirs()
    if storage.config_file.exists():
        print(f"config already exists: {storage.config_file}")
    else:
        storage.config_file.write_text(STARTER_CONFIG, encoding="utf-8")
        print(f"wrote starter config: {storage.config_file}")
    print(f"put OAuth client files under: {storage.secrets_dir}")
    print(f"tokens will be stored under:  {storage.tokens_dir}")
    return 0


def _cmd_accounts(storage: Storage) -> int:
    router = Router(storage)
    rows = router.accounts_info()
    if not rows:
        print("no accounts configured")
        return 0
    for r in rows:
        status = "authed" if r["authed"] else "NOT authed"
        caps = ",".join(r["capabilities"])
        print(f"{r['nickname']:20} {r['provider']:6} {r['email'] or '':30} [{caps}] {status}")
    return 0


def _cmd_auth(storage: Storage, nickname: str) -> int:
    router = Router(storage)
    provider = router.get_provider(nickname)
    print(f"starting browser login for {nickname!r} ...")
    email = provider.interactive_login()
    print(f"authenticated {nickname!r} ({email}); token saved to {storage.token_file(nickname)}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="mail-mcp", description="Mail MCP server & tooling")
    sub = parser.add_subparsers(dest="command")
    sub.add_parser("init", help="create the config dir and a starter config.toml")
    sub.add_parser("accounts", help="list configured accounts and auth status")
    p_auth = sub.add_parser("auth", help="run the browser OAuth flow for an account")
    p_auth.add_argument("nickname", help="account nickname from config.toml")
    sub.add_parser("serve", help="run the stdio MCP server (default)")

    args = parser.parse_args(argv)
    storage = Storage()

    try:
        if args.command == "init":
            return _cmd_init(storage)
        if args.command == "accounts":
            return _cmd_accounts(storage)
        if args.command == "auth":
            return _cmd_auth(storage, args.nickname)
        # default / "serve"
        serve()
        return 0
    except MailMcpError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
