from __future__ import annotations

import ssl
import tempfile
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from threading import Thread
from uuid import uuid4

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID

from app.security.ask_guards import PluginSecurityError, ValidatedTarget
from app.services.sellbird_mcp import SellbirdMCPAdapter
from app.trade_ai.ask.mcp_client import _pinned_post, _PinnedSyncBackend


def _synthetic_approval_context():
    return {"approval_db": object(), "approval_org_id": uuid4(),
            "approval_request_id": uuid4(), "approval_registry_id": uuid4()}


class FakeMCPClient:
    def __init__(self):
        self.calls = []

    def discover_remote_http_tools(self, **_kwargs):
        return [{
            "tool_name": "prospect_search",
            "input_schema": {
                "type": "object",
                "properties": {"query": {"type": "string"}},
                "required": ["query"],
                "additionalProperties": False,
            },
            "output_schema": {
                "type": "object",
                "properties": {"items": {"type": "array"}},
                "required": ["items"],
            },
            "is_read_only": True,
            "requires_confirmation": False,
        }]

    def invoke_remote_http_tool(self, **kwargs):
        self.calls.append(kwargs)
        return {"ok": True, "result": {"items": []}}


def test_sellbird_contract_discovery_and_explicitly_approved_call():
    client = FakeMCPClient()
    adapter = SellbirdMCPAdapter(
        endpoint="https://sellbird.example/mcp",
        instance_slug="tenant-sellbird",
        allowed_tools=["prospect_search"],
        client=client,
    )

    tools = adapter.discover()
    result = adapter.invoke(
        tool_name="prospect_search",
        arguments={"query": "rice importer"},
        approval_confirmed=True,
        **_synthetic_approval_context(),
    )

    assert [tool["tool_name"] for tool in tools] == ["prospect_search"]
    assert result["result"] == {"items": []}
    assert client.calls[0]["allowed_tools"] == ("prospect_search",)
    assert client.calls[0]["is_read_only"] is False
    assert client.calls[0]["requires_confirmation"] is True


def test_sellbird_remote_read_only_hint_does_not_bypass_approval():
    client = FakeMCPClient()
    adapter = SellbirdMCPAdapter(
        endpoint="https://sellbird.example/mcp",
        instance_slug="tenant-sellbird",
        allowed_tools=["prospect_search"],
        client=client,
    )
    adapter.discover()

    try:
        adapter.invoke(tool_name="prospect_search", arguments={"query": "rice importer"})
    except PluginSecurityError as exc:
        assert exc.code == "confirmation_required"
    else:
        raise AssertionError("Remote read-only hint bypassed administrator confirmation")

    assert client.calls == []


def test_mcp_transport_connects_only_to_prevalidated_dns_addresses(monkeypatch):
    addresses = []

    class FakeSocket:
        def setsockopt(self, *_args):
            pass

        def close(self):
            pass

    def fake_create_connection(address, *_args, **_kwargs):
        addresses.append(address)
        return FakeSocket()

    monkeypatch.setattr("httpcore._backends.sync.socket.create_connection", fake_create_connection)
    backend = _PinnedSyncBackend("mcp.example", ["93.184.216.34", "2606:2800:220:1:248:1893:25c8:1946"])
    stream = backend.connect_tcp(b"mcp.example", 443)

    assert addresses == [("93.184.216.34", 443)]
    stream.close()


def test_mcp_transport_rejects_unexpected_connect_host():
    backend = _PinnedSyncBackend("mcp.example", ["93.184.216.34"])

    with pytest.raises(OSError, match="unexpected host"):
        backend.connect_tcp("attacker.example", 443)


