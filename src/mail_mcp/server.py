"""FastMCP server: the tool surface.

Tools are thin — they resolve a provider via the Router, enforce the account's
capability, and normalize results to dicts. Write tools (send/delete/label) are only
registered when at least one account grants that capability, so today only read+draft
tools exist. Turning send on later is a config edit, not a code change here.
"""

from __future__ import annotations

from pathlib import Path

from mcp.server.fastmcp import FastMCP

from .attachments import maybe_base64, write_attachment
from .capabilities import Capability
from .errors import CapabilityError, MailMcpError
from .models import LocalAttachment
from .routing import Router
from .storage import Storage


def _require(router: Router, account: str, cap: Capability) -> None:
    acct = router.get_account(account)
    if not acct.has(cap):
        raise CapabilityError(
            f"account {account!r} does not have the {cap.value!r} capability "
            f"(enabled: {sorted(c.value for c in acct.capabilities)})"
        )


def build_server(storage: Storage | None = None) -> FastMCP:
    storage = storage or Storage()
    router = Router(storage)
    mcp = FastMCP("mail-mcp")

    @mcp.tool()
    def list_accounts() -> list[dict]:
        """List configured mailbox accounts, their provider, capabilities, and auth status."""
        return router.accounts_info()

    @mcp.tool()
    def search_messages(account: str, query: str, limit: int = 20) -> list[dict]:
        """Search a mailbox and return message summaries.

        query uses the account provider's native search syntax: for Gmail accounts use
        Gmail operators (e.g. 'from:alice has:attachment newer_than:7d'); for Outlook
        (Graph) accounts the query is a free-text $search over the mailbox.
        """
        _require(router, account, Capability.READ)
        provider = router.get_provider(account)
        return [m.to_dict() for m in provider.search_messages(query, limit)]

    @mcp.tool()
    def read_message(account: str, message_id: str, format: str = "text") -> dict:
        """Read one message. format is 'text', 'html', or 'full' (both bodies)."""
        _require(router, account, Capability.READ)
        if format not in ("text", "html", "full"):
            raise MailMcpError("format must be one of: text, html, full")
        return router.get_provider(account).read_message(message_id).to_dict(format)

    @mcp.tool()
    def read_thread(account: str, thread_id: str, format: str = "text") -> dict:
        """Read every message in a thread/conversation, in order."""
        _require(router, account, Capability.READ)
        if format not in ("text", "html", "full"):
            raise MailMcpError("format must be one of: text, html, full")
        return router.get_provider(account).read_thread(thread_id).to_dict(format)

    @mcp.tool()
    def list_attachments(account: str, message_id: str) -> list[dict]:
        """List attachments on a message (id, filename, mime_type, size_bytes)."""
        _require(router, account, Capability.READ)
        return [a.to_dict() for a in router.get_provider(account).list_attachments(message_id)]

    @mcp.tool()
    def download_attachment(
        account: str,
        message_id: str,
        attachment_id: str,
        dest_dir: str | None = None,
        include_base64: bool = False,
    ) -> dict:
        """Download an attachment to a local file and return its path + metadata.

        By default files land in the mail-mcp downloads dir. Large files are returned as
        a path only; set include_base64 to also inline small files (<=256KB).
        """
        _require(router, account, Capability.READ)
        data, filename, mime = router.get_provider(account).download_attachment(
            message_id, attachment_id
        )
        directory = Path(dest_dir).expanduser() if dest_dir else storage.downloads_dir
        path = write_attachment(directory, filename, data)
        return {
            "path": str(path),
            "filename": path.name,
            "mime_type": mime,
            "size_bytes": len(data),
            **({"base64": b64} if (b64 := maybe_base64(data, include_base64)) else {}),
        }

    @mcp.tool()
    def create_draft(
        account: str,
        to: list[str],
        subject: str,
        body: str,
        cc: list[str] | None = None,
        bcc: list[str] | None = None,
        reply_to_message_id: str | None = None,
        body_is_html: bool = False,
        attachments: list[str] | None = None,
    ) -> dict:
        """Create a draft in the mailbox (NOT sent). attachments are local file paths."""
        _require(router, account, Capability.DRAFT)
        local = [LocalAttachment(path=p) for p in (attachments or [])]
        result = router.get_provider(account).create_draft(
            to=to,
            subject=subject,
            body=body,
            cc=cc,
            bcc=bcc,
            reply_to_message_id=reply_to_message_id,
            body_is_html=body_is_html,
            attachments=local,
        )
        return result.to_dict()

    # --- gated write tools: registered only if some account opts in ----------
    # No account grants SEND today, so send_message is not registered and never appears
    # in the tool list. This is the extension seam for enabling sending later.
    if router.any_account_has(Capability.SEND):

        @mcp.tool()
        def send_message(
            account: str,
            to: list[str],
            subject: str,
            body: str,
            cc: list[str] | None = None,
            bcc: list[str] | None = None,
            body_is_html: bool = False,
            attachments: list[str] | None = None,
        ) -> dict:
            """Send a message directly. Only available for accounts granted 'send'."""
            _require(router, account, Capability.SEND)
            local = [LocalAttachment(path=p) for p in (attachments or [])]
            return (
                router.get_provider(account)
                .send_message(
                    to=to,
                    subject=subject,
                    body=body,
                    cc=cc,
                    bcc=bcc,
                    body_is_html=body_is_html,
                    attachments=local,
                )
                .to_dict()
            )

    return mcp


def serve() -> None:
    """Entry point for `mail-mcp serve` and `python -m mail_mcp` (stdio transport)."""
    build_server().run()
