"""Normalized error types raised across providers and surfaced to MCP clients."""

from __future__ import annotations


class MailMcpError(Exception):
    """Base class for all mail-mcp errors."""


class ConfigError(MailMcpError):
    """Configuration file missing, malformed, or referencing missing secrets."""


class AccountNotFoundError(MailMcpError):
    """Requested account nickname is not defined in config."""


class AuthError(MailMcpError):
    """Authentication/authorization failed or no valid token is available.

    ``needs_login`` signals that the fix is running ``mail-mcp auth <nickname>``.
    """

    def __init__(self, message: str, *, needs_login: bool = False) -> None:
        super().__init__(message)
        self.needs_login = needs_login


class CapabilityError(MailMcpError):
    """An operation was requested that the account is not permitted to perform."""


class ProviderError(MailMcpError):
    """Underlying mail provider (Gmail API / Microsoft Graph) returned an error."""
