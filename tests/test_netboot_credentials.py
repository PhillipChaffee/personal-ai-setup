"""Exercise the native password boundary with synthetic osascript results."""
from contextlib import redirect_stderr, redirect_stdout
import io
import os
from pathlib import Path
import secrets
import subprocess
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import netboot_credentials as credentials  # noqa: E402


class Dialog(unittest.TestCase):
    def setUp(self):
        self.assertTrue(callable(getattr(credentials, "ask", None)), "Missing private credential dialog")
        self.auth = "tskey-auth-" + secrets.token_hex(6) + "-" + secrets.token_hex(16)
        self.provider = "tgp_v1_" + secrets.token_hex()
        self.out = io.StringIO()
        self.enterContext(redirect_stdout(self.out))
        self.enterContext(redirect_stderr(self.out))
        self.enterContext(patch.object(sys, "platform", "darwin"))
        self.enterContext(patch.dict(os.environ, HCLOUD_TOKEN="test", TOGETHER_API_KEY=self.provider,
                                     TS_AUTHKEY=self.auth, UNRELATED_CREDENTIAL="ambient"))
        self.dialog = self.enterContext(patch.object(subprocess, "run"))

    def test_one_masked_dialog_with_no_ambient_secrets_or_terminal(self):
        for name, key, label in (("TS_AUTHKEY", self.auth, b"Tailscale"),
                                 ("TOGETHER_API_KEY", self.provider, b"Together"),
                                 ("TOGETHER_API_KEY", "legacy_KEY-value.1==", b"Together")):
            with self.subTest(name=name):
                self.dialog.reset_mock()
                self.dialog.return_value = subprocess.CompletedProcess([], 0, (key + "\n").encode(), b"")
                self.assertEqual(credentials.ask(name), key)
                self.assertEqual(self.dialog.call_count, 1)
                argv, options = self.dialog.call_args.args[0], self.dialog.call_args.kwargs
                self.assertEqual(argv, ["/usr/bin/osascript", "-"])
                self.assertFalse({"TS_AUTHKEY", "TOGETHER_API_KEY", "HCLOUD_TOKEN", "UNRELATED_CREDENTIAL"}
                                 & options.get("env", os.environ).keys())
                self.assertTrue(options["capture_output"])
                self.assertGreater(options["timeout"], 0)
                script = options["input"]
                self.assertIn(label, script)
                self.assertIn(b"with hidden answer", script)
                self.assertIn(b"giving up after", script)
                self.assertNotIn(b"System Events", script)
                self.assertNotIn(b"clipboard", script)
                for value in (self.auth, self.provider, key):
                    self.assertNotIn(value, repr(self.dialog.call_args) + self.out.getvalue())

    def test_cancel_timeout_malformed_and_wrong_key_never_return_output_or_retry(self):
        for name, code, answer in (("TS_AUTHKEY", 1, (self.auth + "\n").encode()),
                                    ("TS_AUTHKEY", 0, (self.provider + "\n").encode()),
                                    ("TS_AUTHKEY", 0, b"tskey-auth-bad\n"),
                                    ("TOGETHER_API_KEY", 0, (self.auth + "\n").encode()),
                                    ("TOGETHER_API_KEY", 0, b"tskey-auth-bad\n"),
                                    ("TOGETHER_API_KEY", 0, b"tskey-client-example\n"),
                                    ("TOGETHER_API_KEY", 0, b"tgo_v1_example\n"),
                                    ("TOGETHER_API_KEY", 0, b"tgp_v1_\n"),
                                    ("TOGETHER_API_KEY", 0, b"tgp_v1_.-=\n"),
                                    ("TOGETHER_API_KEY", 0, b"=\n"),
                                    ("TOGETHER_API_KEY", 0, b""),
                                    ("TOGETHER_API_KEY", 0, b"\n"),
                                    ("TOGETHER_API_KEY", 0, b"invalid key\n"),
                                    ("TOGETHER_API_KEY", 0, b"invalid\xff\n"),
                                    ("TOGETHER_API_KEY", 0, b"one\ntwo\n"),
                                    ("TOGETHER_API_KEY", 0, b"one\n\n")):
            with self.subTest(name=name, code=code):
                self.dialog.reset_mock()
                self.dialog.return_value = subprocess.CompletedProcess([], code, answer, self.provider.encode())
                with self.assertRaises(SystemExit) as error:
                    credentials.ask(name)
                self.assertEqual(self.dialog.call_count, 1)
                exposed = self.out.getvalue() + str(error.exception)
                self.assertNotIn(self.provider, exposed)
                self.assertNotIn(self.auth, exposed)
                self.assertNotIn("invalid key", exposed)
        for failure in (OSError(self.provider), subprocess.TimeoutExpired(["dialog"], 1, output=self.provider.encode())):
            self.dialog.reset_mock()
            self.dialog.side_effect = failure
            with self.assertRaises(SystemExit) as error:
                credentials.ask("TOGETHER_API_KEY")
            self.assertEqual(self.dialog.call_count, 1)
            self.assertNotIn(self.provider, self.out.getvalue() + str(error.exception))

    def test_unrelated_keys_and_non_mac_hosts_cannot_open_a_dialog(self):
        with self.assertRaises(SystemExit):
            credentials.ask("HCLOUD_TOKEN")
        with patch.object(sys, "platform", "linux"), self.assertRaises(SystemExit):
            credentials.ask("TOGETHER_API_KEY")
        self.dialog.assert_not_called()
