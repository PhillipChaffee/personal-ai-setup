"""Exercise recovery with disposable age identities and a simulated Hetzner console."""
import contextlib
import importlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
DISK = ("trial-1", 123, "disk-serial-01", 163840000000)


class Recovery(unittest.TestCase):
    def setUp(self):
        with patch.object(sys, "path", [str(ROOT / "installer/ubuntu"),
                                         str(ROOT / "skills/setup-hetzner-brain/scripts"), *sys.path]):
            self.assertTrue(importlib.util.find_spec("netboot_recovery"),
                            "Private Mac recovery is missing")
            import installer
            import installer_console
            import netboot_recovery
        self.guest, self.mac, self.console = installer, netboot_recovery, installer_console
        if not all(shutil.which(cmd) for cmd in ("age", "age-keygen")):
            self.skipTest("Install age and age-keygen for the real recovery round trip.")
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.run = self.root / "run"
        self.run.mkdir(mode=0o700)
        self.backup = self.root / "backup.age"
        self.identity, self.recipient = self.key("owner.agekey")
        self.ledger = dict(method="terraform-netboot", stage="created", run_id=DISK[0],
                           server_id=DISK[1], disk_serial=DISK[2], disk_bytes=DISK[3],
                           identity_file=str(self.identity), recipient=self.recipient)
        self.record = self.run / "ledger.json"
        self.record.write_text(json.dumps(self.ledger))
        self.record.chmod(0o600)
        self.session = self.guest.Session(*DISK, self.recipient)
        self.frame = self.session.offer
        self.writes = []
        self.credentials = None

    def key(self, name):
        path = self.root / name
        subprocess.run(["age-keygen", "-o", str(path)], capture_output=True, check=True)
        recipient = subprocess.check_output(["age-keygen", "-y", str(path)], text=True).strip()
        return path, recipient

    def submit(self, receipt):
        self.writes.append(receipt)
        self.credentials = self.session.accept(receipt, DISK)
        self.frame = self.session.ack

    def recover(self, consent=True):
        return self.mac.recover(self.ledger, self.run, DISK[1], self.backup,
                                lambda: self.frame, self.submit, lambda *_: consent,
                                lambda: None)

    def test_cloud_write_pending_blocks_new_or_resumed_recovery(self):
        for stage in ("created", "receipt-pending"):
            for action in ("apply", "destroy"):
                ledger = dict(self.ledger, stage=stage, write_pending=action)
                with self.subTest(stage=stage, action=action), self.assertRaisesRegex(SystemExit, "cloud write"):
                    self.mac.check_scope(ledger, DISK[1])
                with patch.object(self.mac.hetzner, "hcloud", side_effect=AssertionError), self.assertRaisesRegex(
                        SystemExit, "cloud write"):
                    self.mac.check_live(ledger, DISK[1])

    def test_cloud_write_begun_during_consent_blocks_receipt_at_locked_recheck(self):
        def consent(*_):
            self.mac.write_ledger(self.run, dict(self.ledger, write_pending="destroy"))
            return True
        with self.assertRaisesRegex(SystemExit, "cloud write"):
            self.mac.recover(self.ledger, self.run, DISK[1], self.backup, lambda: self.frame, self.submit, consent,
                             lambda: self.fail("Reached private recheck during retirement"))
        self.assertEqual(self.writes, [])

    def test_receipt_requires_recovery_and_matching_disk(self):
        wrong, _ = self.key("other.agekey")
        for field, bad in (("identity_file", str(wrong)), ("run_id", "trial-2"),
                           ("server_id", 456), ("disk_serial", "other-drive"),
                           ("disk_bytes", DISK[3] + 1)):
            with self.subTest(field=field), patch.dict(self.ledger, {field: bad}), \
                    self.assertRaises(SystemExit):
                self.recover()
            self.assertEqual(self.writes, [])
        self.frame = self.frame[:-10]
        with self.assertRaises(SystemExit):
            self.recover()
        self.assertEqual(self.writes, [])
        self.frame = self.session.offer
        self.backup.write_bytes(b"earlier backup")
        with self.assertRaises(SystemExit):
            self.recover()
        self.assertEqual(self.backup.read_bytes(), b"earlier backup")
        self.assertEqual(self.writes, [])

    def test_interrupted_handoff_resumes_only_after_saved_copy_decrypts(self):
        with self.assertRaises(SystemExit):
            self.recover(consent=False)
        self.assertEqual(self.writes, [])
        initial = self.backup.stat()
        primary, = self.run.glob("*.age")
        self.assertNotEqual((primary.stat().st_dev, primary.stat().st_ino),
                            (initial.st_dev, initial.st_ino))
        for path in (primary, self.backup):
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        commands, run = [], subprocess.run

        def observe(argv, **kwargs):
            commands.append(argv)
            return run(argv, **kwargs)

        with contextlib.redirect_stdout(io.StringIO()) as out, patch("subprocess.run", new=observe):
            observed = self.recover()
        self.assertEqual(observed, DISK[2:])
        self.assertEqual(initial.st_ino, self.backup.stat().st_ino)
        saved = json.loads(subprocess.check_output(["age", "-d", "-i", str(self.identity),
                                                     str(self.backup)]))
        self.assertEqual(self.credentials, (saved["luks_password"], saved["admin_password"]))
        self.assertEqual(len(set([*self.credentials, saved["receipt"]])), 3)
        for secret in (*self.credentials, saved["receipt"]):
            self.assertNotIn(secret, out.getvalue() + repr(commands) + json.dumps(self.ledger))
        for session in (self.session, self.guest.Session(*DISK, self.recipient)):
            with self.assertRaises(SystemExit) as caught:
                session.accept(saved["receipt"], DISK)
            self.assertNotIn(saved["receipt"], str(caught.exception))

    def test_wrong_inventory_at_guest_recheck_rejects_correct_receipt(self):
        def changed(receipt):
            self.session.accept(receipt, (*DISK[:3], DISK[3]+1))
        with self.assertRaises(SystemExit):
            self.mac.recover(self.ledger, self.run, DISK[1], self.backup,
                             lambda: self.frame, changed, lambda *_: True, lambda: None)

    def test_mismatched_identity_stops_preflight(self):
        other, _ = self.key("other.agekey")
        for identity in (other, self.root / "absent"):
            with self.assertRaises(SystemExit):
                self.mac.preflight(identity, self.recipient)
        self.mac.preflight(self.identity, self.recipient)

    def test_corrupt_backup_readback_withholds_receipt(self):
        verify = self.mac.decrypt_saved
        def corrupt(path, identity):
            if path == self.backup:
                path.write_bytes(path.read_bytes()[:-20])
            return verify(path, identity)
        with patch.object(self.mac, "decrypt_saved", side_effect=corrupt), self.assertRaises(SystemExit):
            self.recover()
        self.assertEqual(self.writes, [])

    def test_frame_renders_at_hetzner_console_dimensions(self):
        try:
            import qrcode  # noqa: F401
            from PIL import Image
            import zxingcpp  # noqa: F401
        except ImportError:
            self.skipTest("Requires qrcode, Pillow and zxing-cpp")
        from unittest.mock import Mock
        # Render the same black/white half-blocks as the Linux console, 8x16 font.
        frame = Image.new("L", (1280, 800))
        for row, glyphs in enumerate(self.guest.qr_rows(self.frame, 160, 50)):
            for col, glyph in enumerate(glyphs):
                for half, white in enumerate((glyph in "▀█", glyph in "▄█")):
                    if white:
                        x, y = col*8, row*16 + half*8
                        frame.paste(255, (x, y, x+8, y+8))
        console = Mock(size=frame.size)
        console.frame.return_value = b"".join(bytes([p,p]) for p in frame.tobytes())
        self.assertEqual(self.console.read_qr(console), self.frame)

    def test_changed_screen_or_unconfirmed_receipt_cannot_report_success(self):
        other = self.guest.Session(*DISK, self.recipient)
        for screens, expected_writes in (([self.frame, other.offer], 0),
                                         ([self.frame, self.frame, other.ack], 1)):
            with self.subTest(expected_writes=expected_writes), self.assertRaises(SystemExit):
                self.mac.recover(self.ledger, self.run, DISK[1], self.backup,
                                 iter(screens).__next__, self.writes.append,
                                 lambda *_: True, lambda: None)
            self.assertEqual(len(self.writes), expected_writes)

    def test_backup_must_be_a_separate_regular_file(self):
        with self.assertRaises(SystemExit):
            self.recover(consent=False)
        primary, = self.run.glob("*.age")
        for name, prepare in (("linked.age", lambda p: p.hardlink_to(primary)),
                              ("symlink.age", lambda p: p.symlink_to(primary))):
            self.backup = self.root / name
            prepare(self.backup)
            with self.assertRaises(SystemExit):
                self.recover()
            self.backup.unlink()
        self.assertEqual(self.writes, [])

    def test_private_prompt_checks_project_and_firewall_before_console(self):
        import hmac
        from unittest.mock import Mock
        auth = self.mac.hetzner
        self.ledger.update(project_binding=hmac.digest(b"test-token", b"terraform-netboot:trial-1",
                                                       "sha256").hex(), firewall_id=42,
                           ipv4="192.0.2.1", ipv6_network="2001:db8::/64",
                           server_type="cpx42", location="hel1")
        server = {"id": 123, "status": "running", "labels": {"brain-run": "trial-1"},
                  "volumes": [], "server_type": {"name": "cpx42"},
                  "location": {"name": "hel1"},
                  "public_net": {"ipv4": {"ip": "192.0.2.1"}, "ipv6": {"ip": "2001:db8::/64"},
                                 "firewalls": [{"id": 42, "status": "applied"}]}}
        fw = {"id": 42, "labels": {"brain-run": "trial-1"}, "rules": []}
        for key, value in (("volumes", [45]), ("labels", {}), ("id", 321), ("status", "off")):
            api = Mock(side_effect=[{"server": server | {key: value}}, {"firewall": fw}])
            with patch.dict(os.environ, {"HCLOUD_TOKEN": "test-token", "HCLOUD_CONTEXT": ""}), \
                    patch.object(auth, "hcloud", api), self.assertRaises(SystemExit):
                self.mac.check_live(self.ledger, 123)
        with patch.dict(os.environ, {"HCLOUD_TOKEN": "another", "HCLOUD_CONTEXT": ""}), \
                patch.object(auth, "hcloud", side_effect=AssertionError), self.assertRaises(SystemExit):
            self.mac.check_live(self.ledger, 123)
        for rules in ([], [{"direction": "in"}]):
            api = Mock(side_effect=[{"server": server}, {"firewall": fw | {"rules": rules}}])
            with patch.dict(os.environ, {"HCLOUD_TOKEN": "test-token", "HCLOUD_CONTEXT": ""}), \
                    patch.object(auth, "hcloud", api):
                if rules:
                    with self.assertRaises(SystemExit):
                        self.mac.check_live(self.ledger, 123)
                else:
                    self.mac.check_live(self.ledger, 123)

    def test_terminal_launcher_uses_only_a_scoped_console_grant(self):
        from unittest.mock import Mock
        with patch.object(sys, "path", [str(ROOT / "skills/setup-hetzner-brain/scripts"), *sys.path]):
            import mac_prompt
        ledger = self.run / "ledger.json"
        ledger.write_text(json.dumps(self.ledger))
        ledger.chmod(0o600)
        auth = self.mac.hetzner
        calls = Mock()
        def owner(command):
            self.assertNotIn("synthetic-token", repr(command))
            self.assertNotIn("temporary-grant", repr(command))
            grant = self.mac.request(Path(command[-1]), b"console")
            self.assertEqual(grant["wss_url"], "wss://temporary-grant")
            self.mac.request(Path(command[-1]), b"verify")
            self.assertNotIn("synthetic-token", json.dumps(grant))
        with patch.dict(os.environ, {"HCLOUD_TOKEN": "synthetic-token", "HCLOUD_CONTEXT": ""}), \
                patch.object(self.mac, "check_live", calls), \
                patch.object(auth, "hcloud", return_value={"wss_url": "wss://temporary-grant"}), \
                patch.object(mac_prompt, "launch", side_effect=owner):
            with self.assertRaises(SystemExit):  # A window exit alone cannot approve a disk.
                self.mac.launch_recovery(self.run, DISK[1], mac_prompt.launch)
        self.assertGreaterEqual(calls.call_count, 2)

    def test_largest_supported_identifiers_fit_the_console(self):
        import secrets
        try:
            import qrcode  # noqa: F401
        except ImportError:
            self.skipTest("Install qrcode for real console sizing")
        session = self.guest.Session(secrets.token_hex(24), 9876543210, secrets.token_hex(64),
                                     1000000000000, self.recipient)
        self.assertLessEqual(len(self.guest.qr_rows(session.offer, 160, 50)), 50)

    def handoff(self, *, submit=None, consent=None, read=None):
        return self.mac.recover(json.loads(self.record.read_bytes()), self.run, DISK[1], self.backup,
                                read or (lambda: self.frame), submit or self.submit,
                                consent or (lambda *_: True), lambda: None)

    def test_pending_fingerprint_is_durable_before_first_write(self):
        import hashlib
        def disconnect(_):
            pending = json.loads(self.record.read_bytes())
            self.assertEqual(pending["stage"], "receipt-pending")
            self.assertEqual(pending["offer_sha256"], hashlib.sha256(self.session.offer).hexdigest())
            self.assertEqual(pending["recovery_sha256"], hashlib.sha256(self.backup.read_bytes()).hexdigest())
            raise ConnectionError
        with self.assertRaises(ConnectionError):
            self.handoff(submit=disconnect)
        self.frame = self.guest.Session(*DISK, self.recipient).offer
        with self.assertRaises(SystemExit):
            self.handoff()
        self.assertEqual(self.writes, [])
        self.assertEqual(json.loads(self.record.read_bytes())["stage"], "receipt-pending")

    def test_pending_reconciles_matching_ack_without_another_receipt(self):
        def disconnect_after_return(receipt):
            self.submit(receipt)
            raise ConnectionError
        with self.assertRaises(ConnectionError):
            self.handoff(submit=disconnect_after_return)
        self.assertEqual(len(self.writes), 1)
        original = self.frame
        for screen in (b"expired", self.guest.Session(*DISK, self.recipient).ack):
            self.frame = screen
            with self.assertRaises(SystemExit):
                self.handoff()
        self.frame = original
        self.assertEqual(self.handoff(), DISK[2:])
        self.assertEqual(len(self.writes), 1)
        self.assertEqual(json.loads(self.record.read_bytes())["stage"], "disk-approved")

    def test_failure_recording_final_ack_can_resume(self):
        replace = os.replace
        def fail_approval(src, dst):
            if dst == self.record and json.loads(Path(src).read_bytes())["stage"] == "disk-approved":
                raise OSError("simulated local failure")
            return replace(src, dst)
        with patch.object(os, "replace", side_effect=fail_approval), self.assertRaises(OSError):
            self.handoff()
        pending = json.loads(self.record.read_bytes())
        self.assertEqual(pending["stage"], "receipt-pending")
        self.handoff()
        self.assertEqual(json.loads(self.record.read_bytes()), pending | {"stage": "disk-approved"})
        self.assertEqual(len(self.writes), 1)

    def test_files_must_still_be_present_and_independent_after_consent(self):
        for change in ("removed", "different", "same-content-new-file", "hardlink"):
            with self.subTest(change=change):
                def consent(*_, change=change):
                    primary, = self.run.glob("*.age")
                    moved = self.root / ("moved-" + change)
                    self.backup.rename(moved)
                    if change == "different":
                        self.backup.write_bytes(b"other")
                        self.backup.chmod(0o600)
                    elif change == "same-content-new-file":
                        shutil.copy2(moved, self.backup)
                    elif change == "hardlink":
                        self.backup.hardlink_to(primary)
                    return True
                with self.assertRaises(SystemExit):
                    self.handoff(consent=consent)
                self.assertEqual(self.writes, [])
                self.assertEqual(json.loads(self.record.read_bytes())["stage"], "created")
                self.backup.unlink(missing_ok=True)

    def test_multi_identity_file_does_not_substitute_for_recipient_binding(self):
        second, recipient = self.key("second.agekey")
        with self.identity.open("ab") as combined:
            combined.write(second.read_bytes())
        self.ledger["recipient"] = recipient
        self.record.write_text(json.dumps(self.ledger))
        with self.assertRaises(SystemExit):
            self.handoff()
        self.assertEqual(self.writes, [])

    def test_receipt_requires_live_approval_before_clear_and_before_return(self):
        from unittest.mock import Mock
        receipt = "a" * 40
        for answers, expected in (([SystemExit], []), ([None, SystemExit], [ord("x"), *map(ord, receipt)])):
            screen = Mock()
            with self.subTest(expected=expected), self.assertRaises(SystemExit):
                self.console.submit_recovery(screen, receipt, Mock(side_effect=answers))
            self.assertEqual([call.args[0] for call in screen.press.call_args_list], expected)

    def test_retry_clears_partial_input_on_the_exact_live_terminal(self):
        import pty
        master, slave = pty.openpty()
        self.addCleanup(os.close, master)
        self.addCleanup(os.close, slave)
        self.guest.configure_receipt_input(slave)
        interrupted = True
        class Console:
            def press(inner, key):
                nonlocal interrupted
                if interrupted and len(self.writes) == 9:
                    interrupted = False
                    raise ConnectionError
                self.writes.append(key)
                os.write(master, bytes([13 if key == 65293 else key]))
                if key == 65293:
                    self.credentials = self.session.accept(os.read(slave, 128).decode().strip(), DISK)
                    self.frame = self.session.ack
        def submit(receipt):
            self.console.submit_recovery(Console(), receipt)
        with self.assertRaises(ConnectionError):
            self.handoff(submit=submit)
        self.assertEqual(json.loads(self.record.read_bytes())["stage"], "receipt-pending")
        self.handoff(submit=submit)
        self.assertEqual(self.writes.count(65293), 1)
        self.assertIsNotNone(self.credentials)

    def test_vt_unlock_restore_and_close_survive_a_failed_screen_clear(self):
        import termios
        from unittest.mock import Mock
        guest = self.guest
        ops = Mock()
        active = ["tty1", "tty8"]
        with contextlib.ExitStack() as scope:
            for target, value in ((Path, "read_text"), (guest.os, "open"), (guest.os, "close"),
                                  (guest.fcntl, "ioctl"), (guest.termios, "tcgetattr"),
                                  (guest.termios, "tcsetattr"), (guest.os, "write"),
                                  (guest, "show"), (guest, "Session")):
                mock = scope.enter_context(patch.object(target, value))
                ops.attach_mock(mock, value)
            scope.enter_context(patch.object(guest.tempfile, "TemporaryDirectory",
                                             return_value=contextlib.nullcontext(str(self.root))))
            scope.enter_context(patch.object(guest, "console_font", return_value=contextlib.nullcontext()))
            ops.read_text.side_effect = active
            ops.open.return_value = 22
            ops.Session.return_value.inventory = DISK
            ops.tcgetattr.side_effect = lambda _: [0,0,0,termios.ICANON,0,0,[b"\x00"]*32]
            ops.show.side_effect = ValueError("paint failed")
            ops.write.side_effect = OSError("terminal unavailable")
            ops.tcsetattr.side_effect = [None, OSError("termios restore failed")]
            with self.assertRaises((ValueError, OSError)):
                guest.authorize(*DISK, self.recipient, lambda: DISK)
        ops.show.assert_called_once()
        cleanup = [call for call in ops.mock_calls if call[0] in ("ioctl", "close")]
        self.assertEqual([(call[0],call[1]) for call in cleanup[-3:]],
                         [("ioctl",(22,0x560C)), ("ioctl",(22,0x5606,1)), ("close",(22,))])

    def test_exact_ack_observed_on_resume_remains_evidence_after_screen_expires(self):
        def interrupt(receipt):
            self.submit(receipt)
            raise ConnectionError
        with self.assertRaises(ConnectionError):
            self.handoff(submit=interrupt)
        screens = iter([self.frame, b"installed"])
        self.assertEqual(self.handoff(read=screens.__next__), DISK[2:])
        self.assertEqual(len(self.writes), 1)
