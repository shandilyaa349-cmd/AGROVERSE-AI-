"""TLS hostname verification for direct PostgreSQL connections."""

from __future__ import annotations

import datetime as dt
import socket
import ssl
import threading

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID
from sqlalchemy.pool import NullPool

from app.core import database


def _write_test_certificates(tmp_path):
    now = dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)
    ca_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    ca_name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "AGROVERSE test CA")])
    ca_cert = (
        x509.CertificateBuilder()
        .subject_name(ca_name)
        .issuer_name(ca_name)
        .public_key(ca_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - dt.timedelta(minutes=1))
        .not_valid_after(now + dt.timedelta(days=1))
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
        .sign(ca_key, hashes.SHA256())
    )

    server_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    server_name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "database.valid.example")])
    server_cert = (
        x509.CertificateBuilder()
        .subject_name(server_name)
        .issuer_name(ca_name)
        .public_key(server_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - dt.timedelta(minutes=1))
        .not_valid_after(now + dt.timedelta(days=1))
        .add_extension(
            x509.SubjectAlternativeName([x509.DNSName("database.valid.example")]),
            critical=False,
        )
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .sign(ca_key, hashes.SHA256())
    )

    ca_path = tmp_path / "test-ca.pem"
    cert_path = tmp_path / "server.pem"
    key_path = tmp_path / "server-key.pem"
    ca_path.write_bytes(ca_cert.public_bytes(serialization.Encoding.PEM))
    cert_path.write_bytes(server_cert.public_bytes(serialization.Encoding.PEM))
    key_path.write_bytes(
        server_key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    return ca_path, cert_path, key_path


def test_direct_postgres_tls_rejects_invalid_hostname(monkeypatch, tmp_path) -> None:
    ca_path, cert_path, key_path = _write_test_certificates(tmp_path)
    client_context = ssl.create_default_context(cafile=str(ca_path))
    captured: dict[str, object] = {}

    def capture_engine(_url: str, **options: object) -> object:
        captured.update(options)
        return object()

    monkeypatch.delenv("AGROVERSE_HYPERDRIVE", raising=False)
    monkeypatch.setattr(database.ssl, "create_default_context", lambda: client_context)
    monkeypatch.setattr(database, "create_engine", capture_engine)

    database._make_engine("postgresql+pg8000://test:test@database.invalid.example/test")
    connect_args = captured["connect_args"]
    assert isinstance(connect_args, dict)
    tls_context = connect_args["ssl_context"]
    assert tls_context.verify_mode == ssl.CERT_REQUIRED
    assert tls_context.check_hostname is True

    server_context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    server_context.load_cert_chain(certfile=str(cert_path), keyfile=str(key_path))
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen(1)
    address = listener.getsockname()

    def serve_tls() -> None:
        try:
            connection, _ = listener.accept()
            try:
                with server_context.wrap_socket(connection, server_side=True):
                    pass
            except ssl.SSLError:
                pass
        finally:
            listener.close()

    server = threading.Thread(target=serve_tls, daemon=True)
    server.start()
    with socket.create_connection(address, timeout=5) as connection:
        with pytest.raises(ssl.SSLCertVerificationError):
            tls_context.wrap_socket(connection, server_hostname="database.invalid.example")
    server.join(timeout=5)
    assert not server.is_alive()


def test_worker_direct_database_uses_verified_tls_without_socket_pool(monkeypatch) -> None:
    captured: dict[str, object] = {}

    def capture_engine(_url: str, **options: object) -> object:
        captured.update(options)
        return object()

    monkeypatch.delenv("AGROVERSE_HYPERDRIVE", raising=False)
    monkeypatch.setenv("AGROVERSE_WORKER_RUNTIME", "1")
    monkeypatch.setattr(database, "create_engine", capture_engine)

    database._make_engine(
        "postgresql+pg8000://admin:test@database.example/neondb", hyperdrive=False
    )

    assert captured["poolclass"] is NullPool
    connect_args = captured["connect_args"]
    assert isinstance(connect_args, dict)
    tls_context = connect_args["ssl_context"]
    assert tls_context.verify_mode == ssl.CERT_REQUIRED
    assert tls_context.check_hostname is True
