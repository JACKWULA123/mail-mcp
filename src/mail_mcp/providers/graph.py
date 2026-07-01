"""Microsoft Graph provider for personal Outlook accounts (httpx + MSAL)."""

from __future__ import annotations

import base64
import mimetypes
from pathlib import Path
from typing import Any

import httpx

from ..auth import graph_auth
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

GRAPH_BASE = "https://graph.microsoft.com/v1.0"
_SUMMARY_SELECT = (
    "id,conversationId,subject,from,toRecipients,bodyPreview,receivedDateTime,"
    "hasAttachments,isRead"
)
_FULL_SELECT = (
    "id,conversationId,subject,from,toRecipients,ccRecipients,receivedDateTime,"
    "hasAttachments,isRead,body"
)


def _addr(recipient: dict) -> str:
    ea = recipient.get("emailAddress", {}) if recipient else {}
    name, address = ea.get("name"), ea.get("address", "")
    return f"{name} <{address}>" if name and address else (address or name or "")


def _addrs(recipients: list[dict] | None) -> list[str]:
    return [_addr(r) for r in (recipients or [])]


def _recipient_objs(addresses: list[str]) -> list[dict]:
    return [{"emailAddress": {"address": a}} for a in addresses]


class GraphProvider(MailProvider):
    def __init__(self, account, storage) -> None:
        super().__init__(account, storage)

    # --- auth ----------------------------------------------------------------
    def interactive_login(self) -> str:
        graph_auth.interactive_login(self.account, self.storage)
        return self.email or "(authenticated)"

    def is_authenticated(self) -> bool:
        return graph_auth.has_valid_token(self.account, self.storage)

    def _headers(self) -> dict[str, str]:
        token = graph_auth.acquire_token(self.account, self.storage)
        return {"Authorization": f"Bearer {token}"}

    def _get(self, path: str, params: dict | None = None) -> dict:
        try:
            resp = httpx.get(
                f"{GRAPH_BASE}{path}", headers=self._headers(), params=params, timeout=30
            )
        except httpx.HTTPError as exc:
            raise ProviderError(f"Graph request error: {exc}") from exc
        if resp.status_code >= 400:
            raise ProviderError(f"Graph GET {path} -> {resp.status_code}: {resp.text[:300]}")
        return resp.json()

    def _get_bytes(self, path: str) -> bytes:
        try:
            resp = httpx.get(f"{GRAPH_BASE}{path}", headers=self._headers(), timeout=60)
        except httpx.HTTPError as exc:
            raise ProviderError(f"Graph request error: {exc}") from exc
        if resp.status_code >= 400:
            raise ProviderError(f"Graph GET {path} -> {resp.status_code}: {resp.text[:300]}")
        return resp.content

    def _post(self, path: str, json_body: dict) -> dict:
        try:
            resp = httpx.post(
                f"{GRAPH_BASE}{path}",
                headers={**self._headers(), "Content-Type": "application/json"},
                json=json_body,
                timeout=60,
            )
        except httpx.HTTPError as exc:
            raise ProviderError(f"Graph request error: {exc}") from exc
        if resp.status_code >= 400:
            raise ProviderError(f"Graph POST {path} -> {resp.status_code}: {resp.text[:300]}")
        return resp.json()

    # --- read ----------------------------------------------------------------
    def search_messages(self, query: str, limit: int = 20) -> list[MessageSummary]:
        top = max(1, min(limit, 100))
        params: dict[str, Any] = {"$select": _SUMMARY_SELECT, "$top": top}
        if query and query.strip():
            # $search cannot be combined with $orderby on Graph.
            params["$search"] = f'"{query.strip()}"'
        else:
            params["$orderby"] = "receivedDateTime desc"
        data = self._get("/me/messages", params)
        return [self._to_summary(m) for m in data.get("value", [])]

    def _to_summary(self, m: dict) -> MessageSummary:
        return MessageSummary(
            id=m["id"],
            thread_id=m.get("conversationId", ""),
            sender=_addr(m.get("from", {})),
            to=_addrs(m.get("toRecipients")),
            subject=m.get("subject", ""),
            snippet=m.get("bodyPreview", ""),
            date=m.get("receivedDateTime", ""),
            has_attachments=bool(m.get("hasAttachments")),
            unread=not m.get("isRead", True),
        )

    def _to_message(self, m: dict) -> Message:
        body = m.get("body", {}) or {}
        content_type = (body.get("contentType") or "").lower()
        content = body.get("content")
        text = content if content_type == "text" else None
        html = content if content_type == "html" else None
        attachments = self.list_attachments(m["id"]) if m.get("hasAttachments") else []
        return Message(
            id=m["id"],
            thread_id=m.get("conversationId", ""),
            sender=_addr(m.get("from", {})),
            to=_addrs(m.get("toRecipients")),
            cc=_addrs(m.get("ccRecipients")),
            subject=m.get("subject", ""),
            date=m.get("receivedDateTime", ""),
            body_text=text,
            body_html=html,
            attachments=attachments,
            unread=not m.get("isRead", True),
        )

    def read_message(self, message_id: str) -> Message:
        m = self._get(f"/me/messages/{message_id}", {"$select": _FULL_SELECT})
        return self._to_message(m)

    def read_thread(self, thread_id: str) -> Thread:
        # Graph groups a conversation by conversationId.
        params = {
            "$filter": f"conversationId eq '{thread_id}'",
            "$select": _FULL_SELECT,
            "$orderby": "receivedDateTime",
            "$top": 100,
        }
        data = self._get("/me/messages", params)
        return Thread(
            thread_id=thread_id, messages=[self._to_message(m) for m in data.get("value", [])]
        )

    def list_attachments(self, message_id: str) -> list[AttachmentMeta]:
        data = self._get(
            f"/me/messages/{message_id}/attachments",
            {"$select": "id,name,contentType,size"},
        )
        return [
            AttachmentMeta(
                attachment_id=a["id"],
                filename=a.get("name", "attachment"),
                mime_type=a.get("contentType", "application/octet-stream"),
                size_bytes=int(a.get("size", 0)),
            )
            for a in data.get("value", [])
        ]

    def download_attachment(self, message_id: str, attachment_id: str) -> tuple[bytes, str, str]:
        att = self._get(f"/me/messages/{message_id}/attachments/{attachment_id}")
        filename = att.get("name", "attachment")
        mime = att.get("contentType", "application/octet-stream")
        content_b64 = att.get("contentBytes")
        if content_b64 is not None:
            return base64.b64decode(content_b64), filename, mime
        # Non-file attachment types (item/reference) — fall back to raw $value.
        data = self._get_bytes(f"/me/messages/{message_id}/attachments/{attachment_id}/$value")
        return data, filename, mime

    # --- draft ---------------------------------------------------------------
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
        payload: dict[str, Any] = {
            "subject": subject,
            "body": {"contentType": "HTML" if body_is_html else "Text", "content": body},
            "toRecipients": _recipient_objs(to),
        }
        if cc:
            payload["ccRecipients"] = _recipient_objs(cc)
        if bcc:
            payload["bccRecipients"] = _recipient_objs(bcc)
        att_objs = self._file_attachments(attachments)
        if att_objs:
            payload["attachments"] = att_objs
        # NOTE: reply_to_message_id is accepted for interface parity; threading a draft
        # to an existing conversation uses the /createReply flow, deferred for v1.
        draft = self._post("/me/messages", payload)
        return DraftResult(
            draft_id=draft["id"], message_id=draft["id"], web_link=draft.get("webLink")
        )

    @staticmethod
    def _file_attachments(attachments: list[LocalAttachment] | None) -> list[dict]:
        out: list[dict] = []
        for att in attachments or []:
            raw = Path(att.path).read_bytes()
            ctype, _ = mimetypes.guess_type(att.path)
            out.append(
                {
                    "@odata.type": "#microsoft.graph.fileAttachment",
                    "name": Path(att.path).name,
                    "contentType": ctype or "application/octet-stream",
                    "contentBytes": base64.b64encode(raw).decode("ascii"),
                }
            )
        return out
