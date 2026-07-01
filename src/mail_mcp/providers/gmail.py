"""Gmail provider (google-api-python-client)."""

from __future__ import annotations

import base64
import mimetypes
from email.message import EmailMessage

from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

from ..auth import google_auth
from ..errors import ProviderError
from ..models import (
    AttachmentMeta,
    DraftResult,
    LocalAttachment,
    Message,
    MessageSummary,
    Thread,
)
from .base import MailProvider

_SUMMARY_HEADERS = ["From", "To", "Subject", "Date"]


def _header(headers: list[dict], name: str) -> str:
    name_l = name.lower()
    for h in headers:
        if h.get("name", "").lower() == name_l:
            return h.get("value", "")
    return ""


def _split_addrs(value: str) -> list[str]:
    return [a.strip() for a in value.split(",") if a.strip()] if value else []


def _decode(data: str | None) -> bytes:
    if not data:
        return b""
    return base64.urlsafe_b64decode(data.encode("ascii"))


def _walk_parts(payload: dict):
    """Yield every part (including the root) depth-first."""
    yield payload
    for part in payload.get("parts", []) or []:
        yield from _walk_parts(part)


def _collect_body(payload: dict) -> tuple[str | None, str | None]:
    text: str | None = None
    html: str | None = None
    for part in _walk_parts(payload):
        mime = part.get("mimeType", "")
        body = part.get("body", {})
        if part.get("filename"):
            continue  # attachment, not body
        if mime == "text/plain" and text is None and body.get("data"):
            text = _decode(body["data"]).decode("utf-8", errors="replace")
        elif mime == "text/html" and html is None and body.get("data"):
            html = _decode(body["data"]).decode("utf-8", errors="replace")
    return text, html


def _collect_attachments(payload: dict) -> list[AttachmentMeta]:
    out: list[AttachmentMeta] = []
    for part in _walk_parts(payload):
        filename = part.get("filename")
        body = part.get("body", {})
        if filename and body.get("attachmentId"):
            out.append(
                AttachmentMeta(
                    attachment_id=body["attachmentId"],
                    filename=filename,
                    mime_type=part.get("mimeType", "application/octet-stream"),
                    size_bytes=int(body.get("size", 0)),
                )
            )
    return out


