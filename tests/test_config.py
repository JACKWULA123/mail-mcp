import pytest

from mail_mcp.capabilities import Capability
from mail_mcp.config import load_accounts
from mail_mcp.errors import ConfigError
from mail_mcp.storage import Storage

CONFIG = """
[accounts.gmail-personal]
provider = "gmail"
email = "me@gmail.com"
capabilities = ["read", "draft"]
client_secret = "secrets/gmail_client_secret.json"

[accounts.outlook]
provider = "graph"
email = "me@outlook.com"
client_id = "abc"
"""


def _storage(tmp_path):
    s = Storage(base=tmp_path)
    s.ensure_dirs()
    return s


def test_load_accounts(tmp_path):
    s = _storage(tmp_path)
    s.config_file.write_text(CONFIG)
    accounts = load_accounts(s)

    assert set(accounts) == {"gmail-personal", "outlook"}
    gp = accounts["gmail-personal"]
    assert gp.provider == "gmail"
    assert gp.has(Capability.READ) and gp.has(Capability.DRAFT)
    assert not gp.has(Capability.SEND)
    assert gp.options["client_secret"] == "secrets/gmail_client_secret.json"

    # capabilities default to read+draft when omitted
    ol = accounts["outlook"]
    assert ol.has(Capability.READ) and ol.has(Capability.DRAFT)
    assert ol.options["client_id"] == "abc"


def test_missing_config(tmp_path):
    s = _storage(tmp_path)
    with pytest.raises(ConfigError):
        load_accounts(s)


def test_missing_provider(tmp_path):
    s = _storage(tmp_path)
    s.config_file.write_text('[accounts.x]\nemail = "a@b.c"\n')
    with pytest.raises(ConfigError):
        load_accounts(s)


def test_bad_capability(tmp_path):
    s = _storage(tmp_path)
    s.config_file.write_text('[accounts.x]\nprovider = "gmail"\ncapabilities = ["bogus"]\n')
    with pytest.raises(ConfigError):
        load_accounts(s)
