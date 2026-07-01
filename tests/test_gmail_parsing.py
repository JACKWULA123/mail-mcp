import base64

from mail_mcp.providers.gmail import (
    _collect_attachments,
    _collect_body,
    _header,
    _split_addrs,
)


def _b64(s: str) -> str:
    return base64.urlsafe_b64encode(s.encode("utf-8")).decode("ascii")


PAYLOAD = {
    "headers": [
        {"name": "From", "value": "Alice <alice@example.com>"},
        {"name": "To", "value": "me@example.com, bob@example.com"},
        {"name": "Subject", "value": "Hello"},
    ],
    "mimeType": "multipart/mixed",
    "parts": [
        {
            "mimeType": "multipart/alternative",
            "parts": [
                {"mimeType": "text/plain", "body": {"data": _b64("plain body")}},
                {"mimeType": "text/html", "body": {"data": _b64("<p>html body</p>")}},
            ],
        },
        {
            "mimeType": "application/pdf",
            "filename": "report.pdf",
            "body": {"attachmentId": "att-1", "size": 1234},
        },
    ],
}


def test_header_lookup_case_insensitive():
    assert _header(PAYLOAD["headers"], "from") == "Alice <alice@example.com>"
    assert _header(PAYLOAD["headers"], "Missing") == ""


def test_split_addrs():
    assert _split_addrs("a@x.com, b@y.com") == ["a@x.com", "b@y.com"]
    assert _split_addrs("") == []


def test_collect_body_prefers_text_and_html():
    text, html = _collect_body(PAYLOAD)
    assert text == "plain body"
    assert html == "<p>html body</p>"


def test_collect_attachments():
    atts = _collect_attachments(PAYLOAD)
    assert len(atts) == 1
    assert atts[0].attachment_id == "att-1"
    assert atts[0].filename == "report.pdf"
    assert atts[0].mime_type == "application/pdf"
    assert atts[0].size_bytes == 1234
