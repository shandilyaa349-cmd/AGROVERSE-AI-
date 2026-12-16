"""Offline OIDC ID-token validation building block. SSO login remains disabled."""
import secrets

import jwt


def validate_id_token(token: str, *, public_key: str, issuer: str, client_id: str, nonce: str) -> tuple[str, str]:
    """Validate against a preconfigured trusted key. The caller owns state and nonce lifecycle."""
    if not issuer or not client_id or not nonce:
        raise ValueError("OIDC configuration and nonce are required.")
    try:
        claims = jwt.decode(token, public_key, algorithms=["RS256"], issuer=issuer, audience=client_id,
                            options={"require": ["iss", "sub", "aud", "exp", "iat", "nonce"]})
    except jwt.PyJWTError as exc:
        raise ValueError("Invalid identity token.") from exc
    subject, token_nonce, audience = claims.get("sub"), claims.get("nonce"), claims.get("aud")
    if not isinstance(subject, str) or not subject or not isinstance(token_nonce, str) or not secrets.compare_digest(
        token_nonce.encode(), nonce.encode()
    ):
        raise ValueError("Invalid identity token.")
    if (isinstance(audience, list) and len(audience) > 1 and claims.get("azp") != client_id) or (
        "azp" in claims and claims["azp"] != client_id
    ):
        raise ValueError("Invalid authorized party.")
    return issuer, subject
