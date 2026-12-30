"""Verify a private Goose server against pinned SSH and a local TLS ACP fixture."""
from contextlib import redirect_stdout
import hashlib
import http.client
from http.server import BaseHTTPRequestHandler, HTTPServer
import io
import json
import os
from pathlib import Path
import ssl
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

from test_brain_skill import SKILL


class GooseServer(unittest.TestCase):
    def setUp(self):
        src = SKILL / "scripts"
        self.assertTrue((src / "goose_server.py").exists(), "Server-only ACP verification is missing")
        sys.path.insert(0, str(src))
        self.addCleanup(sys.path.pop, 0)
        import goose_server
        self.server = goose_server
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name)
        self.public = self.path / "owner-ssh.pub"
        self.key = "b" * 64
        self.ip = "100.65.2.3"
        self.pin = ":".join(["AA"] * 32)
        self.ssh_pin = "SHA256:" + "A" * 43
        self.peer = dict(Online=True, HostName="ai-brain", TailscaleIPs=[self.ip])
        self.status = json.dumps(dict(BackendState="Running", Peer={"one": self.peer}))

    def test_missing_certificate_stops_before_sending_key(self):
        with patch("http.client.HTTPSConnection") as client:
            client.return_value.sock.getpeercert.return_value = None
            with self.assertRaisesRegex(SystemExit, "certificate"):
                self.server.authenticate(self.ip, self.pin, self.key)
            client.return_value.request.assert_not_called()

    def test_disconnected_or_unrecognized_peer_blocks(self):
        peer = dict(Online=True, HostName="ai-brain", TailscaleIPs=[self.ip])
        for state, item in [("Stopped", peer), ("Running", peer | dict(Online=False)),
                            ("Running", peer | dict(TailscaleIPs=self.ip)),
                            ("Running", peer | dict(TailscaleIPs=[self.ip, self.ip])),
                            ("Running", peer | dict(Expired=True)),
                            ("Running", peer | dict(HostName="other")), ("Running", {})]:
            with self.assertRaises(SystemExit):
                self.server.require_peer({"BackendState": state, "Peer": {"one": item}}, self.ip)
        self.server.require_peer({"BackendState": "Running", "Peer": {"one": peer}}, self.ip)

    def test_pinned_tls_before_key_and_authenticated_acp_before_success(self):
        path = self.path
        cert, key = path / "cert", path / "key"
        subprocess.run(["/usr/bin/openssl","req","-x509","-newkey","ec","-pkeyopt","ec_paramgen_curve:P-256",
                        "-days","1","-nodes","-subj","/CN=localhost","-keyout",key,"-out",cert],
                       check=True, capture_output=True)
        pin = hashlib.sha256(ssl.PEM_cert_to_DER_cert(cert.read_text())).digest().hex(":").upper()
        requests = []

        class Handler(BaseHTTPRequestHandler):
            def handle(self):
                try:
                    super().handle()
                except (BrokenPipeError, ConnectionResetError):
                    # A pin mismatch closes TLS before sending any HTTP bytes.
                    if getattr(self, "raw_requestline", None):
                        raise

            def do_POST(self):
                data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                requests.append((self.path, data["method"]))
                self.send_response(200 if self.headers.get("X-Secret-Key") == "b"*64 else 401)
                self.end_headers()
                self.wfile.write(self.server.reply)

            def log_message(self, *args):
                pass

        with HTTPServer(("127.0.0.1", 0), Handler) as server:
            tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            tls.load_cert_chain(cert, key)
            server.socket = tls.wrap_socket(server.socket, server_side=True)
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                def check(pin, secret):
                    self.server.authenticate("127.0.0.1", pin, secret, port=server.server_port)
                with self.assertRaises(SystemExit):
                    check(self.pin, self.key)
                self.assertFalse(requests)
                server.reply = b'{"status":"ok"}'
                with self.assertRaises(SystemExit):
                    check(pin, self.key)
                result = {"protocolVersion": 1, "agentCapabilities": {"loadSession": True}}
                for version, number in [("2.0", 2), ("1.0", 1), ("2.0", True)]:
                    server.reply = json.dumps(dict(jsonrpc=version, id=number, result=result)).encode()
                    with self.assertRaises(SystemExit):
                        check(pin, self.key)
                server.reply = json.dumps(dict(jsonrpc="2.0", id=1, result=result)).encode()
                with self.assertRaises(SystemExit):
                    check(pin, "c"*64)
                with redirect_stdout(io.StringIO()) as output:
                    check(pin, self.key)
                self.assertNotIn(self.key, output.getvalue())
                self.assertEqual(requests, [("/acp","initialize")]*6)
            finally:
                server.shutdown()
                thread.join(5)

    def verify(self, ip=None, tls=None, pin=None):
        return self.server.verify(ip or self.ip, tls or self.pin, pin or self.ssh_pin, self.public,
                                  password="synthetic-ubuntu")

    def test_only_tailnet_status_and_one_pinned_ssh_run_before_authenticated_acp(self):
        events = []

        def run(command, **kwargs):
            self.assertFalse({"UNRELATED_SECRET", "HCLOUD_TOKEN", "TS_AUTHKEY", "TOGETHER_API_KEY"}
                             & kwargs.get("env", os.environ).keys())
            self.assertNotIn(self.key, repr(command))
            self.assertNotIn("synthetic-ubuntu", repr(command))
            if command[0] == "tailscale":
                self.assertEqual(tuple(command), ("tailscale", "status", "--json"))
                events.append("peer")
                return subprocess.CompletedProcess(command, 0, self.status)
            self.assertEqual(command, [sys.executable, "-IB", str(SKILL / "scripts/mac_ssh.py"),
                                       "--identity-public", str(self.public), self.ip, self.ssh_pin,
                                       "sudo -kS -p '' cat /etc/personal-ai/pairing.env"])
            self.assertEqual(kwargs["input"], b"synthetic-ubuntu\n")
            self.assertTrue(kwargs["capture_output"])
            events.append("ssh")
            return subprocess.CompletedProcess(command, 0, ("GOOSE_SERVER__SECRET_KEY=" + self.key + "\n").encode(), b"")

        def acp(ip, pin, key):
            self.assertEqual((ip, pin, key), (self.ip, self.pin, self.key))
            events.append("ACP")

        with patch.object(sys, "platform", "darwin"), redirect_stdout(io.StringIO()) as output, \
                patch.dict(os.environ, UNRELATED_SECRET="secret", HCLOUD_TOKEN="test", TS_AUTHKEY="test",
                           TOGETHER_API_KEY="test"), patch.object(subprocess, "run", new=run), \
                patch.object(self.server, "authenticate", new=acp), patch("getpass.getpass", side_effect=self.fail):
            self.assertEqual(self.verify(), self.key)
        self.assertEqual(events, ["peer", "ssh", "ACP"])
        self.assertNotIn(self.key, output.getvalue())
        self.assertNotIn("synthetic-ubuntu", output.getvalue())
        self.assertEqual(list(self.path.iterdir()), [])

    def test_invalid_endpoint_or_offline_peer_stops_before_ssh(self):
        offline = json.dumps(dict(BackendState="Running", Peer={"one": self.peer | dict(Online=False)}))
        with patch.object(sys, "platform", "darwin"), patch.object(self.server, "capture", return_value=offline) as status, \
                patch.object(self.server, "private_key", side_effect=self.fail):
            for change in (dict(ip="192.0.2.4"), dict(ip="bad"), dict(tls="bad"), dict(pin="bad")):
                with self.subTest(change=change), self.assertRaises(SystemExit):
                    self.verify(**change)
            status.assert_not_called()
            with self.assertRaisesRegex(SystemExit, "offline"):
                self.verify()

    def test_malformed_ssh_output_or_host_mismatch_cannot_send_an_acp_request(self):
        record = ("GOOSE_SERVER__SECRET_KEY=" + self.key + "\n").encode()
        for rc, stdout, stderr, error in [
                (1, record, b"SSH host key mismatch", "host key mismatch"),
                (1, record, b"untrusted", "SSH or sudo"), (0, record[:-3], b"", "SSH or sudo"),
                (0, record * 2, b"", "SSH or sudo"), (0, b"extra\n" + record, b"", "SSH or sudo")]:
            response = subprocess.CompletedProcess([], rc, stdout, stderr)
            with self.subTest(rc=rc, length=len(stdout)), patch.object(sys, "platform", "darwin"), \
                    patch.object(self.server, "capture", return_value=self.status), \
                    patch.object(subprocess, "run", return_value=response) as ssh, \
                    patch.object(self.server, "authenticate", side_effect=self.fail):
                with self.assertRaisesRegex(SystemExit, error) as failed:
                    self.verify()
                self.assertNotIn("untrusted", str(failed.exception))
                self.assertNotIn(self.key, str(failed.exception))
                self.assertEqual(ssh.call_count, 1)

    def test_recovered_password_cannot_prompt_or_retry_unsafely(self):
        with patch("getpass.getpass", side_effect=self.fail), patch.object(subprocess, "run", side_effect=self.fail):
            for invalid in ("", "one\ntwo", "one\r"):
                with self.assertRaisesRegex(SystemExit, "one password"):
                    self.server.private_key(self.ip, self.ssh_pin, self.public, password=invalid)

    def test_server_verification_never_exposes_protocol_errors_or_returns_unverified_keys(self):
        with patch.object(sys, "platform", "darwin"), patch.object(self.server, "capture", return_value=self.status), \
                patch.object(self.server, "private_key", return_value=self.key):
            for error in (http.client.BadStatusLine(self.key), SystemExit("ACP refused")):
                with patch.object(self.server, "authenticate", side_effect=error), self.assertRaises(SystemExit) as failed:
                    self.verify()
                self.assertNotIn(self.key, str(failed.exception))
