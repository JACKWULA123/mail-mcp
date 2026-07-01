from mail_mcp.providers.graph import _addr, _addrs, _recipient_objs


def test_addr_with_name():
    assert _addr({"emailAddress": {"name": "Alice", "address": "a@x.com"}}) == "Alice <a@x.com>"


def test_addr_address_only():
    assert _addr({"emailAddress": {"address": "a@x.com"}}) == "a@x.com"


def test_addrs_list():
    recips = [
        {"emailAddress": {"address": "a@x.com"}},
        {"emailAddress": {"name": "Bob", "address": "b@y.com"}},
    ]
    assert _addrs(recips) == ["a@x.com", "Bob <b@y.com>"]
    assert _addrs(None) == []


def test_recipient_objs_roundtrip_shape():
    objs = _recipient_objs(["a@x.com", "b@y.com"])
    assert objs == [
        {"emailAddress": {"address": "a@x.com"}},
        {"emailAddress": {"address": "b@y.com"}},
    ]
