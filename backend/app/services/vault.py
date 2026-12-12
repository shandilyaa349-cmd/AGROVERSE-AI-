"""Server-side encrypted Vault service for ASK & Section 7 credentials."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import IntegrationCredential
from app.security.ask_guards import VaultCrypto, VaultCryptoError, mask_secret_ref


def get_vault_crypto() -> VaultCrypto:
    settings = get_settings()
    master = settings.VAULT_MASTER_KEY.strip()
    is_secure_environment = settings.APP_ENV.strip().lower() in {"staging", "production"}
    if is_secure_environment and not master:
        raise VaultCryptoError("VAULT_MASTER_KEY must be configured in staging and production.")
    if is_secure_environment and master == settings.JWT_SECRET_KEY:
        raise VaultCryptoError("VAULT_MASTER_KEY must be different from JWT_SECRET_KEY in staging and production.")
    # Development keeps the existing local workflow when no Vault key exists.
    # If a dedicated key is introduced later, retain the old JWT-derived key
    # only as a development migration reader; all new ciphertext uses the
    # dedicated key, and production never enables this compatibility path.
    if not master:
        master = settings.JWT_SECRET_KEY
        previous_secrets: list[tuple[str, str]] = []
    else:
        previous_secrets = []
        if not is_secure_environment and master != settings.JWT_SECRET_KEY:
            # Existing development ciphertexts used the v1 salt with JWT_SECRET_KEY.
            previous_secrets.append(("v1", settings.JWT_SECRET_KEY))
    return VaultCrypto(master_secret=master, key_version="v1", previous_secrets=previous_secrets)


def store_vault_secret(
    db: Session,
    *,
    organization_id: uuid.UUID,
    name: str,
    secret_value: str,
    domain_scope: Optional[str] = None,
    secret_type: str = "api_key",
    instance_id: Optional[uuid.UUID] = None,
) -> IntegrationCredential:
    crypto = get_vault_crypto()
    ciphertext = crypto.encrypt_secret(
        {
            "value": secret_value,
            "domain_scope": domain_scope or "",
            "secret_type": secret_type,
            "preview": mask_secret_ref(secret_value),
        }
    )
    cred = IntegrationCredential(
        instance_id=instance_id,
        organization_id=organization_id,
        credential_ref_name=name.strip(),
        encrypted_payload=ciphertext,
        key_version=crypto.key_version,
        scopes_json=[f"type:{secret_type}"] + ([f"domain:{domain_scope}"] if domain_scope else []),
    )
    db.add(cred)
    db.flush()
    return cred


def decrypt_vault_secret_value(cred: IntegrationCredential) -> str:
    """Server-only decryption; NEVER pass returned value to API responses or LLM prompts."""
    import json

    crypto = get_vault_crypto()
    raw = crypto.decrypt_secret(cred.encrypted_payload)
    try:
        parsed = json.loads(raw)
        if isinstance(parsed, dict) and "value" in parsed:
            return str(parsed["value"])
    except Exception:
        pass
    return raw


def rotate_vault_credential(db: Session, cred: IntegrationCredential) -> IntegrationCredential:
    crypto = get_vault_crypto()
    cred.encrypted_payload = crypto.rotate_ciphertext(cred.encrypted_payload)
    cred.key_version = crypto.key_version
    cred.rotated_at = datetime.now(timezone.utc)
    db.flush()
    return cred


def serialize_vault_meta(cred: IntegrationCredential) -> dict:
    domain_scope = None
    secret_type = "api_key"
    for s in cred.scopes_json or []:
        if s.startswith("domain:"):
            domain_scope = s.split(":", 1)[1]
        elif s.startswith("type:"):
            secret_type = s.split(":", 1)[1]
    return {
        "id": str(cred.id),
        "name": cred.credential_ref_name,
        "domain_scope": domain_scope,
        "secret_type": secret_type,
        "masked_preview": "***",
        "key_version": cred.key_version,
        "created_at": cred.created_at.isoformat(),
    }
