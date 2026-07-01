"""Provider-type registry.

Adding a brand-new mailbox type (e.g. generic IMAP, another Graph tenant) means
implementing MailProvider and registering it here — nothing in server.py, routing.py,
or the tool surface changes.
"""

from __future__ import annotations

from ..config import Account
from ..errors import ConfigError
from ..storage import Storage
from .base import MailProvider


def build_provider(account: Account, storage: Storage) -> MailProvider:
    """Instantiate the provider for an account. Imports are local to keep optional
    provider dependencies from being required unless that provider is used."""
    ptype = account.provider.lower()
    if ptype == "gmail":
        from .gmail import GmailProvider

        return GmailProvider(account, storage)
    if ptype == "graph":
        from .graph import GraphProvider

        return GraphProvider(account, storage)
    raise ConfigError(
        f"account {account.nickname!r}: unknown provider {account.provider!r} "
        "(supported: gmail, graph)"
    )
