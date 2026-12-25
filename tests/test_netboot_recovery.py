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
                mac_prompt.main(["recover-netboot", str(self.run), str(DISK[1])])
        self.assertGreaterEqual(calls.call_count, 2)

    def test_ledger_updates_only_after_an_observed_acceptance(self):
        ledger = self.run / "ledger.json"
        ledger.write_text(json.dumps(self.ledger))
        ledger.chmod(0o600)
        with self.assertRaises(SystemExit), self.mac.approval(self.run, self.ledger, *DISK[2:]):
            raise SystemExit("unconfirmed")
        self.assertEqual(json.loads(ledger.read_bytes()), self.ledger)
        with self.mac.approval(self.run, self.ledger, *DISK[2:]):
            self.assertEqual(json.loads(ledger.read_bytes())["stage"], "created")
        self.assertEqual(json.loads(ledger.read_bytes()),
                         self.ledger | {"stage": "disk-approved"})
        self.assertEqual(ledger.stat().st_mode & 0o777, 0o600)
        with self.assertRaises(SystemExit), self.mac.approval(self.run, self.ledger, *DISK[2:]):
            self.fail("Replayed approval must stop before console writes")

    def test_largest_supported_identifiers_fit_the_console(self):
        import secrets
        try:
            import qrcode  # noqa: F401
        except ImportError:
            self.skipTest("Install qrcode for real console sizing")
        session = self.guest.Session(secrets.token_hex(24), 9876543210, secrets.token_hex(64),
                                     1000000000000, self.recipient)
        self.assertLessEqual(len(self.guest.qr_rows(session.offer, 160, 50)), 50)
