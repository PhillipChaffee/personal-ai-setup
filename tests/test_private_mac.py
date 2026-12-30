"""Exercise private Mac handoffs without an account, browser or terminal."""
import contextlib
import io
import sys
import unittest
from unittest.mock import Mock, patch

from test_brain_skill import SKILL


def monochrome_bgr16(image):
    pixels = image.tobytes()
    packed = bytearray(2 * len(pixels))
    packed[0::2] = packed[1::2] = pixels
    return bytes(packed)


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

    def test_only_one_exact_tailscale_url_is_shown_in_the_owner_tty(self):
        good = "https://login.tailscale.com/a/123456789abcdef0"
        with patch("subprocess.run", side_effect=self.fail), patch("mac_prompt.require_owner_tty"), \
                contextlib.redirect_stdout(io.StringIO()) as output:
            for url in ("", good + "?x", good + "\n", good + '"', good.replace("https", "http"),
                        good.replace(".com", ".com.evil")):
                with self.assertRaises(SystemExit):
                    self.console.show_login(url)
            self.assertEqual(output.getvalue(), "")

            def finish(prompt):
                self.assertIn("Return", prompt)
                self.assertTrue(output.getvalue().startswith("\x1b[?1049h"))
                self.assertEqual(output.getvalue().count(good), 1)
                self.assertNotIn("\x1b[?1049l", output.getvalue())
                return ""

            with patch("builtins.input", side_effect=finish) as pause:
                self.console.show_login(good)
            pause.assert_called_once()
            self.assertTrue(output.getvalue().endswith("\x1b[2J\x1b[?1049l"))

    def test_private_login_clears_the_link_on_cancellation(self):
        link = "https://login.tailscale.com/a/123456789abcdef0"
        for error in (EOFError, KeyboardInterrupt):
            with self.subTest(error=error), patch("mac_prompt.require_owner_tty"), \
                    contextlib.redirect_stdout(io.StringIO()) as output, \
                    patch("builtins.input", side_effect=error), self.assertRaises(SystemExit) as stopped:
                self.console.show_login(link)
            self.assertNotIn(link, str(stopped.exception))
            self.assertTrue(output.getvalue().startswith("\x1b[?1049h"))
            self.assertTrue(output.getvalue().endswith("\x1b[2J\x1b[?1049l"))

    def test_redirected_output_stops_before_console_access_or_link_display(self):
        with patch.object(self.console, "connection", side_effect=self.fail), \
                contextlib.redirect_stdout(io.StringIO()) as output:
            with self.assertRaises(SystemExit):
                self.console.private({}, "enroll")
            with self.assertRaises(SystemExit):
                self.console.show_login("https://login.tailscale.com/a/123456789abcdef0")
            self.assertEqual(output.getvalue(), "")

    def test_optical_handoff_stops_before_requesting_a_console_without_a_private_tty(self):
        import hetzner
        with contextlib.redirect_stdout(io.StringIO()), patch.object(sys, "platform", "darwin"), \
                patch.object(hetzner, "initial_project"), patch.object(hetzner, "hcloud", side_effect=AssertionError):
            for command in (["identity", "123", "456", "a"*16], ["enroll", "123", "a"*16]):
                with self.subTest(command=command), patch.object(sys, "argv", ["hetzner.py", *command]), \
                        self.assertRaises(SystemExit):
                    hetzner.main()

    def test_private_terminal_still_requires_matching_stage_and_label(self):
        import hetzner
        with patch.object(sys, "platform", "darwin"), patch("mac_prompt.require_owner_tty"), \
                patch.object(hetzner, "initial_project"), patch.object(hetzner, "inspect", return_value=("a"*16, 45)), \
                patch.object(hetzner, "hcloud", side_effect=AssertionError("Unexpected console request")):
            for command in (["identity", "77", "46", "a"*16], ["identity", "77", "45", "b"*16],
                            ["enroll", "77", "a"*16]):
                with self.subTest(command=command), patch.object(sys, "argv", ["hetzner.py", *command]), \
                        self.assertRaisesRegex(SystemExit, "stage"):
                    hetzner.main()

    def test_hidden_password_checks_both_entries_before_typing(self):
        secret = "Synthetic-test-42!"
        screen = Mock()
        screen.header.return_value = self.console.IDENTITY_SCREEN
        with patch("mac_prompt.require_owner_tty"), patch("getpass.getpass") as ask:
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
        with patch("getpass.getpass") as ask, patch("mac_prompt.require_owner_tty"):
            with self.assertRaises(SystemExit):
                self.console.identity(screen)
            ask.assert_not_called()
        with patch("sys.stdin.isatty", return_value=False), self.assertRaises(SystemExit):
            self.console.identity(screen)
        screen.press.assert_not_called()

    def test_changed_screen_after_entry_stops_before_typing(self):
        screen = Mock()
        screen.header.side_effect = [self.console.IDENTITY_SCREEN] + ["unexpected"] * 10
        with patch("mac_prompt.require_owner_tty"), patch("getpass.getpass", return_value="Example-test-42!"):
            with self.assertRaises(SystemExit):
                self.console.identity(screen)
        screen.press.assert_not_called()

    def test_cursor_can_blink_before_each_exact_match(self):
        screen = Mock()
        screen.header.side_effect = ["cursor", self.console.IDENTITY_SCREEN] * 2
        with patch("mac_prompt.require_owner_tty"), patch("getpass.getpass", return_value="Example-test-42!"):
            self.console.identity(screen)
        self.assertEqual(screen.header.call_count, 4)
        screen.press.assert_called_with(65293)

    def test_synthetic_qr_reaches_only_private_display(self):
        try:
            from PIL import Image
            import zxingcpp as z
        except ImportError:
            self.skipTest("Requires Mac QR dependencies")
        link = "https://login.tailscale.com/a/123456789abcdef0"
        code = z.create_barcode(link, z.BarcodeFormat.QRCode)
        tile = Image.fromarray(z.write_barcode_to_image(code, scale=16))
        panel = Image.new("L", (1280, 800))
        screen = Mock(size=panel.size)
        screen.frame.return_value = bytes(1280 * 800 * 2)
        with self.assertRaises(SystemExit):
            self.console.read_qr(screen)
        panel.paste(tile, (0, 48))
        screen.frame.return_value = monochrome_bgr16(panel)
        with patch.object(self.console, "connection", return_value=contextlib.nullcontext(screen)), \
                patch("mac_prompt.require_owner_tty"), patch.object(self.console, "show_login") as display:
            self.console.private({}, "enroll")
            display.assert_called_once_with(link)
            other = z.create_barcode(link + "2", z.BarcodeFormat.QRCode)
            panel.paste(Image.fromarray(z.write_barcode_to_image(other, scale=16)), (640, 48))
            screen.frame.return_value = monochrome_bgr16(panel)
            with self.assertRaises(SystemExit):
                self.console.private({}, "enroll")
            display.assert_called_once_with(link)
        screen.press.assert_not_called()
