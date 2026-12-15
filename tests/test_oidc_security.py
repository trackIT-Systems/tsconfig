"""Server mode security review findings (#19): fail closed without OIDC, no crash without DOMAIN,
PKCE with S256, no open redirect after login, asymmetric JWT algorithms only, JWKS refreshed, and
a bounded PKCE store."""

import asyncio
import base64
import hashlib
import importlib
import json

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.auth import middleware as auth_middleware
from app.auth.oidc_config import OIDCConfig, oidc_config
from app.config_loader import config_loader
from app.routers import auth

# app.auth re-exports an `oidc_handler` instance under the module's name
handler_module = importlib.import_module("app.auth.oidc_handler")


@pytest.fixture
def server_mode(monkeypatch):
    monkeypatch.setattr(config_loader, "is_server_mode", lambda: True)


@pytest.fixture
def domain(monkeypatch):
    monkeypatch.setattr(oidc_config, "redirect_uri", "https://example.org/tsconfig/auth/callback")


def test_no_domain_means_not_configured_instead_of_a_crash(server_mode, monkeypatch):
    monkeypatch.delenv("DOMAIN", raising=False)
    config = OIDCConfig()
    assert not config.is_configured()
    assert config.validate() == (False, "DOMAIN environment variable is not set")


def test_server_mode_without_oidc_refuses_requests(server_mode, monkeypatch):
    monkeypatch.setattr(oidc_config, "issuer_url", None)
    app = FastAPI()

    @app.get("/api/secret")
    async def secret():
        return {"secret": True}

    app.add_middleware(auth_middleware.AuthenticationMiddleware)
    response = TestClient(app).get("/api/secret")
    assert response.status_code == 503


def test_pkce_uses_s256():
    verifier, challenge = handler_module.OIDCHandler().generate_pkce_pair()
    expected = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    assert challenge == expected != verifier


@pytest.mark.parametrize(
    ("value", "safe"),
    [
        ("/tsconfig/?project=a&config_group=a/b", True),
        ("https://example.org/tsconfig/?config_group=a/b", True),
        ("https://evil.example/", False),
        ("//evil.example/", False),
        ("/\\evil.example", False),
        ("javascript:alert(1)", False),
        ("https://example.org.evil.example/", False),
        (None, False),
    ],
)
def test_return_to_stays_on_this_site(domain, value, safe):
    assert (auth.safe_return_to(value) is not None) is safe
    if safe:
        assert auth.safe_return_to(value) == value


def test_pkce_store_expires_and_is_bounded(monkeypatch):
    monkeypatch.setattr(auth, "_pkce_store", {})
    now = [1000.0]
    monkeypatch.setattr(auth.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(auth, "PKCE_MAX_ENTRIES", 3)

    auth._store_pkce("old", "v", None)
    now[0] += auth.PKCE_MAX_AGE_S + 1
    assert auth._pop_pkce("old") is None  # expired

    for i in range(5):
        auth._store_pkce(f"s{i}", "v", None)
    assert list(auth._pkce_store) == ["s2", "s3", "s4"]  # oldest dropped
    assert auth._pop_pkce("s4")["code_verifier"] == "v"


def _token(header: dict) -> str:
    def enc(part):
        return base64.urlsafe_b64encode(json.dumps(part).encode()).rstrip(b"=").decode()

    return f"{enc(header)}.{enc({'sub': 'x'})}.sig"


def test_unsigned_and_hmac_tokens_are_rejected(monkeypatch):
    handler = handler_module.OIDCHandler()

    async def jwks(refresh=False):
        return {"keys": []}

    monkeypatch.setattr(handler, "_get_jwks", jwks)
    for alg in ("none", "HS256"):
        with pytest.raises(ValueError):
            asyncio.run(handler.validate_token(_token({"alg": alg, "kid": "k"})))
    assert "HS256" not in handler_module.ALLOWED_JWT_ALGORITHMS


def test_jwks_is_fetched_again_for_an_unknown_key_id_but_not_too_often(monkeypatch):
    handler = handler_module.OIDCHandler()
    fetched = []
    now = [5000.0]
    monkeypatch.setattr(handler_module.time, "monotonic", lambda: now[0])

    async def jwks_uri():
        return "https://example.org/jwks"

    class Client:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

        async def get(self, url, timeout):
            fetched.append(url)

            class R:
                def raise_for_status(self):
                    pass

                def json(self):
                    return {"keys": [{"kid": f"k{len(fetched)}"}]}

            return R()

    monkeypatch.setattr(handler_module.oidc_config, "get_jwks_uri", jwks_uri)
    monkeypatch.setattr(handler_module.httpx, "AsyncClient", Client)

    asyncio.run(handler._get_jwks())
    asyncio.run(handler._get_jwks(refresh=True))  # right after a fetch: not again
    assert len(fetched) == 1
    now[0] += handler_module.JWKS_MIN_REFETCH_S + 1
    asyncio.run(handler._get_jwks(refresh=True))
    assert len(fetched) == 2
    now[0] += handler_module.JWKS_TTL_S + 1
    asyncio.run(handler._get_jwks())  # expired
    assert len(fetched) == 3
