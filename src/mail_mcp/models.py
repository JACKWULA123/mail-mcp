"""Provider-agnostic data models.

Providers return these; the MCP tool layer converts them to plain dicts via
``to_dict()``. Keeping this normalized shape is what lets the tool surface stay
identical across Gmail, Graph, and any future provider.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class AttachmentMeta:
    attachment_id: str
    filename: str
    mime_type: str
    size_bytes: int

    def to_dict(self) -> dict:
        return {
            "attachment_id": self.attachment_id,
            "filename": self.filename,
            "mime_type": self.mime_type,
            "size_bytes": self.size_bytes,
        }


@dataclass
class MessageSummary:
    id: str
    thread_id: str
    sender: str
    to: list[str]
    subject: str
    snippet: str
    date: str
    has_attachments: bool
    unread: bool

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "thread_id": self.thread_id,
            "from": self.sender,
            "to": self.to,
            "subject": self.subject,
            "snippet": self.snippet,
            "date": self.date,
            "has_attachments": self.has_attachments,
            "unread": self.unread,
        }


@dataclass
class Message:
    id: str
    thread_id: str
    sender: str
    to: list[str]
    cc: list[str]
    subject: str
    date: str
    body_text: str | None
    body_html: str | None
    attachments: list[AttachmentMeta] = field(default_factory=list)
    unread: bool = False

    def to_dict(self, fmt: str = "text") -> dict:
        d: dict = {
            "id": self.id,
            "thread_id": self.thread_id,
            "from": self.sender,
            "to": self.to,
            "cc": self.cc,
            "subject": self.subject,
            "date": self.date,
            "unread": self.unread,
            "attachments": [a.to_dict() for a in self.attachments],
        }
        if fmt in ("text", "full"):
            d["body_text"] = self.body_text
        if fmt in ("html", "full"):
            d["body_html"] = self.body_html
        return d


@dataclass
class Thread:
    thread_id: str
    messages: list[Message]

    def to_dict(self, fmt: str = "text") -> dict:
        return {
            "thread_id": self.thread_id,
            "messages": [m.to_dict(fmt) for m in self.messages],
        }


@dataclass
class DownloadResult:
    path: str
    filename: str
    mime_type: str
    size_bytes: int
    base64: str | None = None

    def to_dict(self) -> dict:
        d = {
            "path": self.path,
            "filename": self.filename,
            "mime_type": self.mime_type,
            "size_bytes": self.size_bytes,
        }
        if self.base64 is not None:
            d["base64"] = self.base64
        return d


@dataclass
class DraftResult:
    draft_id: str
    message_id: str | None = None
    web_link: str | None = None

    def to_dict(self) -> dict:
        return {
            "draft_id": self.draft_id,
            "message_id": self.message_id,
            "web_link": self.web_link,
        }


@dataclass
class LocalAttachment:
    """A local file to attach to a draft."""

    path: str
