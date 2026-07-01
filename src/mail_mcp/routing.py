"""Account registry and nickname -> provider resolution.

The tool layer only ever talks to a Router; it never imports concrete providers.
That is what keeps the tool surface provider-agnostic.
"""

from __future__ import annotations

from .config import Account, load_accounts
from .errors import AccountNotFoundError
from .providers.base import MailProvider
from .providers.registry import build_provider
from .storage import Storage


class Router:
    def __init__(self, storage: Storage) -> None:
        self.storage = storage
        self.accounts: dict[str, Account] = load_accounts(storage)
        self._providers: dict[str, MailProvider] = {}

    def get_account(self, nickname: str) -> Account:
        try:
            return self.accounts[nickname]
        except KeyError:
            known = ", ".join(self.accounts) or "(none)"
            raise AccountNotFoundError(
                f"no account named {nickname!r}; configured accounts: {known}"
            ) from None

    def get_provider(self, nickname: str) -> MailProvider:
        if nickname not in self._providers:
            self._providers[nickname] = build_provider(self.get_account(nickname), self.storage)
        return self._providers[nickname]

    def accounts_info(self) -> list[dict]:
        info: list[dict] = []
        for nick, acct in self.accounts.items():
            try:
                authed = self.get_provider(nick).is_authenticated()
            except Exception:  # noqa: BLE001 - status probe must never crash listing
                authed = False
            info.append(
                {
                    "nickname": nick,
                    "email": acct.email,
                    "provider": acct.provider,
                    "capabilities": sorted(c.value for c in acct.capabilities),
                    "authed": authed,
                }
            )
        return info

    def any_account_has(self, capability) -> bool:
        return any(a.has(capability) for a in self.accounts.values())
