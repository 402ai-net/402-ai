from __future__ import annotations

import hashlib

import pytest
from fastapi import Request
from pymacaroons import Macaroon


def _request_with_headers(headers: dict[str, str]) -> Request:
    raw_headers = [(k.lower().encode("utf-8"), v.encode("utf-8")) for k, v in headers.items()]
    scope = {
        "type": "http",
        "asgi": {"spec_version": "2.3", "version": "3.0"},
        "http_version": "1.1",
        "method": "GET",
        "scheme": "http",
        "path": "/",
        "raw_path": b"/",
        "query_string": b"",
        "headers": raw_headers,
        "client": ("127.0.0.1", 1),
        "server": ("test", 80),
    }
    return Request(scope)


def test_create_and_verify_l402_macaroon(app_module):
    preimage = bytes.fromhex("11" * 32)
    payment_hash = hashlib.sha256(preimage).hexdigest()
    macaroon_b64 = app_module._create_l402_macaroon(payment_hash, 42, account_id="acc123")
    parsed_hash, amount, account_id = app_module._verify_l402_macaroon(macaroon_b64)
    assert parsed_hash == payment_hash
    assert amount == 42
    assert account_id == "acc123"


def test_parse_l402_authorization_valid(app_module):
    macaroon = "abc123"
    preimage = "ff" * 32
    parsed = app_module._parse_l402_authorization(f"L402 {macaroon}:{preimage}")
    assert parsed == (macaroon, preimage)


@pytest.mark.parametrize(
    "auth_header",
    [
        "Bearer token",
        "L402 missing_colon",
        "L402 :",
    ],
)
def test_parse_l402_authorization_invalid(app_module, auth_header: str):
    with pytest.raises(ValueError):
        app_module._parse_l402_authorization(auth_header)


def test_hash_from_preimage_validation(app_module):
    preimage = "aa" * 32
    got = app_module._hash_from_preimage(preimage)
    assert got == hashlib.sha256(bytes.fromhex(preimage)).hexdigest()

    with pytest.raises(ValueError):
        app_module._hash_from_preimage("not-hex")

    with pytest.raises(ValueError):
        app_module._hash_from_preimage("aa")


def test_resolve_token_priority_x_token_over_bearer(app_module):
    req = _request_with_headers({"X-Token": "abl_token1", "Authorization": "Bearer abl_token2"})
    assert app_module._resolve_token(req) == "abl_token1"


def test_resolve_token_accepts_bearer_abl_prefix(app_module):
    req = _request_with_headers({"Authorization": "Bearer abl_token3"})
    assert app_module._resolve_token(req) == "abl_token3"


def test_verify_macaroon_rejects_duplicate_caveats(app_module):
    m = Macaroon(location="402ai", identifier="id", key=app_module.L402_ROOT_KEY)
    m.add_first_party_caveat("payment_hash=aa")
    m.add_first_party_caveat("payment_hash=bb")
    m.add_first_party_caveat("amount_sats=1")
    with pytest.raises(ValueError):
        app_module._verify_l402_macaroon(m.serialize())
