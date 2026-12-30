"""Private Desktop pairing against temporary profiles and a local TLS ACP fixture."""
from contextlib import ExitStack, redirect_stdout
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


class Desktop(unittest.TestCase):
    def setUp(self):
        src = SKILL / "scripts"
        self.assertTrue((src / "mac_desktop.py").exists(), "No automatic Desktop pairing or connection check")
        sys.path.insert(0, str(src))
        self.addCleanup(sys.path.pop, 0)
        import mac_desktop
        self.d = mac_desktop
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.profile = Path(folder.name) / "settings.json"
        self.profile.write_text('{"theme":"dark","externalGoosed":{"enabled":false,"url":"","secret":""}}')
        self.key = "b"*64
        self.ip = "100.65.2.3"
        self.pin = ":".join(["AA"]*32)
        self.settings = dict(enabled=True, url="https://100.65.2.3:3284", workingDir="/data/goose",
                             certFingerprint=self.pin, secret=self.key)

    def test_pair_preserves_unrelated_preferences_and_protects_the_key(self):
        before = self.profile.read_bytes()
        self.d.save(self.profile, before, self.settings)
        self.assertEqual(json.loads(self.profile.read_bytes()), {"theme": "dark", "externalGoosed": self.settings})
        self.assertEqual(self.profile.stat().st_mode & 0o777, 0o600)
        self.assertEqual(list(self.profile.parent.iterdir()), [self.profile])
        with self.assertRaises(SystemExit):
            self.d.save(self.profile, before, self.settings)

    def test_other_pairings_and_corrupt_profiles_are_preserved(self):
        for old in [b'not-json', b'[]', b'{"externalGoosed":{"url":"https://existing"}}',
                    b'{"externalGoosed":{"secret":"existing"}}']:
            self.profile.write_bytes(old)
            with self.assertRaises(SystemExit):
                self.d.save(self.profile, old, self.settings)
            self.assertEqual(self.profile.read_bytes(), old)

    def test_wrong_key_directory_pin_or_local_fallback_block_verification(self):
        for change in [dict(enabled=False), dict(url="https://localhost:3284"), dict(workingDir=""),
                       dict(secret="bad"), dict(certFingerprint="wrong")]:
            self.profile.write_text(json.dumps({"externalGoosed": self.settings | change}))
            with self.assertRaises(SystemExit):
                self.d.verify(self.profile, self.ip, self.pin)

    def test_missing_certificate_stops_before_sending_key(self):
        with patch("http.client.HTTPSConnection") as client:
            client.return_value.sock.getpeercert.return_value = None
            with self.assertRaisesRegex(SystemExit, "certificate"):
                self.d.authenticate(self.ip, self.pin, self.key)
            client.return_value.request.assert_not_called()

    def test_unrelated_established_connections_cannot_pass(self):
        records = "p20\ncGoose Helper\nn100.72.0.2:65512->100.65.2.3:3284\n"
        app = "/Applications/Goose.app/Contents/Frameworks/Goose Helper.app/Contents/MacOS/Goose Helper"
        self.assertTrue(self.d.connected(records, self.ip, lambda pid: app))
        self.assertFalse(self.d.connected(records, self.ip, lambda pid: "/usr/bin/curl"))
        self.assertFalse(self.d.connected(records, "100.65.2.30", lambda pid: app))
        self.assertFalse(self.d.connected("", self.ip, lambda pid: app))

    def test_disconnected_or_unrecognized_peer_blocks(self):
        peer = dict(Online=True, HostName="ai-brain", TailscaleIPs=[self.ip])
        for state, item in [("Stopped", peer), ("Running", peer | dict(Online=False)),
                            ("Running", peer | dict(TailscaleIPs=self.ip)),
                            ("Running", peer | dict(TailscaleIPs=[self.ip, self.ip])),
                            ("Running", peer | dict(Expired=True)),
                            ("Running", peer | dict(HostName="other")), ("Running", {})]:
            with self.assertRaises(SystemExit):
                self.d.require_peer({"BackendState": state, "Peer": {"one": item}}, self.ip)
        self.d.require_peer({"BackendState": "Running", "Peer": {"one": peer}}, self.ip)

    def test_pinned_tls_before_key_and_authenticated_acp_before_success(self):
        path = self.profile.parent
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
                    self.d.authenticate("127.0.0.1", pin, secret, port=server.server_port)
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

    def test_private_pairing_never_passes_ambient_secrets_to_ssh(self):
        good = subprocess.CompletedProcess([], 0, ("GOOSE_SERVER__SECRET_KEY=" + self.key + "\n").encode(), b"")
        with patch.dict(os.environ, UNRELATED_SECRET="private", HCLOUD_TOKEN="test", TS_AUTHKEY="test"), \
                patch("sys.stdin.isatty", return_value=True), patch("sys.stdout.isatty", return_value=True), \
                patch("getpass.getpass", return_value="synthetic-ubuntu"), patch("subprocess.run", return_value=good) as ssh:
            self.assertEqual(self.d.private_key(self.ip, "test-pin"), self.key)
            env = ssh.call_args.kwargs.get("env", os.environ)
            self.assertFalse({"UNRELATED_SECRET", "HCLOUD_TOKEN", "TS_AUTHKEY"} & env.keys())

    def test_recovered_password_cannot_prompt_or_retry_unsafely(self):
        rejected = subprocess.CompletedProcess([], 1, b"untrusted command output", b"ignored")
        with patch("getpass.getpass", side_effect=self.fail), patch("subprocess.run", return_value=rejected) as remote:
            for invalid in ("", "one\ntwo", "one\r"):
                with self.assertRaisesRegex(SystemExit, "one password"):
                    self.d.private_key(self.ip, "test-pin", password=invalid)
            self.assertFalse(remote.called)
            with self.assertRaisesRegex(SystemExit, "Private SSH or sudo failed") as failed:
                self.d.private_key(self.ip, "test-pin", password="recovered")
            self.assertNotIn("untrusted", str(failed.exception))
            self.assertNotIn("recovered", str(failed.exception))
            self.assertEqual(remote.call_count, 1)

    def test_automatic_pairing_checks_version_peer_and_profile_before_ssh(self):
        pin = "SHA256:" + "A"*43
        offline = dict(HostName="ai-brain", TailscaleIPs=[self.ip], Online=False)
        for responses in (["other"], ["1.50.1", json.dumps(dict(BackendState="Running", Peer={"one": offline}))]):
            with patch.object(self.d, "PROFILE", self.profile), patch.object(sys, "platform", "darwin"), \
                    patch.object(self.d, "capture", side_effect=responses), patch.object(self.d, "private_key") as read:
                with self.assertRaises(SystemExit):
                    self.d.connect(self.ip, self.pin, pin, password="recovered")
                self.assertFalse(read.called)
                self.assertEqual(json.loads(self.profile.read_bytes())["externalGoosed"]["secret"], "")

    def test_in_process_desktop_check_never_exposes_protocol_errors(self):
        self.d.save(self.profile, self.profile.read_bytes(), self.settings)
        peer = dict(HostName="ai-brain", TailscaleIPs=[self.ip], Online=True)
        status = json.dumps(dict(BackendState="Running", Peer={"one": peer}))
        with patch.object(self.d, "PROFILE", self.profile), patch.object(sys, "platform", "darwin"), \
                patch.object(self.d, "capture", side_effect=["1.50.1", status]), \
                patch.object(self.d, "authenticate", side_effect=http.client.BadStatusLine(self.key)):
            with self.assertRaisesRegex(SystemExit, "Desktop check stopped") as stopped:
                self.d.connect(self.ip, self.pin)
            self.assertNotIn(self.key, str(stopped.exception))

    def test_ssh_mismatch_is_not_a_password_retry(self):
        failed = subprocess.CompletedProcess([], 1, b"", b"SSH host key mismatch. Stop and check the console.")
        with patch("sys.stdin.isatty", return_value=True), patch("sys.stdout.isatty", return_value=True), \
                patch("getpass.getpass", return_value="dummy"), patch("subprocess.run", return_value=failed):
            with self.assertRaisesRegex(SystemExit, "host key mismatch"):
                self.d.private_key(self.ip, "unused")

    def test_saved_settings_alone_are_insufficient(self):
        self.d.save(self.profile, self.profile.read_bytes(), self.settings)
        with patch.object(self.d, "authenticate"), patch.object(self.d, "desktop_socket", return_value=False):
            with self.assertRaises(SystemExit):
                self.d.verify(self.profile, self.ip, self.pin)

    def desktop_fixture(self):
        self.d.save(self.profile, self.profile.read_bytes(), self.settings)
        self.version = "1.50.1"
        self.peer = dict(Online=True, HostName="ai-brain", TailscaleIPs=[self.ip])
        self.socket = True
        self.scan = 1
        self.scan_output = ""
        self.goose_socket = "p20\nn100.72.0.2:65512->100.65.2.3:3284\n"
        self.pgrep = 1
        self.opened = False
        self.connects = True
        self.changed = False
        self.events = []

        def run(command, **kwargs):
            self.assertFalse({"HCLOUD_TOKEN", "TS_AUTHKEY", "TOGETHER_API_KEY", "OTHER_SECRET"}
                             & kwargs.get("env", os.environ).keys())
            self.assertNotIn(self.key, repr(command))
            if command[0] == "/usr/bin/plutil":
                return subprocess.CompletedProcess(command, 0, self.version)
            if command[0] == "tailscale":
                status = json.dumps({"BackendState": "Running", "Peer": {"one": self.peer}})
                return subprocess.CompletedProcess(command, 0, status)
            if command[0] == "/usr/sbin/lsof":
                self.assertIn("-sTCP:ESTABLISHED", command)
                self.assertIn("-iTCP@100.65.2.3:3284", command)
                if self.socket:
                    return subprocess.CompletedProcess(command, 0, self.goose_socket, "")
                return subprocess.CompletedProcess(command, self.scan, self.scan_output, "")
            if command[0] == "/bin/ps":
                self.assertIn("20", command)
                return subprocess.CompletedProcess(command, 0, self.d.APP + "/Contents/MacOS/Goose")
            if command[0] == "/usr/bin/pgrep":
                self.assertEqual(command[1:], ["-x", "Goose"])
                self.events.append("pgrep")
                if self.changed:
                    self.profile.write_text("{}")
                return subprocess.CompletedProcess(command, self.pgrep, b"", b"")
            if command[0] == "/usr/bin/open":
                self.assertEqual(command[1:], ["-a", self.d.APP])
                self.events.append("open")
                self.opened = True
                self.socket = self.connects
                return subprocess.CompletedProcess(command, 0)
            self.fail("Unexpected Desktop child")

        def authenticate(ip, pin, key):
            self.assertEqual((ip, pin, key), (self.ip, self.pin, self.key))
            self.events.append("ACP")

        context = ExitStack()
        self.addCleanup(context.close)
        context.enter_context(patch.object(sys, "platform", "darwin"))
        context.enter_context(patch.dict(os.environ, HCLOUD_TOKEN="test", TS_AUTHKEY="test",
                                         TOGETHER_API_KEY="test", OTHER_SECRET="test"))
        context.enter_context(patch.object(self.d, "PROFILE", self.profile))
        context.enter_context(patch.object(self.d, "authenticate", new=authenticate))
        context.enter_context(patch.object(self.d, "private_key", side_effect=self.fail))
        context.enter_context(patch.object(subprocess, "run", new=run))
        context.enter_context(patch.object(self.d.time, "sleep"))
        self.out = context.enter_context(redirect_stdout(io.StringIO()))
        self.verified = self.d.connect(self.ip, self.pin)
        self.socket = False
        self.events.clear()

    def test_only_a_live_verified_pairing_can_reopen_after_a_normal_quit(self):
        self.desktop_fixture()
        with self.assertRaisesRegex(SystemExit, "No active"):
            self.d.connect(self.ip, self.pin)
        self.assertFalse(self.opened)
        self.assertTrue(self.verified, "No verified pairing identity to check on resume")
        self.events.clear()
        changed = json.dumps({"theme": "light", "externalGoosed": self.settings}, sort_keys=True, indent=2)
        self.profile.write_text(changed)
        current = self.d.connect(self.ip, self.pin, verified_pairing=self.verified)
        self.assertEqual(current, self.verified)
        self.assertEqual(self.profile.read_text(), changed)
        self.assertEqual(self.events, ["ACP", "pgrep", "open"])
        self.assertNotIn(self.key, self.out.getvalue() + str(current))
        self.d.connect(self.ip, self.pin, verified_pairing=self.verified)
        self.assertEqual(self.events.count("open"), 1)

    def test_changed_pairing_and_untrusted_desktop_or_peer_cannot_reopen(self):
        self.desktop_fixture()
        self.assertTrue(self.verified, "No verified pairing identity to check on resume")
        for change in (dict(secret="a"*64), dict(enabled=1), dict(certFingerprint="changed"),
                       dict(workingDir="/tmp"), dict(url="https://100.65.2.4:3284"), dict(extra=True)):
            with self.subTest(fields=list(change)):
                before = json.dumps({"externalGoosed": self.settings | change})
                self.profile.write_text(before)
                with self.assertRaises(SystemExit):
                    self.d.connect(self.ip, self.pin, verified_pairing=self.verified)
                self.assertEqual(self.profile.read_text(), before)
        self.assertEqual(self.events, [])
        self.profile.write_text(json.dumps({"externalGoosed": self.settings}))
        self.version = "other"
        with self.assertRaises(SystemExit):
            self.d.connect(self.ip, self.pin, verified_pairing=self.verified)
        self.version = "1.50.1"
        self.peer["Online"] = False
        with self.assertRaises(SystemExit):
            self.d.connect(self.ip, self.pin, verified_pairing=self.verified)
        self.peer["Online"] = True
        with patch.object(self.d, "authenticate", side_effect=SystemExit("TLS or ACP refused")), \
                self.assertRaisesRegex(SystemExit, "refused"):
            self.d.connect(self.ip, self.pin, verified_pairing=self.verified)
        self.assertFalse(self.opened)

    def test_running_unknown_and_racing_desktop_states_never_launch(self):
        self.desktop_fixture()
        self.assertTrue(self.verified, "No verified pairing identity to check on resume")
        for self.pgrep, self.scan in ((0, 1), (2, 1), (1, 2)):
            with self.subTest(pgrep=self.pgrep, lsof=self.scan), self.assertRaises(SystemExit):
                self.d.connect(self.ip, self.pin, verified_pairing=self.verified)
            self.assertFalse(self.opened)
        self.pgrep, self.scan, self.changed = 1, 1, True
        with self.assertRaises(SystemExit):
            self.d.connect(self.ip, self.pin, verified_pairing=self.verified)
        self.assertFalse(self.opened)
        self.assertEqual(self.profile.read_text(), "{}")

    def test_incomplete_socket_scan_cannot_reopen_or_verify_desktop(self):
        self.desktop_fixture()
        self.scan = 0
        partial = "p22\n"
        other = "p21\nn100.72.0.2:65513->100.65.2.30:3284\n"
        for records in ("", partial, "p22\nn\n", "n127.0.0.1:5000\n", partial + other, other + partial,
                        partial + self.goose_socket, self.goose_socket + partial):
            with self.subTest(records=records):
                self.socket = False
                self.scan_output = records
                with self.assertRaisesRegex(SystemExit, "Could not check Desktop"):
                    self.d.connect(self.ip, self.pin, verified_pairing=self.verified)
                self.assertFalse(self.opened)

    def test_multiple_processes_and_socket_names_allow_the_normal_reopen_check(self):
        self.desktop_fixture()
        self.scan = 0
        other = "p21\nn100.72.0.2:65513->100.65.2.30:3284\nn100.72.0.2:65514->100.65.2.31:3284\n"
        self.scan_output = other + self.goose_socket
        self.d.connect(self.ip, self.pin, verified_pairing=self.verified)
        self.assertFalse(self.opened)
        self.scan_output = other
        self.d.connect(self.ip, self.pin, verified_pairing=self.verified)
        self.assertTrue(self.opened)

    def test_open_without_a_live_socket_cannot_pass(self):
        self.desktop_fixture()
        self.assertTrue(self.verified, "No verified pairing identity to check on resume")
        self.connects = False
        with self.assertRaises(SystemExit):
            self.d.connect(self.ip, self.pin, verified_pairing=self.verified)
        self.assertEqual(self.events.count("open"), 1)

    def test_pairing_uses_only_pinned_ssh_stdin_for_the_password(self):
        good = subprocess.CompletedProcess([], 0, ("GOOSE_SERVER__SECRET_KEY=" + self.key + "\n").encode(), b"")
        with redirect_stdout(io.StringIO()) as out, patch("sys.stdin.isatty", return_value=True), \
                patch("sys.stdout.isatty", return_value=True), patch("getpass.getpass", return_value="synthetic-ubuntu"), \
                patch("subprocess.run", return_value=good) as remote:
            self.assertEqual(self.d.private_key(self.ip, "test-pin"), self.key)
        argv = remote.call_args.args[0]
        self.assertEqual(Path(argv[2]).name, "mac_ssh.py")
        self.assertEqual(argv[3:5], [self.ip, "test-pin"])
        self.assertNotIn("synthetic-ubuntu", repr(argv))
        self.assertNotIn(self.key, out.getvalue())

    def test_dedicated_pairing_key_uses_the_selected_agent_identity(self):
        public = self.profile.with_name("owner-ssh.pub")
        good = subprocess.CompletedProcess([], 0, ("GOOSE_SERVER__SECRET_KEY=" + self.key + "\n").encode(), b"")
        with patch("sys.stdin.isatty", return_value=True), patch("sys.stdout.isatty", return_value=True), \
                patch("getpass.getpass", return_value="synthetic-ubuntu"), patch("subprocess.run", return_value=good) as remote:
            self.assertEqual(self.d.private_key(self.ip, "test-pin", public), self.key)
        argv = remote.call_args.args[0]
        self.assertEqual(argv[3:7], ["--identity-public", str(public), self.ip, "test-pin"])
        self.assertEqual(remote.call_args.kwargs["input"], b"synthetic-ubuntu\n")
        self.assertTrue(remote.call_args.kwargs["capture_output"])
