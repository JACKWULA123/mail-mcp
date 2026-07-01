"""The common contract every mail provider implements.

Read + draft methods are used today. send/delete/label methods are declared here
so implementations exist ahead of time; they are simply never wired to an MCP tool
until an account grants the corresponding capability (see capabilities.py). This is
the seam that lets write features turn on later without touching the tool layer.
"""

from __future__ import annotations

from abc import ABC, abstractmethod

from ..config import Account
from ..models import (
    AttachmentMeta,
    DraftResult,
    LocalAttachment,
    Message,
    MessageSummary,
    Thread,
)
from ..storage import Storage


class MailProvider(ABC):
    """Provider-agnostic mailbox interface. One instance per configured account."""

    #: Default OAuth scopes for this provider when only read+draft are enabled.
    def __init__(self, account: Account, storage: Storage) -> None:
        self.account = account
        self.storage = storage

    @property
    def nickname(self) -> str:
        return self.account.nickname

    @property
    def email(self) -> str | None:
        return self.account.email

    # --- auth ----------------------------------------------------------------
    @abstractmethod
    def interactive_login(self) -> str:
        """Run the browser OAuth flow and persist a token. Returns the account email.

        Used by ``mail-mcp auth <nickname>``.
        """

    @abstractmethod
    def is_authenticated(self) -> bool:
        """True if a usable (refreshable) token is already stored."""

    # --- read ----------------------------------------------------------------
    @abstractmethod
    def search_messages(self, query: str, limit: int = 20) -> list[MessageSummary]:
        ...

    @abstractmethod
    def read_message(self, message_id: str) -> Message:
        ...

    @abstractmethod
    def read_thread(self, thread_id: str) -> Thread:
        ...

    @abstractmethod
    def list_attachments(self, message_id: str) -> list[AttachmentMeta]:
        ...

    @abstractmethod
    def download_attachment(self, message_id: str, attachment_id: str) -> tuple[bytes, str, str]:
        """Return (raw_bytes, filename, mime_type). Writing to disk is done by the
        tool layer via attachments.write_attachment so all providers share behavior."""

    # --- draft ---------------------------------------------------------------
    @abstractmethod
    def create_draft(
        self,
        to: list[str],
        subject: str,
        body: str,
        cc: list[str] | None = None,
        bcc: list[str] | None = None,
        reply_to_message_id: str | None = None,
        body_is_html: bool = False,
        attachments: list[LocalAttachment] | None = None,
    ) -> DraftResult:
        ...

    # --- write ops (declared now, gated off; safe to leave unimplemented) ----
    def send_message(
        self,
        to: list[str],
        subject: str,
        body: str,
        cc: list[str] | None = None,
        bcc: list[str] | None = None,
        body_is_html: bool = False,
        attachments: list[LocalAttachment] | None = None,
    ) -> DraftResult:
        raise NotImplementedError("send is not enabled for this provider yet")

    def send_draft(self, draft_id: str) -> DraftResult:
        raise NotImplementedError("send is not enabled for this provider yet")
