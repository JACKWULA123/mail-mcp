"""Microsoft Graph auth for personal accounts via MSAL PublicClientApplication.

The MSAL SerializableTokenCache is persisted to tokens/<nickname>.json (0600). We do
NOT request Mail.Send, so sending is impossible at the token level regardless of the
application layer — this is the cleaner half of the send-safety story.
"""

from __future__ import annotations

import msal

from ..config import Account
from ..errors import AuthError, ConfigError
from ..storage import Storage

# Read mail/attachments + create/update drafts. Mail.Send is deliberately absent.
DEFAULT_SCOPES = ["Mail.Read", "Mail.ReadWrite"]
# offline_access / openid / profile are reserved scopes MSAL adds automatically.
DEFAULT_AUTHORITY = "https://login.microsoftonline.com/consumers"


def scopes_for(account: Account) -> list[str]:
    override = account.options.get("scopes")
    return list(override) if override else DEFAULT_SCOPES


def _client_id(account: Account, storage: Storage) -> tuple[str, str]:
    """Return (client_id, authority) from config, allowing a secrets file reference."""
    client_id = account.options.get("client_id")
    authority = account.options.get("authority", DEFAULT_AUTHORITY)
    ref = account.options.get("app_file")
    if ref and not client_id:
        data = storage.read_json(storage.resolve_secret(ref)) or {}
        client_id = data.get("client_id")
        authority = data.get("authority", authority)
    if not client_id:
        raise ConfigError(
            f"account {account.nickname!r}: missing 'client_id' (or 'app_file') for Graph."
        )
    return client_id, authority


def _load_cache(account: Account, storage: Storage) -> msal.SerializableTokenCache:
    cache = msal.SerializableTokenCache()
    data = storage.read_json(storage.token_file(account.nickname))
    if data and isinstance(data.get("msal_cache"), str):
        cache.deserialize(data["msal_cache"])
    return cache


def _save_cache(account: Account, storage: Storage, cache: msal.SerializableTokenCache) -> None:
    if cache.has_state_changed:
        storage.write_json(
            storage.token_file(account.nickname), {"msal_cache": cache.serialize()}
        )


def _build_app(account: Account, storage: Storage, cache: msal.SerializableTokenCache):
    client_id, authority = _client_id(account, storage)
    return msal.PublicClientApplication(client_id, authority=authority, token_cache=cache)


def acquire_token(account: Account, storage: Storage) -> str:
    """Return a valid access token silently, refreshing via cached refresh token."""
    cache = _load_cache(account, storage)
    app = _build_app(account, storage, cache)
    accounts = app.get_accounts()
    if not accounts:
        raise AuthError(
            f"account {account.nickname!r} not authenticated; "
            f"run `mail-mcp auth {account.nickname}`",
            needs_login=True,
        )
    result = app.acquire_token_silent(scopes_for(account), account=accounts[0])
    _save_cache(account, storage, cache)
    if not result or "access_token" not in result:
        raise AuthError(
            f"account {account.nickname!r}: silent token refresh failed; "
            f"run `mail-mcp auth {account.nickname}`",
            needs_login=True,
        )
    return result["access_token"]


def interactive_login(account: Account, storage: Storage) -> None:
    """Open a browser (loopback redirect) and persist the resulting token cache."""
    storage.ensure_dirs()
    cache = _load_cache(account, storage)
    app = _build_app(account, storage, cache)
    result = app.acquire_token_interactive(scopes_for(account))
    _save_cache(account, storage, cache)
    if not result or "access_token" not in result:
        err = (result or {}).get("error_description", "unknown error")
        raise AuthError(f"account {account.nickname!r}: interactive login failed: {err}")


def has_valid_token(account: Account, storage: Storage) -> bool:
    try:
        cache = _load_cache(account, storage)
        app = _build_app(account, storage, cache)
        return bool(app.get_accounts())
    except (ConfigError, ValueError):
        return False