def test_pinned_http_transport_keeps_original_host_header():
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            self.rfile.read(int(self.headers.get("Content-Length", "0")))
            self.server.received_host = self.headers.get("Host")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", "11")
            self.end_headers()
            self.wfile.write(b'{"ok":true}')

        def log_message(self, *_args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    port = server.server_address[1]
    target = ValidatedTarget(
        url=f"http://mcp.example:{port}/mcp",
        scheme="http",
        host="mcp.example",
        port=port,
        resolved_ips=("127.0.0.1",),
    )
    try:
        response = _pinned_post(
            target=target,
            json_body={"jsonrpc": "2.0"},
            headers={"Content-Type": "application/json"},
            timeout_seconds=2,
        )
        assert response.json() == {"ok": True}
        assert server.received_host == f"mcp.example:{port}"
    finally:
        server.shutdown()
        thread.join(timeout=2)
        server.server_close()


def test_pinned_https_transport_verifies_certificate_and_sni_for_original_host(monkeypatch):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    subject = issuer = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "mcp.example")])
    now = datetime.now(timezone.utc)
    certificate = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(issuer)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=1))
        .not_valid_after(now + timedelta(days=1))
        .add_extension(x509.SubjectAlternativeName([x509.DNSName("mcp.example")]), critical=False)
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
        .sign(key, hashes.SHA256())
    )

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            self.rfile.read(int(self.headers.get("Content-Length", "0")))
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", "11")
            self.end_headers()
            self.wfile.write(b'{"ok":true}')

        def log_message(self, *_args):
            pass

    seen_sni = []
    server_context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    server_context.minimum_version = ssl.TLSVersion.TLSv1_2
    with tempfile.TemporaryDirectory() as temp_dir:
        certificate_path = Path(temp_dir) / "cert.pem"
        key_path = Path(temp_dir) / "key.pem"
        certificate_path.write_bytes(certificate.public_bytes(serialization.Encoding.PEM))
        key_path.write_bytes(key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.TraditionalOpenSSL,
            serialization.NoEncryption(),
        ))
        server_context.load_cert_chain(certificate_path, key_path)
        server_context.set_servername_callback(lambda _sock, name, _context: seen_sni.append(name))

        client_context = ssl.create_default_context()
        client_context.load_verify_locations(cafile=str(certificate_path))
        monkeypatch.setattr("httpcore._sync.connection.default_ssl_context", lambda: client_context)

        server = HTTPServer(("127.0.0.1", 0), Handler)
        server.socket = server_context.wrap_socket(server.socket, server_side=True)
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        port = server.server_address[1]
        target = ValidatedTarget(
            url=f"https://mcp.example:{port}/mcp",
            scheme="https",
            host="mcp.example",
            port=port,
            resolved_ips=("127.0.0.1",),
        )
        try:
            response = _pinned_post(
                target=target,
                json_body={"jsonrpc": "2.0"},
                headers={"Content-Type": "application/json"},
                timeout_seconds=3,
            )
            assert response.json() == {"ok": True}
            assert seen_sni == ["mcp.example"]
        finally:
            server.shutdown()
            thread.join(timeout=2)
            server.server_close()


def test_sellbird_adapter_rejects_missing_required_input_before_call():
    adapter = SellbirdMCPAdapter(
        endpoint="https://sellbird.example/mcp",
        instance_slug="tenant-sellbird",
        allowed_tools=["prospect_search"],
        client=FakeMCPClient(),
    )
    adapter.discover()
    try:
        adapter.invoke(tool_name="prospect_search", arguments={})
    except PluginSecurityError as exc:
        assert exc.code == "sellbird_invalid_arguments"
    else:
        raise AssertionError("Missing required tool argument was accepted")


def test_sellbird_adapter_rejects_input_values_that_violate_schema():
    client = FakeMCPClient()
    adapter = SellbirdMCPAdapter(
        endpoint="https://sellbird.example/mcp",
        instance_slug="tenant-sellbird",
        allowed_tools=["prospect_search"],
        client=client,
    )
    adapter.discover()

    with pytest.raises(PluginSecurityError) as exc_info:
        adapter.invoke(
            tool_name="prospect_search",
            arguments={"query": 123},
            approval_confirmed=True,
        )

    assert exc_info.value.code == "sellbird_invalid_arguments"
    assert client.calls == []


def test_sellbird_adapter_rejects_missing_required_output():
    client = FakeMCPClient()
    client.invoke_remote_http_tool = lambda **_kwargs: {"ok": True, "result": {"contacts": []}}
    adapter = SellbirdMCPAdapter(
        endpoint="https://sellbird.example/mcp",
        instance_slug="tenant-sellbird",
        allowed_tools=["prospect_search"],
        client=client,
    )
    adapter.discover()
    try:
        adapter.invoke(
            tool_name="prospect_search",
            arguments={"query": "rice"},
            approval_confirmed=True,
            **_synthetic_approval_context(),
        )
    except PluginSecurityError as exc:
        assert exc.code == "sellbird_invalid_output"
    else:
        raise AssertionError("Invalid tool output was accepted")


def test_sellbird_adapter_rejects_output_values_that_violate_schema():
    client = FakeMCPClient()
    client.invoke_remote_http_tool = lambda **_kwargs: {"ok": True, "result": {"items": "not-an-array"}}
    adapter = SellbirdMCPAdapter(
        endpoint="https://sellbird.example/mcp",
        instance_slug="tenant-sellbird",
        allowed_tools=["prospect_search"],
        client=client,
    )
    adapter.discover()

    with pytest.raises(PluginSecurityError) as exc_info:
        adapter.invoke(
            tool_name="prospect_search",
            arguments={"query": "rice"},
            approval_confirmed=True,
            **_synthetic_approval_context(),
        )

    assert exc_info.value.code == "sellbird_invalid_output"
