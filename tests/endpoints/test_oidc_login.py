import time
from urllib.parse import parse_qs, urlsplit

from authlib.jose import JsonWebKey, jwt
from flask import Flask
from pytest import fixture

from tests.integration.server import FlaskTestServer
from warehouse14 import OIDCAuthenticator, create_app

CLIENT_ID = "warehouse14-client"


class OIDCProvider:
    """Minimal OIDC provider, which issues signed id tokens for a single user"""

    def __init__(self):
        self.nonce = None
        self.end_session_endpoint = None
        self._key = JsonWebKey.generate_key(
            "RSA", 2048, {"kid": "test-key"}, is_private=True
        )

        app = Flask(__name__)
        app.get("/.well-known/openid-configuration")(self._metadata)
        app.get("/jwks")(self._jwks)
        app.post("/token")(self._token)

        self.server = FlaskTestServer(app, port=FlaskTestServer.get_open_port())
        self.url = self.server.url

    def _metadata(self):
        metadata = {
            "issuer": self.url,
            "authorization_endpoint": f"{self.url}/authorize",
            "token_endpoint": f"{self.url}/token",
            "jwks_uri": f"{self.url}/jwks",
            "id_token_signing_alg_values_supported": ["RS256"],
        }
        if self.end_session_endpoint:
            metadata["end_session_endpoint"] = self.end_session_endpoint
        return metadata

    def _jwks(self):
        return {"keys": [self._key.as_dict(is_private=False)]}

    def _token(self):
        now = int(time.time())
        id_token = jwt.encode(
            {"alg": "RS256", "kid": "test-key"},
            {
                "iss": self.url,
                "sub": "user-1",
                "aud": CLIENT_ID,
                "iat": now,
                "exp": now + 60,
                "nonce": self.nonce,
                "email": "user@example.com",
            },
            self._key,
        )
        return {
            "access_token": "access-token",
            "token_type": "Bearer",
            "id_token": id_token.decode(),
        }


@fixture
def provider():
    provider = OIDCProvider()
    provider.server.start()
    yield provider
    provider.server.shutdown_server()


@fixture
def create_client(db, storage, provider):
    def create(app_config=None, **kwargs):
        auth = OIDCAuthenticator(
            client_id=CLIENT_ID,
            client_secret="secret",
            server_metadata_url=f"{provider.url}/.well-known/openid-configuration",
            **kwargs,
        )
        return create_app(db, storage, auth, app_config=app_config).test_client()

    return create


@fixture
def client(create_client):
    return create_client()


def start_login(client, provider):
    """Open a protected page and return the parameters sent to the provider"""
    res = client.get("/projects")

    assert res.status_code == 302
    assert res.location.startswith(f"{provider.url}/authorize?")
    return {k: v[0] for k, v in parse_qs(urlsplit(res.location).query).items()}


def login(client, provider):
    params = start_login(client, provider)
    provider.nonce = params["nonce"]
    return client.get("/oauth", query_string={"code": "1", "state": params["state"]})


def test_login_redirects_to_requested_page(client, provider, db):
    res = login(client, provider)

    assert res.status_code == 302
    assert res.location == "http://localhost/projects"
    assert client.get("/projects").status_code == 200
    assert db.account_get("user@example.com") is not None


def test_login_rejects_id_token_with_wrong_nonce(client, provider, db):
    params = start_login(client, provider)
    provider.nonce = "nonce-of-another-login"

    client.get("/oauth", query_string={"code": "1", "state": params["state"]})

    assert client.get("/projects").status_code == 302
    assert db.account_get("user@example.com") is None


def test_login_uses_user_id_field(create_client, provider, db):
    client = create_client(
        user_id_field="sub", app_config={"OIDC_USER_ID_FIELD": "email"}
    )

    login(client, provider)

    assert client.get("/projects").status_code == 200
    assert db.account_get("user-1") is not None
    assert db.account_get("user@example.com") is None


def test_login_uses_user_id_field_from_app_config(create_client, provider, db):
    client = create_client(app_config={"OIDC_USER_ID_FIELD": "sub"})

    login(client, provider)

    assert client.get("/projects").status_code == 200
    assert db.account_get("user-1") is not None


def test_login_rejects_id_token_without_user_id_field(create_client, provider):
    client = create_client(user_id_field="preferred_username")

    login(client, provider)

    assert client.get("/projects").status_code == 302


def test_logout_redirects_to_provider(client, provider):
    provider.end_session_endpoint = f"{provider.url}/logout"
    login(client, provider)

    res = client.get("/logout")

    assert res.status_code == 302
    assert (
        res.location == f"{provider.url}/logout?redirect_uri=http%3A%2F%2Flocalhost"
    )
    assert client.get("/projects").status_code == 302


def test_logout_without_end_session_endpoint(client, provider):
    login(client, provider)

    res = client.get("/logout")

    assert res.status_code == 302
    assert res.location == "/"
    assert client.get("/projects").status_code == 302
