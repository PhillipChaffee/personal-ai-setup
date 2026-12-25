"""Only a successful, dedicated Mac setup window may close."""
from contextlib import ExitStack, redirect_stderr, redirect_stdout
import io
import sys
import unittest
from unittest.mock import patch

from test_brain_skill import SKILL


class PrivateTerminal(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        stack.enter_context(redirect_stdout(io.StringIO()))
        sys.path.insert(0, str(SKILL / "scripts"))
        self.addCleanup(sys.path.pop, 0)
        import mac_prompt
        self.mac = mac_prompt

    def test_terminal_can_find_standard_mac_install_locations(self):
        import subprocess

        def terminal(script, *args):
            if script == self.mac.OPEN:
                result = subprocess.run(["/bin/bash", *args], capture_output=True, text=True, timeout=5)
                self.assertEqual(result.returncode, 0)
                self.assertIn("/usr/local/bin", result.stdout.strip().split(":"))
                return "42 /dev/ttys001"
            return "closed"

        with patch.object(self.mac, "terminal", new=terminal):
            self.mac.launch(["/usr/bin/printenv", "PATH"])

    def test_disappearing_window_interrupts_wait_before_timeout(self):
        with patch.object(self.mac, "terminal", side_effect=["42 /dev/ttys001", "gone"]), \
                patch.object(self.mac.time, "sleep", side_effect=AssertionError("waited after closure")), \
                self.assertRaisesRegex(SystemExit, "Prompt"):
            self.mac.launch(["false"])

    def test_an_error_or_timeout_keeps_the_window(self):
        for outcome in ("error", ""):
            with patch.object(self.mac, "terminal", return_value="42 /dev/ttys001") as terminal, \
                    patch.object(self.mac, "wait_result", return_value=outcome):
                with self.assertRaises(SystemExit):
                    self.mac.launch(["false"])
                terminal.assert_called_once()

    def test_closure_targets_the_original_single_idle_tab(self):
        with patch.object(self.mac, "terminal", side_effect=["42 /dev/ttys001", "closed"]) as terminal, \
                patch.object(self.mac, "wait_result", return_value="ok"):
            self.mac.launch(["true"])
        closing, number, tty = terminal.call_args.args
        self.assertEqual((number, tty), ("42", "/dev/ttys001"))
        for guard in ("window id", "tty of", "count of tabs", "busy of"):
            self.assertIn(guard, closing)
        for unsafe in ("front window", "contents of", "history of", "quit"):
            self.assertNotIn(unsafe, closing)

    def test_only_fixed_prompt_commands_are_supported(self):
        with patch.object(self.mac, "launch") as start:
            with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                self.mac.main(["together", "100.64.1.2", "a-secret", "untrusted"])
            start.assert_not_called()
            self.mac.main(["together", "100.64.1.2", "SHA256:" + "A"*43])
            argv = start.call_args.args[0]
            self.assertIn("--tty", argv)
            self.assertEqual(argv[-1], "sudo bash /opt/brain-setup/scripts/first-boot.sh")

    def test_terminal_session_drops_inherited_cloud_authority(self):
        import os
        import subprocess
        def terminal(script, path):
            result = subprocess.run(["/bin/bash", path], capture_output=True, timeout=5)
            self.assertEqual(result.stdout, b"")
            self.assertEqual(result.returncode, 0)
            return "42 /dev/ttys001"
        with patch.dict(os.environ, {"HCLOUD_TOKEN": "synthetic"}), patch.object(self.mac, "terminal",
                side_effect=lambda script, *args: terminal(script, *args) if script == self.mac.OPEN else "closed"):
            self.mac.launch(["/bin/sh", "-c", 'test -z "${HCLOUD_TOKEN-}"'])

    def test_named_context_only_and_no_token_in_launchers(self):
        import os
        label = "a"*16
        with patch.dict(os.environ, {"HCLOUD_CONTEXT": "trial", "HCLOUD_TOKEN": "synthetic-test"}), \
                patch.object(self.mac, "launch") as start:
            with self.assertRaises(SystemExit):
                self.mac.main(["identity", "100", "20", label])
            start.assert_not_called()
            del os.environ["HCLOUD_TOKEN"]
            self.mac.main(["identity", "100", "20", label])
            cmd = start.call_args.args[0]
            self.assertIn("HCLOUD_CONTEXT=trial", cmd)
            self.assertEqual(cmd[-4:], ["identity", "100", "20", label])

    def test_private_window_uses_the_selected_age_tool_and_ssh_agent(self):
        import os
        from pathlib import Path
        import subprocess
        import tempfile
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            age = root / "age"
            age.write_text("#!/bin/sh\necho chosen\n")
            age.chmod(0o700)
            for helper, source in (("netboot_recovery.py", "import subprocess; print(subprocess.check_output(['age']).decode().strip())"),
                                   ("mac_ssh.py", "import os; print(os.environ['SSH_AUTH_SOCK'])")):
                script = root / helper
                script.write_text(source)
                def terminal(action, *args, helper=helper):
                    if action != self.mac.OPEN:
                        return "closed"
                    result = subprocess.run(["/bin/bash", *args], capture_output=True, env={"PATH": "/usr/bin:/bin"})
                    self.assertEqual(result.stdout.strip(), b"chosen" if helper == "netboot_recovery.py" else b"/private/selected agent")
                    return "42 /dev/ttys001"
                with patch.object(self.mac, "terminal", side_effect=terminal), patch.dict(os.environ, {
                        "PATH": folder + ":" + os.environ["PATH"], "SSH_AUTH_SOCK": "/private/selected agent"}):
                    self.mac.launch([sys.executable, "-B", str(script)])

    def test_private_pairing_waits_for_the_owner_before_and_after(self):
        with patch.object(self.mac, "launch") as start:
            self.mac.main(["pair", "100.64.1.1", "SHA256:" + "A"*43])
            command = start.call_args.args[0][-1]
            first, last = command.split("sudo cut -d= -f2- /etc/personal-ai/pairing.env")
            self.assertIn("read -r", first)
            self.assertIn("read -r", last)
            self.assertIn("Ubuntu password", first)
            self.assertIn("Secret Key", last)
            self.assertIn("64", last)

    def test_busy_or_reused_window_is_not_selected_by_position(self):
        self.assertIn("priorIDs", self.mac.OPEN)
        self.assertIn("set visible of w to true", self.mac.OPEN)
        self.assertIn("set miniaturized of w to false", self.mac.OPEN)
        self.assertNotIn("if not (visible of w) then return", self.mac.CLOSE)

    def test_failure_waits_for_acknowledgement_even_on_close_always_profile(self):
        from pathlib import Path

        def inspect_launcher(script, path):
            self.assertIn("read -rp", Path(path).read_text().split("echo error")[1])
            return "42 /dev/ttys001"

        with patch.object(self.mac, "terminal", side_effect=inspect_launcher), \
                patch.object(self.mac, "wait_result", return_value="error"):
            with self.assertRaises(SystemExit):
                self.mac.launch(["false"])

    def test_auto_pair_launches_only_public_arguments_in_private_window(self):
        host, ssh, tls = "100.65.2.3", "SHA256:" + "A"*43, ":".join(["AA"]*32)
        with patch.object(self.mac, "launch") as start:
            self.mac.main(["connect", host, ssh, tls])
            command = start.call_args.args[0]
            self.assertTrue(command[2].endswith("mac_desktop.py"))
            self.assertEqual(command[3:], ["pair", host, tls, ssh])
