"""Load and validate config.toml into a registry of Account descriptors.

Adding a same-type mailbox is a pure config edit (a new [accounts.<nick>] block);
no code changes. Provider-specific keys live under the account block and are passed
through to the provider verbatim via ``options``.
"""

from __future__ import annotations

import tomllib
from dataclasses import dataclass, field

from .capabilities import Capability, parse_capabilities
from .errors import ConfigError
from .storage import Storage


@dataclass
class Account:
    nickname: str
    provider: str  # provider-type key, resolved via providers.registry
    email: str | None
    capabilities: frozenset[Capability]
    # Provider-specific settings (e.g. client_secret path, client_id, authority, scopes).
    options: dict = field(default_factory=dict)

    def has(self, cap: Capability) -> bool:
        return cap in self.capabilities


def load_accounts(storage: Storage) -> dict[str, Account]:
    """Parse config.toml -> {nickname: Account}. Raises ConfigError on problems."""
    path = storage.config_file
    if not path.exists():
        raise ConfigError(
            f"config not found at {path}. Run `mail-mcp init` to create a starter config."
        )
    try:
        raw = tomllib.loads(path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"invalid TOML in {path}: {exc}") from exc

    accounts_tbl = raw.get("accounts")
    if not isinstance(accounts_tbl, dict) or not accounts_tbl:
        raise ConfigError(f"no [accounts.<nickname>] blocks defined in {path}")

    accounts: dict[str, Account] = {}
    for nickname, block in accounts_tbl.items():
        if not isinstance(block, dict):
            raise ConfigError(f"account {nickname!r} must be a table")
        provider = block.get("provider")
        if not provider:
            raise ConfigError(f"account {nickname!r} is missing required key 'provider'")
        try:
            caps = parse_capabilities(block.get("capabilities"))
        except ValueError as exc:
            raise ConfigError(f"account {nickname!r}: {exc}") from exc
        reserved = {"provider", "email", "capabilities"}
        options = {k: v for k, v in block.items() if k not in reserved}
        accounts[nickname] = Account(
            nickname=nickname,
            provider=str(provider),
            email=block.get("email"),
            capabilities=caps,
            options=options,
        )
    return accounts
