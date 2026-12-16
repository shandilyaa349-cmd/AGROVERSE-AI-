"""Browser preflight must permit the ASK idempotency header for trusted origins."""

from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.main import app


def test_ask_idempotency_preflight_and_untrusted_origin():
    client = TestClient(app)
    headers = {"Origin": get_settings().cors_origin_list[0], "Access-Control-Request-Method": "POST",
               "Access-Control-Request-Headers": "authorization,content-type,x-request-id,idempotency-key"}
    response = client.options("/api/ask/conversations/test/messages", headers=headers)
    assert response.status_code == 200
    assert "idempotency-key" in response.headers["access-control-allow-headers"].lower()
    headers["Origin"] = "https://untrusted.example.invalid"
    assert client.options("/api/ask/conversations/test/messages", headers=headers).status_code == 400
