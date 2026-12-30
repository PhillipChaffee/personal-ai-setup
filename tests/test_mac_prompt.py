"""Exercise private owner prompts without opening any application."""
from contextlib import redirect_stderr, redirect_stdout
import getpass
import io
import os
import pty
import subprocess
import sys
import unittest
from unittest.mock import patch
import warnings

from test_brain_skill import SKILL


class PrivateTerminal(unittest.TestCase):
    def setUp(self):
        sys.path.insert(0, str(SKILL / "scripts"))
        self.addCleanup(sys.path.pop, 0)
        import mac_prompt
        self.mac = mac_prompt

    def terminal(self):
        master, slave = pty.openpty()
        self.addCleanup(os.close, master)
        return self.enterContext(os.fdopen(slave, "r"))

    def test_only_one_foreground_terminal_can_receive_owner_prompts(self):
        self.assertTrue(hasattr(self.mac, "require_owner_tty"))
        tty, other = self.terminal(), self.terminal()
        with patch.multiple(sys, stdin=tty, stdout=tty, stderr=tty), \
                patch.object(os, "tcgetpgrp", return_value=os.getpgrp()) as foreground:
            self.mac.require_owner_tty()
            for name in ("stdin", "stdout", "stderr"):
                for stream in (io.StringIO(), other, None):
                    with self.subTest(name=name, stream=stream), patch.object(sys, name, stream), \
                            self.assertRaises(SystemExit):
                        self.mac.require_owner_tty()
            foreground.return_value += 1
            with self.assertRaises(SystemExit):
                self.mac.require_owner_tty()

    def test_redirected_output_stops_before_a_child_or_password_read(self):
        with redirect_stdout(io.StringIO()), patch.object(subprocess, "run", side_effect=self.fail), \
                patch.object(getpass, "getpass", side_effect=self.fail):
            with self.assertRaises(SystemExit):
                self.mac.launch([sys.executable, "-B", "mac_ssh.py"])
            with self.assertRaises(SystemExit):
                self.mac.hidden_input("Password: ")

    def test_hidden_input_refuses_echo_and_cancellation(self):
        def echo(prompt):
            warnings.warn("cannot hide input", getpass.GetPassWarning, stacklevel=2)
            self.fail("Fell through to echoed input")

        with patch.object(self.mac, "require_owner_tty"), patch.object(getpass, "getpass") as ask:
            ask.return_value = "synthetic"
            self.assertEqual(self.mac.hidden_input("Password: "), "synthetic")
            for error in (echo, EOFError, KeyboardInterrupt, OSError("synthetic")):
                ask.side_effect = error
                with self.assertRaises(SystemExit) as caught:
                    self.mac.hidden_input("Password: ")
                self.assertNotIn("synthetic", str(caught.exception))

    def test_child_inherits_the_private_tty_and_only_required_environment(self):
        env = dict(PATH="/chosen/bin:/usr/bin", HOME="/owner", SSH_AUTH_SOCK="/selected agent",
                   HCLOUD_TOKEN="cloud", HCLOUD_CONTEXT="trial", TOGETHER_API_KEY="provider",
                   TS_AUTHKEY="enrollment", OTHER_SECRET="unknown")
        with patch.dict(os.environ, env, clear=True), patch.object(self.mac, "require_owner_tty"), \
                patch.object(subprocess, "run") as run:
            for helper in ("netboot_recovery.py", "netboot_postboot.py", "mac_ssh.py"):
                command = [sys.executable, "-B", str(SKILL / "scripts" / helper)]
                self.mac.launch(command)
                expected = dict(PATH=env["PATH"], HOME=env["HOME"])
                if helper == "mac_ssh.py":
                    expected.update(SSH_AUTH_SOCK=env["SSH_AUTH_SOCK"])
                run.assert_called_once_with(command, env=expected, check=True)
                run.reset_mock()

    def test_only_fixed_prompt_commands_are_supported(self):
        host, pin = "100.64.1.2", "SHA256:" + "A"*43
        with patch.object(self.mac, "launch") as start:
            for args in (["together", host, "a-secret", "untrusted"],
                         ["connect", host, pin, ":".join(["AA"]*32)]):
                with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                    self.mac.main(args)
            start.assert_not_called()
            self.mac.main(["together", host, pin])
            argv = start.call_args.args[0]
            self.assertIn("--tty", argv)
            self.assertEqual(argv[-1], "sudo bash /opt/brain-setup/scripts/first-boot.sh")

    def test_named_context_only_and_no_token_in_launchers(self):
        label = "a"*16
        with patch.dict(os.environ, {"HCLOUD_CONTEXT": "trial", "HCLOUD_TOKEN": "synthetic-test"}), \
                patch.object(self.mac, "require_owner_tty"), patch.object(subprocess, "run") as start:
            with self.assertRaises(SystemExit):
                self.mac.main(["identity", "100", "20", label])
            start.assert_not_called()
            del os.environ["HCLOUD_TOKEN"]
            self.mac.main(["identity", "100", "20", label])
            cmd = start.call_args.args[0]
            self.assertEqual(start.call_args.kwargs["env"]["HCLOUD_CONTEXT"], "trial")
            self.assertEqual(cmd[-4:], ["identity", "100", "20", label])

    def test_pairing_uses_only_the_owner_screen_and_clears_on_interruption(self):
        args = ["pair", "100.64.1.1", "SHA256:" + "A"*43]
        with redirect_stdout(io.StringIO()) as output, patch.object(self.mac, "launch", side_effect=self.fail):
            with self.assertRaises(SystemExit):
                self.mac.main(args)
            self.assertEqual(output.getvalue(), "")

        def interrupted(command):
            print("synthetic pairing value")
            raise subprocess.CalledProcessError(1, command)

        with patch.object(self.mac, "require_owner_tty"), redirect_stdout(io.StringIO()) as output, \
                patch.object(self.mac, "launch", side_effect=interrupted), self.assertRaises(subprocess.CalledProcessError):
            self.mac.main(args)
        self.assertEqual(output.getvalue(), "\x1b[?1049hsynthetic pairing value\n\x1b[2J\x1b[?1049l")

    def test_private_pairing_waits_for_the_owner_before_and_after(self):
        with patch.object(self.mac, "require_owner_tty"), redirect_stdout(io.StringIO()) as output, \
                patch.object(self.mac, "launch") as start:
            self.mac.main(["pair", "100.64.1.1", "SHA256:" + "A"*43])
            command = start.call_args.args[0][-1]
            first, last = command.split("sudo cut -d= -f2- /etc/personal-ai/pairing.env")
            self.assertIn("read -r", first)
            self.assertIn("read -r", last)
            self.assertIn("Ubuntu password", first)
            self.assertIn("64", last)
        self.assertTrue(output.getvalue().endswith("\x1b[2J\x1b[?1049l"))
