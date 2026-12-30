"""Check that missing service keys only use the private foreground prompt."""
from contextlib import redirect_stderr, redirect_stdout
import io
import os
from pathlib import Path
import secrets
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
with patch.object(sys, "path", [str(ROOT / "scripts"), str(ROOT / "skills/setup-hetzner-brain/scripts"), *sys.path]):
    import netboot_credentials as credentials


class ServiceKeys(unittest.TestCase):
    def setUp(self):
        self.auth = "tskey-auth-" + secrets.token_hex(6) + "-" + secrets.token_hex(16)
        self.provider = "tgp_v1_" + secrets.token_hex()
        self.hcloud = secrets.token_hex(32)
        self.out = io.StringIO()
        self.enterContext(redirect_stdout(self.out))
        self.enterContext(redirect_stderr(self.out))
        self.enterContext(patch.object(sys, "platform", "darwin"))
        self.enterContext(patch.dict(os.environ, HCLOUD_TOKEN=self.hcloud))
        self.hidden = self.enterContext(patch.object(credentials.mac_prompt, "hidden_input"))

    def test_only_missing_authorized_keys_prompt_once_in_the_owners_terminal(self):
        for name, key, label in (("TS_AUTHKEY", self.auth, "Tailscale"),
                                 ("TOGETHER_API_KEY", self.provider, "Together"),
                                 ("TOGETHER_API_KEY", "legacy_KEY-value.1==", "Together")):
            with self.subTest(name=name):
                self.hidden.reset_mock()
                self.hidden.return_value = key
                self.assertEqual(credentials.required(name, key, True), key)
                with self.assertRaises(SystemExit):
                    credentials.required(name, None, False)
                self.hidden.assert_not_called()
                self.assertEqual(credentials.required(name, None, True), key)
                self.hidden.assert_called_once()
                self.assertIn(label, self.hidden.call_args.args[0])
                self.assertNotIn(key, repr(self.hidden.call_args) + self.out.getvalue())

    def test_malformed_swapped_and_unrelated_credentials_are_not_retried_or_printed(self):
        invalid = [self.auth, self.hcloud, "tskey-client-" + secrets.token_hex(), "tgo_v1_" + secrets.token_hex(),
                   "tgp_v1_", "tgp_v1_short", "tgp_v1_.-=", "=", "--------------------", "", "\n",
                   "invalid key", "invalid\udcff", "one\ntwo", self.provider + "\n"]
        invalid.extend(prefix + secrets.token_hex() for prefix in ("github_pat_", "ghp_", "glpat-", "sk-"))
        for name, answers in (("TS_AUTHKEY", (self.provider, "tskey-auth-bad", self.hcloud)),
                              ("TOGETHER_API_KEY", invalid)):
            for answer in answers:
                with self.subTest(name=name):
                    self.hidden.reset_mock()
                    self.hidden.return_value = answer
                    with self.assertRaises(SystemExit) as error:
                        credentials.required(name, None, True)
                    self.hidden.assert_called_once()
                    with self.assertRaises(SystemExit):
                        credentials.required(name, answer, True)
                    self.hidden.assert_called_once()
                    exposed = self.out.getvalue() + str(error.exception)
                    for key in (self.provider, self.auth, self.hcloud):
                        self.assertNotIn(key, exposed)

    def test_cancel_and_wrong_hosts_stop_without_fallback(self):
        with self.assertRaises(SystemExit):
            credentials.ask("HCLOUD_TOKEN")
        with patch.object(sys, "platform", "linux"), self.assertRaises(SystemExit):
            credentials.ask("TOGETHER_API_KEY")
        self.hidden.assert_not_called()
        self.hidden.side_effect = SystemExit("Private entry cancelled or unavailable.")
        with self.assertRaises(SystemExit):
            credentials.required("TS_AUTHKEY", None, True)
        self.hidden.assert_called_once()
