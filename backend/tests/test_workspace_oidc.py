"""Local signed identity-provider fixtures. No network or SSO activation."""
from datetime import UTC, datetime, timedelta

import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from app.services.workspace_oidc import validate_id_token


def test_oidc_fixture_validation():
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    now = datetime.now(UTC)
    claims = {"iss": "https://idp.example", "sub": "synthetic-user", "aud": "workspace-client",
              "iat": now, "exp": now + timedelta(minutes=5), "nonce": "one-time-nonce"}
    public_key = key.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo).decode()
    config = {"public_key": public_key, "issuer": claims["iss"], "client_id": claims["aud"], "nonce": claims["nonce"]}
    def signed(overrides):
        return jwt.encode({**claims, **overrides}, key, algorithm="RS256")
    assert validate_id_token(signed({}), **config) == (claims["iss"], claims["sub"])
    for invalid in ({"iss": "https://other.example"}, {"aud": "other"}, {"nonce": "wrong"},
                    {"exp": now - timedelta(seconds=1)}, {"aud": ["workspace-client", "other"]}):
        with pytest.raises(ValueError):
            validate_id_token(signed(invalid), **config)
    with pytest.raises(ValueError):
        validate_id_token(jwt.encode(claims, "synthetic-hmac-key-for-negative-test-2026", algorithm="HS256"), **config)
