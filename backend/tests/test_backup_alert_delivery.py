"""Receive a real, local TLS POST from a disposable backup subprocess."""
import ipaddress
import json
import os
import ssl
import subprocess
import sys
import threading
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

from scripts import backup_turso


def local_tls(tmp_path):
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "isolated backup test")])
    now = datetime.now(timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name)
            .public_key(key.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(now - timedelta(minutes=5)).not_valid_after(now + timedelta(hours=1))
            .add_extension(x509.SubjectAlternativeName([x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]),
                           critical=False)
            .sign(key, hashes.SHA256()))
    pem = serialization.Encoding.PEM
    certificate = tmp_path / "test.pem"
    certificate.write_bytes(cert.public_bytes(pem))
    private = tmp_path / "test.key"
    private.write_bytes(key.private_bytes(pem, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(certificate, private)
    return context, certificate


@pytest.mark.parametrize("status,trust", [(202, True), (307, True), (503, True), (202, False)])
def test_cli_alert_received_in_isolated_tls_service_or_fails_closed(tmp_path, status, trust):
    events = []

    class Receiver(BaseHTTPRequestHandler):
        def do_POST(self):
            events.append((self.path, json.loads(self.rfile.read(int(self.headers["Content-Length"])))))
            self.send_response(status)
            if status == 307:
                self.send_header("Location", "/unexpected")
            self.end_headers()

        def log_message(self, *args):
            pass

    tls, certificate = local_tls(tmp_path)
    with HTTPServer(("127.0.0.1", 0), Receiver) as server:
        server.socket = tls.wrap_socket(server.socket, server_side=True)
        worker = threading.Thread(target=server.serve_forever, args=(0.05,), daemon=True)
        worker.start()
        try:
            env = {"PATH": os.defpath, "TURSO_AUTH_TOKEN": "synthetic-only",
                   "CHAPPIE_BACKUP_ALERT_URL": f"https://127.0.0.1:{server.server_port}/test?ref=opaque"}
            if trust:
                env["SSL_CERT_FILE"] = str(certificate)
            run = subprocess.run([sys.executable, backup_turso.__file__], capture_output=True,
                                 text=True, timeout=12, cwd=tmp_path, env=env)
        finally:
            server.shutdown()
            worker.join(2)
    assert run.returncode == 2 and not run.stdout
    assert "opaque" not in run.stderr and "synthetic-only" not in run.stderr
    assert ("accepted" if status == 202 and trust else "delivery failed") in run.stderr
    assert events == ([("/test?ref=opaque", {"event": "backup_failed", "reason": "configuration"})]
                      if trust else [])


@pytest.mark.parametrize("endpoint", ["http://localhost", "https://a:b@localhost", "https://[", "https://x/\ny"])
def test_reject_unsafe_destinations_without_opening_a_connection(endpoint, monkeypatch):
    attempted = []
    monkeypatch.setattr("http.client.HTTPSConnection", lambda *a, **k: attempted.append(True))
    assert not backup_turso._notify_backup_failure(endpoint, 1)
    assert not attempted


def test_export_failure_notifies_after_rollback_without_disclosing_error(monkeypatch, capsys):
    events = []

    class Client:
        def __init__(self, *args):
            pass

        def transaction(self):
            return self

        def rollback(self):
            events.append("rollback")

        def close(self):
            events.append("close")

    def fail(*args, **kwargs):
        raise ValueError("private backup data")

    monkeypatch.setattr(sys, "argv", ["backup_turso"])
    for key in ("TURSO_DATABASE_URL", "TURSO_AUTH_TOKEN", "BACKUP_ENCRYPTION_KEY", "CHAPPIE_BACKUP_ALERT_URL"):
        monkeypatch.setenv(key, "synthetic-test-only")
    monkeypatch.setattr("storage.hrana_http.HranaHttpClient", Client)
    monkeypatch.setattr(backup_turso, "create_backup_archive", fail)
    monkeypatch.setattr(backup_turso, "_notify_backup_failure", lambda url, code: events.append(code))
    assert backup_turso.main() == 1
    assert events == ["rollback", "close", 1]
    assert "private" not in capsys.readouterr().err
    monkeypatch.setattr(backup_turso, "_run_backup", lambda: 0)
    assert backup_turso.main() == 0
    monkeypatch.delenv("CHAPPIE_BACKUP_ALERT_URL")
    monkeypatch.setattr(backup_turso, "_run_backup", lambda: 1)
    assert backup_turso.main() == 1
    assert events == ["rollback", "close", 1]