class GmailProvider(MailProvider):
    def __init__(self, account, storage) -> None:
        super().__init__(account, storage)
        self._svc = None

    # --- auth ----------------------------------------------------------------
    def interactive_login(self) -> str:
        google_auth.interactive_login(self.account, self.storage)
        return self.email or "(authenticated)"

    def is_authenticated(self) -> bool:
        return google_auth.has_valid_token(self.account, self.storage)

    def _service(self):
        if self._svc is None:
            creds = google_auth.load_credentials(self.account, self.storage)
            self._svc = build("gmail", "v1", credentials=creds, cache_discovery=False)
        return self._svc

    def _users(self):
        return self._service().users()

    # --- read ----------------------------------------------------------------
    def search_messages(self, query: str, limit: int = 20) -> list[MessageSummary]:
        try:
            resp = (
                self._users()
                .messages()
                .list(userId="me", q=query or "", maxResults=max(1, min(limit, 100)))
                .execute()
            )
            ids = [m["id"] for m in resp.get("messages", [])]
            out: list[MessageSummary] = []
            for mid in ids:
                msg = (
                    self._users()
                    .messages()
                    .get(
                        userId="me",
                        id=mid,
                        format="metadata",
                        metadataHeaders=_SUMMARY_HEADERS,
                    )
                    .execute()
                )
                payload = msg.get("payload", {})
                headers = payload.get("headers", [])
                labels = msg.get("labelIds", [])
                out.append(
                    MessageSummary(
                        id=msg["id"],
                        thread_id=msg.get("threadId", ""),
                        sender=_header(headers, "From"),
                        to=_split_addrs(_header(headers, "To")),
                        subject=_header(headers, "Subject"),
                        snippet=msg.get("snippet", ""),
                        date=_header(headers, "Date"),
                        has_attachments=bool(_collect_attachments(payload)),
                        unread="UNREAD" in labels,
                    )
                )
            return out
        except HttpError as exc:
            raise ProviderError(f"Gmail search failed: {exc}") from exc

    def _get_full(self, message_id: str) -> dict:
        return (
            self._users().messages().get(userId="me", id=message_id, format="full").execute()
        )

    def _to_message(self, msg: dict) -> Message:
        payload = msg.get("payload", {})
        headers = payload.get("headers", [])
        text, html = _collect_body(payload)
        return Message(
            id=msg["id"],
            thread_id=msg.get("threadId", ""),
            sender=_header(headers, "From"),
            to=_split_addrs(_header(headers, "To")),
            cc=_split_addrs(_header(headers, "Cc")),
            subject=_header(headers, "Subject"),
            date=_header(headers, "Date"),
            body_text=text,
            body_html=html,
            attachments=_collect_attachments(payload),
            unread="UNREAD" in msg.get("labelIds", []),
        )

    def read_message(self, message_id: str) -> Message:
        try:
            return self._to_message(self._get_full(message_id))
        except HttpError as exc:
            raise ProviderError(f"Gmail read_message failed: {exc}") from exc

    def read_thread(self, thread_id: str) -> Thread:
        try:
            thread = (
                self._users().threads().get(userId="me", id=thread_id, format="full").execute()
            )
            messages = [self._to_message(m) for m in thread.get("messages", [])]
            return Thread(thread_id=thread_id, messages=messages)
        except HttpError as exc:
            raise ProviderError(f"Gmail read_thread failed: {exc}") from exc

    def list_attachments(self, message_id: str) -> list[AttachmentMeta]:
        try:
            return _collect_attachments(self._get_full(message_id).get("payload", {}))
        except HttpError as exc:
            raise ProviderError(f"Gmail list_attachments failed: {exc}") from exc

    def download_attachment(self, message_id: str, attachment_id: str) -> tuple[bytes, str, str]:
        try:
            att = (
                self._users()
                .messages()
                .attachments()
                .get(userId="me", messageId=message_id, id=attachment_id)
                .execute()
            )
            data = _decode(att.get("data"))
            # Recover filename/mime from the message payload metadata.
            filename, mime = "attachment", "application/octet-stream"
            for meta in _collect_attachments(self._get_full(message_id).get("payload", {})):
                if meta.attachment_id == attachment_id:
                    filename, mime = meta.filename, meta.mime_type
                    break
            return data, filename, mime
        except HttpError as exc:
            raise ProviderError(f"Gmail download_attachment failed: {exc}") from exc

    # --- draft ---------------------------------------------------------------
    def _build_mime(
        self,
        to: list[str],
        subject: str,
        body: str,
        cc: list[str] | None,
        bcc: list[str] | None,
        body_is_html: bool,
        attachments: list[LocalAttachment] | None,
        reply_headers: dict[str, str] | None,
    ) -> str:
        msg = EmailMessage()
        msg["To"] = ", ".join(to)
        if cc:
            msg["Cc"] = ", ".join(cc)
        if bcc:
            msg["Bcc"] = ", ".join(bcc)
        msg["Subject"] = subject
        for k, v in (reply_headers or {}).items():
            msg[k] = v
        if body_is_html:
            msg.set_content("This message requires an HTML-capable viewer.")
            msg.add_alternative(body, subtype="html")
        else:
            msg.set_content(body)
        for att in attachments or []:
            with open(att.path, "rb") as f:
                data = f.read()
            ctype, _ = mimetypes.guess_type(att.path)
            maintype, _, subtype = (ctype or "application/octet-stream").partition("/")
            filename = att.path.rsplit("/", 1)[-1]
            msg.add_attachment(data, maintype=maintype, subtype=subtype, filename=filename)
        return base64.urlsafe_b64encode(msg.as_bytes()).decode("ascii")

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
        try:
            thread_id = None
            reply_headers = None
            if reply_to_message_id:
                orig = self._get_full(reply_to_message_id)
                thread_id = orig.get("threadId")
                msg_id_hdr = _header(orig.get("payload", {}).get("headers", []), "Message-ID")
                if msg_id_hdr:
                    reply_headers = {"In-Reply-To": msg_id_hdr, "References": msg_id_hdr}
            raw = self._build_mime(
                to, subject, body, cc, bcc, body_is_html, attachments, reply_headers
            )
            message_body: dict = {"raw": raw}
            if thread_id:
                message_body["threadId"] = thread_id
            draft = (
                self._users()
                .drafts()
                .create(userId="me", body={"message": message_body})
                .execute()
            )
            return DraftResult(
                draft_id=draft["id"],
                message_id=draft.get("message", {}).get("id"),
            )
        except HttpError as exc:
            raise ProviderError(f"Gmail create_draft failed: {exc}") from exc

    # --- gated write ops (implemented, but never wired to a tool yet) --------
    def send_draft(self, draft_id: str) -> DraftResult:
        sent = self._users().drafts().send(userId="me", body={"id": draft_id}).execute()
        return DraftResult(draft_id=draft_id, message_id=sent.get("id"))
