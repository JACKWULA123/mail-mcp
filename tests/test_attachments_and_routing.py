import pytest

from mail_mcp.attachments import maybe_base64, safe_filename, unique_path, write_attachment
from mail_mcp.capabilities import Capability
from mail_mcp.errors import AccountNotFoundError
from mail_mcp.routing import Router
from mail_mcp.storage import Storage

CONFIG = """
[accounts.gmail-personal]
provider = "gmail"
email = "me@gmail.com"
capabilities = ["read", "draft"]

[accounts.outlook]
provider = "graph"
email = "me@outlook.com"
client_id = "abc"
"""


def test_safe_filename_strips_paths_and_unsafe_chars():
    assert safe_filename("../../etc/passwd") == "passwd"
    assert safe_filename("my report (v2).pdf") == "my_report_v2_.pdf"
    assert safe_filename("") == "attachment"


def test_unique_path_avoids_collision(tmp_path):
    (tmp_path / "a.txt").write_text("x")
    p = unique_path(tmp_path, "a.txt")
    assert p.name == "a_1.txt"


def test_write_attachment(tmp_path):
    p = write_attachment(tmp_path, "note.txt", b"hello")
    assert p.read_bytes() == b"hello"


def test_maybe_base64_size_guard():
    assert maybe_base64(b"small", include=True) is not None
    assert maybe_base64(b"small", include=False) is None
    assert maybe_base64(b"x" * (300 * 1024), include=True) is None


def _router(tmp_path):
    s = Storage(base=tmp_path)
    s.ensure_dirs()
    s.config_file.write_text(CONFIG)
    return Router(s)


def test_router_resolves_and_lists(tmp_path):
    router = _router(tmp_path)
    # providers build without network; not authenticated yet
    assert router.get_provider("gmail-personal") is not None
    assert router.get_provider("outlook") is not None
    info = {r["nickname"]: r for r in router.accounts_info()}
    assert info["gmail-personal"]["authed"] is False
    assert info["outlook"]["provider"] == "graph"


def test_router_unknown_account(tmp_path):
    router = _router(tmp_path)
    with pytest.raises(AccountNotFoundError):
        router.get_provider("nope")


def test_send_capability_gated_off_by_default(tmp_path):
    router = _router(tmp_path)
    assert router.any_account_has(Capability.SEND) is False
    assert router.any_account_has(Capability.READ) is True
