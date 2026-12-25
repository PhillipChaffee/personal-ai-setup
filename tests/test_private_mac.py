"""Exercise private Mac handoffs without an account, browser or terminal."""
import contextlib
import io
import os
import sys
import unittest
from unittest.mock import Mock, patch

from test_brain_skill import SKILL


class MacHandoff(unittest.TestCase):
    def setUp(self):
        sys.path.insert(0, str(SKILL / "scripts"))
        self.addCleanup(sys.path.pop, 0)
        import installer_console
        self.console = installer_console

    def test_text_frame_stops_before_console_input(self):
        socket = Mock()
        socket.recv.return_value = "RFB 003.008\n"
        with self.assertRaisesRegex(SystemExit, "binary"):
            self.console.Console(socket)
        socket.send.assert_not_called()

    def test_only_one_exact_tailscale_url_goes_to_browser_via_stdin(self):
        good = "https://login.tailscale.com/a/123456789abcdef0"
        with patch("subprocess.run") as run, patch.dict(os.environ, {"HCLOUD_TOKEN": "test-only"}), \
                contextlib.redirect_stdout(io.StringIO()) as output:
            for urls in [[], [good, good], [good + "?x"], [good + "\n"], [good + '"'],
                         [good.replace("https", "http")], [good.replace(".com", ".com.evil")]]:
                with self.assertRaises(SystemExit):
                    self.console.open_login(urls)
            run.assert_not_called()
            self.console.open_login([good])
            run.assert_called_once()
            self.assertNotIn(good, repr(run.call_args.args))
            self.assertIn(good, run.call_args.kwargs["input"])
            self.assertTrue(run.call_args.kwargs["capture_output"])
            self.assertNotIn(good, output.getvalue())
            self.assertFalse("HCLOUD_TOKEN" in run.call_args.kwargs.get("env", os.environ),
                             "Browser launcher inherited cloud authority.")

    def test_hidden_password_checks_both_entries_before_typing(self):
        secret = "Synthetic-test-42!"
        screen = Mock()
        screen.header.return_value = self.console.IDENTITY_SCREEN
        with patch("sys.stdin.isatty", return_value=True), patch("getpass.getpass") as ask:
            for pair in [(secret, "no"), ("", ""), ("abc\tdef", "abc\tdef")]:
                ask.side_effect = pair
                with self.assertRaises(SystemExit):
                    self.console.identity(screen)
                screen.press.assert_not_called()
            ask.side_effect = [secret, secret]
            with contextlib.redirect_stdout(io.StringIO()) as output:
                self.console.identity(screen)
            self.assertNotIn(secret, output.getvalue())
            self.assertIn("separate", output.getvalue())
            self.assertIn("Together", output.getvalue())
            self.assertEqual([c.args[0] for c in screen.press.call_args_list],
                             [*map(ord, secret), 65289, *map(ord, secret), 65289, 65293])

    def test_wrong_screen_or_redirected_input_cannot_receive_password(self):
        self.assertRegex(self.console.IDENTITY_SCREEN or "", r"^[0-9a-f]{64}$")
        screen = Mock()
        screen.header.return_value = "unexpected"
        with patch("getpass.getpass") as ask, patch("sys.stdin.isatty", return_value=True):
            with self.assertRaises(SystemExit):
                self.console.identity(screen)
            ask.assert_not_called()
        with patch("sys.stdin.isatty", return_value=False), self.assertRaises(SystemExit):
            self.console.identity(screen)
        screen.press.assert_not_called()

    def test_changed_screen_after_entry_stops_before_typing(self):
        screen = Mock()
        screen.header.side_effect = [self.console.IDENTITY_SCREEN] + ["unexpected"] * 10
        with patch("sys.stdin.isatty", return_value=True), patch("getpass.getpass", return_value="Example-test-42!"):
            with self.assertRaises(SystemExit):
                self.console.identity(screen)
        screen.press.assert_not_called()

    def test_cursor_can_blink_before_each_exact_match(self):
        screen = Mock()
        screen.header.side_effect = ["cursor", self.console.IDENTITY_SCREEN] * 2
        with patch("sys.stdin.isatty", return_value=True), patch("getpass.getpass", return_value="Example-test-42!"):
            self.console.identity(screen)
        self.assertEqual(screen.header.call_count, 4)
        screen.press.assert_called_with(65293)

    def test_synthetic_qr_reaches_only_private_opener(self):
        try:
            from PIL import Image
            import zxingcpp as z
        except ImportError:
            self.skipTest("Requires Mac QR dependencies")
        link = "https://login.tailscale.com/a/123456789abcdef0"
        code = z.create_barcode(link, z.BarcodeFormat.QRCode)
        tile = Image.fromarray(z.write_barcode_to_image(code, scale=16))
        panel = Image.new("L", (1280, 800))
        panel.paste(tile, (0, 48))
        screen = Mock(size=panel.size)
        screen.frame.return_value = b"".join(bytes([p, p]) for p in panel.tobytes())
        with patch.object(self.console, "connection", return_value=contextlib.nullcontext(screen)), \
                patch.object(self.console, "open_login") as opener:
            self.console.private({}, "enroll")
            opener.assert_called_once_with([link])
        screen.press.assert_not_called()
