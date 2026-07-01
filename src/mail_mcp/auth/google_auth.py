"""Google OAuth (installed-app / loopback) flow and token persistence.

Tokens are stored as the JSON produced by ``Credentials.to_json()`` under
tokens/<nickname>.json (0600). We persist and refresh manually because
google-auth-oauthlib does not manage storage itself.
"""

from __future__ import annotations

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow

from ..config import Account
from ..errors import AuthError, ConfigError
from ..storage import Storage

# Read messages/threads/attachments + create drafts. Note: gmail.compose also grants
# send at the API level — send is prevented at the application layer, not by scope.
DEFAULT_SCOPES = [
    "https://www.googleapis.com/auth/gmail.readonly",
    "https://www.googleapis.com/auth/gmail.compose",
]
# Adding Capability.SEND does not require a scope change (compose already covers it);
# MODIFY would add gmail.modify. Kept here for the documented upgrade path.


def _client_secret_path(account: Account, storage: Storage):
    ref = account.options.get("client_secret", "secrets/gmail_client_secret.json")
    path = storage.resolve_secret(ref)
    if not path.exists():
        raise ConfigError(
            f"account {account.nickname!r}: Google client secret not found at {path}. "
            "Download the Desktop-app OAuth client JSON and place it there."
        )
    return path


def scopes_for(account: Account) -> list[str]:
    override = account.options.get("scopes")
    if override:
        return list(override)
    return DEFAULT_SCOPES


def load_credentials(account: Account, storage: Storage) -> Credentials:
    """Load stored credentials, refreshing if expired. Raises AuthError if login needed."""
    data = storage.read_json(storage.token_file(account.nickname))
    if not data:
        raise AuthError(
            f"account {account.nickname!r} not authenticated; "
            f"run `mail-mcp auth {account.nickname}`",
            needs_login=True,
        )
    creds = Credentials.from_authorized_user_info(data, scopes_for(account))
    if creds.valid:
        return creds
    if creds.expired and creds.refresh_token:
        try:
            creds.refresh(Request())
        except Exception as exc:  # noqa: BLE001 - normalize to AuthError
            raise AuthError(
                f"account {account.nickname!r}: token refresh failed ({exc}); "
                f"run `mail-mcp auth {account.nickname}`",
                needs_login=True,
            ) from exc
        storage.write_json(storage.token_file(account.nickname), creds.to_json())
        return creds
    raise AuthError(
        f"account {account.nickname!r}: stored token unusable; "
        f"run `mail-mcp auth {account.nickname}`",
        needs_login=True,
    )


def interactive_login(account: Account, storage: Storage) -> None:
    """Open a browser, run the loopback OAuth flow, and persist the token."""
    storage.ensure_dirs()
    secret = _client_secret_path(account, storage)
    flow = InstalledAppFlow.from_client_secrets_file(str(secret), scopes_for(account))
    # port=0 picks a free loopback port; request offline access for a refresh token.
    creds = flow.run_local_server(port=0, access_type="offline", prompt="consent")
    storage.write_json(storage.token_file(account.nickname), creds.to_json())


def has_valid_token(account: Account, storage: Storage) -> bool:
    data = storage.read_json(storage.token_file(account.nickname))
    if not data:
        return False
    try:
        creds = Credentials.from_authorized_user_info(data, scopes_for(account))
    except (ValueError, KeyError):
        return False
    return bool(creds.valid or (creds.expired and creds.refresh_token) or creds.refresh_token)
