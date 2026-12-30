"""Exercise in-apply consent, recovery and first boot without a cloud account or a Mac."""
import base64
from contextlib import ExitStack, nullcontext
import fcntl
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import secrets
import select
import shutil
import subprocess
import sys
import tempfile
import termios
import time
from types import SimpleNamespace
import unittest
import uuid
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
with patch.object(sys, "path", [str(ROOT / "scripts"), str(ROOT / "skills/setup-hetzner-brain/scripts"),
                                str(ROOT / "installer/ubuntu"), *sys.path]):
    import installer
    import netboot_postboot as post
    import netboot_recovery as recovery


class HeldLock(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.run = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        self.path = self.run / "run.lock"
        self.lock = stack.enter_context(recovery.exclusive(self.path))

    def test_lending_run_lock_does_not_release_the_callers_exclusion(self):
        self.assertIsInstance(self.lock, int)
        with recovery.exclusive(self.path, lock_fd=self.lock):
            with self.assertRaises(SystemExit), recovery.exclusive(self.path):
                self.fail("Another writer entered while recovering.")
        with self.assertRaises(SystemExit), recovery.exclusive(self.path):
            self.fail("Recovery released the outer lock.")

    def test_reentry_rejects_foreign_same_path_descriptor_and_replaced_lock(self):
        self.assertIsInstance(self.lock, int)
        with self.path.open("rb") as foreign, self.assertRaises(SystemExit), \
                recovery.exclusive(self.path, lock_fd=foreign.fileno()):
            self.fail("The supplied descriptor never held an exclusive lock.")
        self.path.rename(self.run / "old.lock")
        self.path.touch(mode=0o600)
        with self.assertRaises(SystemExit), recovery.exclusive(self.path, lock_fd=self.lock):
            self.fail("Recovery accepted a replaced lock.")

    def test_reentry_rejects_a_released_lock(self):
        self.assertIsInstance(self.lock, int)
        fcntl.flock(self.lock, fcntl.LOCK_UN)
        with self.assertRaises(SystemExit), recovery.exclusive(self.path, lock_fd=self.lock):
            self.fail("Recovery silently reacquired a released lock.")


class OwnerConfirmation(unittest.TestCase):
    def test_disk_return_requires_a_live_foreground_terminal(self):
        program = """
import fcntl, os, sys, termios
if os.isatty(0):
    fcntl.ioctl(0, termios.TIOCSCTTY, 0)
sys.path[:0] = sys.argv[1:]
import netboot_recovery
netboot_recovery.confirm_disk({"server_id": 13, "disk_serial": "HC-42"}, lambda: None)
"""
        command = [sys.executable, "-IB", "-c", program, str(ROOT / "scripts"),
                   str(ROOT / "skills/setup-hetzner-brain/scripts")]
        env = {"PATH": os.environ["PATH"]}
        result = subprocess.run(command, env=env, input=b"\n", capture_output=True, timeout=10)
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn(b"HC-42", result.stdout)
        cases = ((b"", b"cancel\n"), (b"", b"\n"), (b"", b"\n\n"), (b"cancel", b"\n"),
                 (b"\n", b"\n"), (b"\n\n", b"cancel\n"), (b"\ncancel", b"\n"))
        for pending, answer in cases:
            with self.subTest(pending=pending, answer=answer), ExitStack() as stack:
                master, slave = os.openpty()
                stack.callback(os.close, slave)
                if pending:
                    os.write(master, pending)
                p = subprocess.Popen(command, stdin=slave, stdout=slave, stderr=slave, start_new_session=True, env=env)
                stack.callback(p.wait, timeout=4)
                stack.callback(p.kill)
                stack.callback(os.close, master)
                prompt = b""
                while b"to cancel." not in prompt:
                    self.assertTrue(select.select([master], [], [], 5)[0], prompt)
                    chunk = os.read(master, 4096)
                    self.assertTrue(chunk, prompt)
                    prompt += chunk
                    self.assertLess(len(prompt), 4096)
                self.assertIn(b"HC-42", prompt)
                self.assertIn(b"Press Return", prompt)
                if pending.startswith(b"\n"):
                    self.assertIn(b"Ignored early Return", prompt)
                self.assertIsNone(p.poll())
                os.write(master, answer)
                # A macOS terminal session can wait at exit until the master drains output.
                deadline = time.monotonic() + 6
                while p.poll() is None and time.monotonic() < deadline:
                    if select.select([master], [], [], 0.1)[0]:
                        os.read(master, 4096)
                self.assertEqual(p.wait(timeout=2) == 0, not pending.strip(b"\n") and answer == b"\n")


@unittest.skipUnless(shutil.which("age") and shutil.which("age-keygen"), "Install age and age-keygen.")
class FreshInstall(unittest.TestCase):
    def setUp(self):
        with patch.object(sys, "path", [str(ROOT / "scripts"), *sys.path]):
            self.assertIsNotNone(importlib.util.find_spec("netboot_install"),
                                 "A fresh apply has no guest installer.")
            import netboot_install
        self.install = netboot_install
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        self.root = Path(self.stack.enter_context(tempfile.TemporaryDirectory()))
        self.run = self.root / "run"
        self.run.mkdir(mode=0o700)
        self.lock = self.stack.enter_context(recovery.exclusive(self.run / "run.lock"))
        self.stack.enter_context(patch.dict(os.environ, {"PATH": os.environ["PATH"]}, clear=True))
        self.inputs = self.install.Inputs(self.root / "backup.age",
                                          "tskey-auth-" + secrets.token_hex(6) + "-" + secrets.token_hex(16),
                                          secrets.token_hex())
        identity = self.root / "owner.agekey"
        subprocess.run(["age-keygen", "-o", identity], capture_output=True, check=True)
        recipient = subprocess.check_output(["age-keygen", "-y", identity], text=True).strip()
        self.marker = dict(run_id="trial", server_id=13, disk_serial="HC-42", disk_bytes=163840000000)
        self.session = installer.Session(*self.marker.values(), recipient)
        self.digest = hashlib.sha256(self.session.offer).hexdigest()
        self.ledger = dict(method="terraform-netboot", project="test project", stage="created",
                           run_id="trial", server_id=13, power="running", write_pending=None,
                           owner_ssh_public_key="ssh-ed25519 PUBLIC", recipient=recipient, identity_file=str(identity))
        recovery.write_ledger(self.run, self.ledger)
        self.power = "running"
        self.boot = str(uuid.uuid4())
        self.ip = "100.64.0.8"
        self.pin = base64.b64encode(secrets.token_bytes(32)).decode().rstrip("=")
        self.tls = ":".join(["AB"] * 32)
        self.setup = "active"
        self.installed = False
        tag = hashlib.sha256((self.boot + "\n").encode()).hexdigest()[:16]
        binding = hashlib.sha256(json.dumps(self.marker).encode()).hexdigest()[:32]
        self.join = f"BRAIN-JOIN/1 {binding} {recipient}".encode()
        self.ssh = f"BRAIN-SSH/1 {binding} {tag} n123CNTRL {self.ip} {self.pin}".encode()
        self.frame = self.session.offer
        self.events = []
        self.line = bytearray()
        self.console = SimpleNamespace(size=(1280, 800), frame=lambda *a, **kw: self.frame, press=self.press)
        self.change_after = lambda event: None
        self.answer = {"ERASE": b"\n"}
        self.replace(post.mac_prompt, "require_owner_tty", lambda: None)
        self.replace(termios, "tcflush", lambda fd, control: None)
        self.fresh_terminal()
        self.replace(sys, "platform", "darwin")
        self.replace(post.hetzner, "hcloud", self.cloud)
        self.replace(post.installer_console, "connection", lambda ticket: nullcontext(self.console))
        self.replace(post.installer_console, "decode_qr", lambda size, frame, **kw: frame)
        self.replace(post.installer_console, "unlock_prompt", lambda size, frame: self.events[-1] == "power-on")
        self.replace(post, "ssh", self.read_guest)
        self.replace(post, "finish_setup", self.setup_guest)
        self.replace(post.goose_server, "verify", self.check_server)
        self.pairing_key = secrets.token_hex(32)
        peer = dict(ID="n123CNTRL", HostName="ai-brain", Online=True, TailscaleIPs=[self.ip])
        status = json.dumps(dict(Peer={"known": peer}, BackendState="Running"))
        self.replace(post.goose_server, "capture", lambda *a: status)
        self.replace(post.mac_prompt, "launch", self.fail)
        self.replace(post.installer_console, "show_login", self.fail)
        self.replace(post.credentials, "ask", self.fail)
        self.elapsed = 0
        # Age and other subprocesses must use their own real wait times.
        clock = SimpleNamespace(sleep=self.pause, monotonic=lambda: self.elapsed)
        for module in (self.install, recovery, post, post.enrollment, post.installer_console):
            self.replace(module, "time", clock)

    def fresh_terminal(self):
        self.events.clear()
        self.output = io.StringIO()
        self.replace(sys, "stdout", self.output)
        self.replace(self.output, "flush", self.respond)
        reader, writer = os.pipe()
        self.writer = self.stack.enter_context(os.fdopen(writer, "wb", buffering=0))
        self.replace(sys, "stdin", self.stack.enter_context(os.fdopen(reader)))

    def replace(self, obj, name, value):
        self.stack.enter_context(patch.object(obj, name, value))

    def pause(self, seconds):
        self.assertGreater(seconds, 0)
        self.assertLessEqual(seconds, 15)
        self.elapsed += seconds

    def refresh(self):
        recovery.require(recovery.load_ledger(self.run) == self.ledger, "Changed during installation.")
        if self.ledger["stage"] == "disk-approved" and self.frame == self.session.ack:
            if "off" not in self.events:
                self.power = "off"
                self.event("off")
        if self.ledger["power"] != self.power:
            self.ledger["power"] = self.power
            recovery.write_ledger(self.run, self.ledger)

    def event(self, name):
        self.events.append(name)
        self.change_after(name)

    def respond(self):
        for name in self.answer:
            if name in self.output.getvalue() and name not in self.events:
                self.event(name)
                if self.answer[name] is None:
                    self.writer.close()
                else:
                    self.writer.write(self.answer[name])

    def cloud(self, kind, operation, server, **kwargs):
        self.assertEqual((kind, server), ("server", 13))
        if operation == "poweron":
            self.assertEqual((self.power, kwargs), ("off", {"action": True}))
            self.event("power-on")
            self.power = "running"
            self.frame = b""
            return
        self.assertEqual((operation, self.power), ("request-console", "running"))
        return {"wss_url": "wss://private.invalid"}

    def press(self, code):
        if code != post.enrollment.RETURN:
            self.line.append(code)
            return
        entered = bytes(self.line)
        self.line.clear()
        if self.frame == self.session.offer:
            self.assertEqual(recovery.load_ledger(self.run)["stage"], "receipt-pending")
            self.assertEqual(entered[:1], b"x")
            self.session.accept(entered[1:].decode(), tuple(self.marker.values()))
            self.frame = self.session.ack
            self.event("receipt")
        elif not self.frame:
            self.assertEqual(recovery.load_ledger(self.run)["unlock_console"], "attempted")
            self.assertTrue(entered == self.session.passwords[0].encode())
            self.frame = self.join
            self.event("unlock")
        elif self.frame == self.join:
            key = recovery.age(["-d", "-i", self.ledger["identity_file"]], bytes.fromhex(entered.decode()))
            self.assertTrue(key == self.inputs.ts_authkey.encode())
            self.frame = self.ssh
            self.event("enroll")
        else:
            self.assertEqual((self.frame, entered), (self.ssh, b""))
            self.assertEqual(recovery.load_ledger(self.run)["pending_ssh_qr"]["boot_id"], self.boot)
            self.setup = "inactive"
            self.event("dismiss")

    def read_guest(self, ip, pin, public, command, password):
        self.assertEqual((ip, pin), (self.ip, "SHA256:" + self.pin))
        self.assertTrue(password == self.session.passwords[1])
        if "openssl x509" in command:
            return "\n".join((self.boot, ip + ":22", ip + ":3284", "sha256 Fingerprint=" + self.tls))
        root = [dict(type="disk", serial="HC-42", size=163840000000)]
        for kind in ("part", "crypt", "lvm"):
            root = [dict(type=kind, children=root)]
        return json.dumps(dict(marker=self.marker, complete=self.installed, instance="13", dmi="13",
                               os="ubuntu", version="24.04", arch="x86_64", hostname="ai-brain",
                               ip=ip, ssh_listeners=[ip + ":22"], storage=True, boot_id=self.boot,
                               setup=self.setup, root=root))

    def setup_guest(self, ip, pin, public, password, facts, api_key, ask_key):
        self.assertTrue(api_key == self.inputs.together_api_key and not ask_key)
        self.assertEqual(self.ledger["boot_id"], self.boot)
        self.installed = True
        self.event("setup")

    def check_server(self, ip, tls, pin, public, password):
        self.assertEqual((ip, tls, pin), (self.ip, self.tls, "SHA256:" + self.pin))
        self.assertTrue(password == self.session.passwords[1])
        self.event("verify-server")
        return self.pairing_key

    def complete(self):
        self.install.complete(self.run, self.ledger, self.inputs, self.refresh, self.lock)

    def test_fresh_guest_reaches_verified_server_with_one_of_each_input(self):
        receipt = self.session.receipt
        self.complete()
        self.assertEqual(self.events, ["ERASE", "receipt", "off", "power-on", "unlock",
                                       "enroll", "dismiss", "setup", "verify-server"])
        self.assertEqual(self.ledger, recovery.load_ledger(self.run))
        self.assertEqual(self.ledger["stage"], "setup-verified")
        self.assertEqual(self.ledger["boot_id"], self.boot)
        self.assertEqual(self.ledger["pairing_sha256"], hashlib.sha256(self.pairing_key.encode()).hexdigest())
        primary, = self.run.glob("recovery-*.age")
        self.assertFalse(primary.samefile(self.inputs.backup))
        self.assertEqual(primary.read_bytes(), self.inputs.backup.read_bytes())
        output = self.output.getvalue()
        self.assertIn("Press Return", output)
        self.assertIn("Waiting for the installer to power off", output)
        self.assertIn("Verifying the private Goose server", output)
        for value in ("test project", "trial", "13", "HC-42", "163840000000", self.digest):
            self.assertIn(value, output)
        visible = output + repr(self.inputs) + json.dumps(self.ledger)
        for secret in (receipt, self.pairing_key, *self.session.passwords, self.inputs.ts_authkey, self.inputs.together_api_key):
            self.assertFalse(secret in visible)
        with self.assertRaises(SystemExit):
            self.complete()
        self.assertEqual(self.events[-1], "verify-server")

    def test_preloaded_return_cannot_authorize_erasure(self):
        self.writer.write(b"\n")
        self.answer["ERASE"] = None
        with self.assertRaises(SystemExit):
            self.complete()
        self.assertEqual(self.events, ["ERASE"])
        self.assertNotIn("Disk confirmation received", self.output.getvalue())
        self.assertFalse(self.inputs.backup.exists() or self.line)

    def test_early_return_requires_a_fresh_decision_on_the_same_apply(self):
        self.writer.write(b"\n\n")
        self.complete()
        output = self.output.getvalue()
        self.assertLess(output.index("Press Return to ERASE"), output.index("Disk confirmation received"))
        self.assertLess(output.index("Disk confirmation received"), output.index("Both recovery copies verified"))
        self.assertEqual(self.events[:2], ["ERASE", "receipt"])
        self.assertEqual(self.ledger["stage"], "setup-verified")

    def test_queued_cancellation_is_never_discarded_as_an_early_return(self):
        for pending in (b"cancel\n", b"\ncancel\n", b" \n"):
            with self.subTest(pending=pending):
                self.fresh_terminal()
                self.writer.write(pending)
                with self.assertRaises(SystemExit):
                    self.complete()
                self.assertFalse(self.inputs.backup.exists() or self.line or self.events)

    def test_eof_after_the_offer_is_a_cancellation(self):
        self.answer["ERASE"] = None
        with self.assertRaises(SystemExit):
            self.complete()
        self.assertEqual(self.events, ["ERASE"])
        self.assertFalse(self.line or self.inputs.backup.exists())

    def test_typed_or_extra_erase_never_sends_a_receipt(self):
        for response in (b"yes\n", b"ERASE " + secrets.token_hex(32).encode() + b"\n", b"\n\n", b" \n"):
            with self.subTest(response=response):
                self.fresh_terminal()
                self.answer["ERASE"] = response
                with self.assertRaises(SystemExit):
                    self.complete()
                self.assertEqual(self.events, ["ERASE"])
                self.assertFalse(self.line or self.inputs.backup.exists())

    def test_missing_copy_at_shutdown_blocks_power_on(self):
        def drop(event):
            if event == "off":
                self.inputs.backup.unlink()
        self.change_after = drop
        with self.assertRaises(SystemExit):
            self.complete()
        self.assertEqual(self.events, ["ERASE", "receipt", "off"])
        self.assertEqual(self.ledger["stage"], "disk-approved")
        self.assertTrue(list(self.run.glob("recovery-*.age")))

    def test_offer_changed_after_consent_never_receives_input(self):
        def replace_offer(event):
            if event == "ERASE":
                self.frame = installer.Session(*self.marker.values(), self.ledger["recipient"]).offer
        self.change_after = replace_offer
        with self.assertRaises(SystemExit):
            self.complete()
        self.assertEqual(self.events, ["ERASE"])
        self.assertFalse(self.line or self.inputs.backup.exists())

    def test_changed_ledger_after_consent_blocks_recovery(self):
        def cancel(event):
            if event == "ERASE":
                recovery.write_ledger(self.run, self.ledger | {"write_pending": "destroy"})
        self.change_after = cancel
        with self.assertRaises(SystemExit):
            self.complete()
        self.assertEqual(self.events, ["ERASE"])
        self.assertFalse(self.line or self.inputs.backup.exists())

    def interrupt_receipt(self, during_entry):
        def guard():
            if self.ledger["stage"] == "receipt-pending" and (self.line or not during_entry):
                raise SystemExit("Lost Terraform writer")

        with self.assertRaisesRegex(SystemExit, "Lost Terraform writer"):
            self.install.complete(self.run, self.ledger, self.inputs, self.refresh, self.lock, guard=guard)
        self.assertEqual(self.events, ["ERASE"])
        self.assertEqual(bool(self.line), during_entry)
        self.assertEqual(self.frame, self.session.offer)
        self.assertEqual(recovery.load_ledger(self.run)["stage"], "receipt-pending")
        self.assertTrue(self.inputs.backup.exists())

    def test_disconnect_before_receipt_keeps_all_keys_out_of_the_console(self):
        self.interrupt_receipt(False)

    def test_disconnect_during_receipt_withholds_return(self):
        self.interrupt_receipt(True)

    def test_offer_change_during_receipt_withholds_return(self):
        def change(code):
            self.assertNotEqual(code, post.enrollment.RETURN)
            self.line.append(code)
            self.frame = b"unexpected"

        self.console.press = change
        with self.assertRaises(SystemExit):
            self.complete()
        self.assertTrue(self.line)
        self.assertEqual(self.events, ["ERASE"])
        self.assertEqual(recovery.load_ledger(self.run)["stage"], "receipt-pending")

    def test_shutdown_proof_lost_during_copy_check_blocks_power_on(self):
        original = post.read_copies

        def power_changed(run, ledger):
            result = original(run, ledger)
            self.power = "running"
            return result

        with patch.object(post, "read_copies", power_changed), self.assertRaises(SystemExit):
            self.complete()
        self.assertEqual(self.events, ["ERASE", "receipt", "off"])
        self.assertNotIn("unlock_console", self.ledger)

    def test_unconfirmed_receipt_leaves_durable_pending_intent(self):
        def wrong_ack(event):
            if event == "receipt":
                self.frame = b"BRAIN-ACCEPTED/1 " + secrets.token_hex(32).encode()
        self.change_after = wrong_ack
        with self.assertRaises(SystemExit):
            self.complete()
        self.assertEqual(self.events, ["ERASE", "receipt"])
        self.assertEqual(recovery.load_ledger(self.run)["stage"], "receipt-pending")

    def test_old_join_frame_after_enrollment_stops_without_a_second_key(self):
        def replay(event):
            if event == "enroll":
                self.frame = self.join
        self.change_after = replay
        with self.assertRaises(SystemExit):
            self.complete()
        self.assertEqual(self.events[-1], "enroll")
        self.assertEqual(self.events.count("enroll"), 1)
        self.assertFalse(self.line)

    def test_partial_join_cannot_be_retried_but_an_independent_request_can(self):
        records = []

        def interrupt(code):
            if self.frame == self.join:
                records.append(recovery.load_ledger(self.run))
                self.line.append(code)
                raise ConnectionError
            self.press(code)

        self.console.press = interrupt
        with self.assertRaises(ConnectionError):
            self.complete()
        self.assertEqual(len(self.line), 1)
        self.assertIn(hashlib.sha256(self.join).hexdigest(), json.dumps(records[0]))
        self.assertFalse(self.inputs.ts_authkey in json.dumps(records[0]) or self.join.decode() in json.dumps(records[0]))
        self.ledger = recovery.load_ledger(self.run)
        self.console.press = self.fail
        for key, ask, browser in ((self.inputs.ts_authkey, False, False), (None, True, False), (None, False, True)):
            args = SimpleNamespace(step="enroll", ts_authkey=key, ask_key=ask, browser=browser)
            with self.subTest(ask=ask, browser=browser), self.assertRaises(SystemExit):
                post.postboot(self.run, self.ledger, args)

        old = self.join
        other = self.root / "next.agekey"
        subprocess.run(["age-keygen", "-o", other], capture_output=True, check=True)
        recipient = subprocess.check_output(["age-keygen", "-y", other]).strip()
        self.frame = self.join = old.rsplit(b" ", 1)[0] + b" " + recipient
        self.line.clear()
        key = "tskey-auth-" + secrets.token_hex(6) + "-" + secrets.token_hex(16)
        args = SimpleNamespace(step="enroll", ts_authkey=key, ask_key=False, browser=False)
        keys = []
        self.console.press = keys.append
        post.postboot(self.run, self.ledger, args)
        self.assertEqual(keys[-1], post.enrollment.RETURN)
        sealed = bytes.fromhex(bytes(keys[:-1]).decode())
        self.assertTrue(recovery.age(["-d", "-i", str(other)], sealed) == key.encode())
        self.frame = old
        self.console.press = self.fail
        with self.assertRaises(SystemExit):
            post.postboot(self.run, self.ledger, args)

    def test_last_verified_boot_survives_an_interrupted_recheck(self):
        self.complete()
        self.ledger.pop("last_verified_boot", None)
        post.begin_recheck(self.run, self.ledger, "verify-server")
        saved = recovery.load_ledger(self.run)
        self.assertIsNone(saved["boot_id"])
        self.assertEqual(saved.get("last_verified_boot"), self.boot)
        post.postboot(self.run, self.ledger, SimpleNamespace(step="verify-guest", ip=None, ssh_pin=None))
        self.assertEqual(self.ledger["boot_id"], self.boot)

    def test_retired_boot_fails_even_with_the_correct_endpoint_and_storage(self):
        self.complete()
        post.begin_recheck(self.run, self.ledger, "verify-guest")
        self.ledger.update(retired_boot_id=self.boot, stage="unlock-required")
        recovery.write_ledger(self.run, self.ledger)
        args = SimpleNamespace(step="verify-guest", ip=self.ip, ssh_pin="SHA256:" + self.pin)
        with self.assertRaises(SystemExit):
            post.postboot(self.run, self.ledger, args)
        self.assertIsNone(recovery.load_ledger(self.run)["boot_id"])
        self.boot = str(uuid.uuid4())
        post.postboot(self.run, self.ledger, args)
        self.assertEqual(recovery.load_ledger(self.run).get("last_verified_boot"), self.boot)

    def test_another_online_node_at_the_same_address_cannot_replace_the_console_peer(self):
        self.complete()
        post.begin_recheck(self.run, self.ledger, "verify-guest")
        self.boot = str(uuid.uuid4())
        peer = dict(ID="other", HostName="ai-brain", Online=True, TailscaleIPs=[self.ip])
        status = json.dumps(dict(Peer={"other": peer}, BackendState="Running"))
        self.replace(post.goose_server, "capture", lambda *args: status)
        with self.assertRaises(SystemExit):
            post.postboot(self.run, self.ledger, SimpleNamespace(step="verify-guest", ip=None, ssh_pin=None))
        self.assertIsNone(recovery.load_ledger(self.run)["boot_id"])

    def test_session_loss_after_unlock_intent_prevents_the_first_key(self):
        refresh = self.refresh

        def stop():
            refresh()
            if self.ledger.get("unlock_console") == "attempted":
                raise SystemExit("Apply ended")

        self.refresh = stop
        with self.assertRaises(SystemExit):
            self.complete()
        self.assertEqual(self.events[-1], "power-on")
        self.assertFalse(self.line)

    def test_session_loss_after_join_intent_prevents_the_first_key(self):
        digest = hashlib.sha256(self.join).hexdigest()
        refresh = self.refresh

        def stop():
            refresh()
            if digest in json.dumps(self.ledger):
                raise SystemExit("Apply ended")

        self.refresh = stop
        with self.assertRaises(SystemExit):
            self.complete()
        self.assertEqual(self.events[-1], "unlock")
        self.assertFalse(self.line)

    def test_session_loss_while_typing_join_prevents_return(self):
        refresh = self.refresh

        def stop():
            refresh()
            if self.line and self.frame == self.join:
                raise SystemExit("Apply ended")

        self.refresh = stop
        with self.assertRaises(SystemExit):
            self.complete()
        self.assertEqual(self.events[-1], "unlock")
        self.assertTrue(self.line)

    def test_join_changed_while_typing_cannot_receive_return(self):
        def change(code):
            if self.events[-1] == "unlock":
                self.assertNotEqual(code, post.enrollment.RETURN)
                self.line.append(code)
                self.frame = self.ssh
            else:
                self.press(code)

        self.console.press = change
        with self.assertRaises(SystemExit):
            self.complete()
        self.assertTrue(self.line)
        self.assertEqual(self.events[-1], "unlock")

    def test_guard_checks_in_flight_input_without_an_inventory_round_trip(self):
        def full_check():
            self.assertFalse(self.line)
            self.refresh()

        def guard():
            self.assertEqual(recovery.load_ledger(self.run), self.ledger)
            if self.frame == self.join and self.line:
                raise SystemExit("Session closed before Return")

        with self.assertRaisesRegex(SystemExit, "Session closed before Return"):
            self.install.complete(self.run, self.ledger, self.inputs, full_check, self.lock, guard=guard)
        self.assertEqual(self.events[-1], "unlock")
        self.assertTrue(self.line)

    def test_recorded_peer_or_boot_evidence_forbids_a_fresh_install(self):
        for field in ("enrollment_attempts", "tailnet_node_id", "last_verified_boot", "retired_boot_id"):
            with self.subTest(field=field):
                self.ledger[field] = secrets.token_hex()
                recovery.write_ledger(self.run, self.ledger)
                with self.assertRaises(SystemExit):
                    self.complete()
                self.assertFalse(self.events)
                self.ledger.pop(field)

    def test_changed_boot_blocks_setup_before_sending_the_project_key(self):
        refresh = self.refresh
        def reboot():
            refresh()
            if self.ledger["stage"] == "installed":
                self.boot = str(uuid.uuid4())
        self.refresh = reboot
        with self.assertRaises(SystemExit):
            self.complete()
        self.assertEqual(self.events[-1], "dismiss")

    def test_lost_run_lock_stops_before_another_approval(self):
        def release(event):
            if event == "receipt":
                fcntl.flock(self.lock, fcntl.LOCK_UN)
        self.change_after = release
        with self.assertRaises(SystemExit):
            self.complete()
        self.assertEqual(self.events, ["ERASE", "receipt"])
        self.assertEqual(recovery.load_ledger(self.run)["stage"], "receipt-pending")

    def test_changed_ledger_during_ack_cannot_be_overwritten(self):
        def change(event):
            if event == "receipt":
                recovery.write_ledger(self.run, self.ledger | {"write_pending": "destroy"})
        self.change_after = change
        with self.assertRaises(SystemExit):
            self.complete()
        self.assertEqual(self.events, ["ERASE", "receipt"])
        self.assertEqual(recovery.load_ledger(self.run)["write_pending"], "destroy")

    def test_lost_run_lock_after_installation_blocks_power_on(self):
        def release(event):
            if event == "off":
                fcntl.flock(self.lock, fcntl.LOCK_UN)
        self.change_after = release
        with self.assertRaises(SystemExit):
            self.complete()
        self.assertEqual(self.events, ["ERASE", "receipt", "off"])

    def test_interrupted_unlock_does_not_repeat_or_rearm(self):
        def disconnect(code):
            if self.events[-1] == "power-on":
                self.assertEqual(recovery.load_ledger(self.run)["unlock_console"], "attempted")
                self.event("interrupted")
                raise ConnectionError
            self.press(code)
        self.console.press = disconnect
        for _ in range(2):
            with self.assertRaises(SystemExit):
                self.complete()
        self.assertEqual(self.events, ["ERASE", "receipt", "off", "power-on", "interrupted"])

    def test_session_loss_after_pinning_does_not_dismiss_the_ssh_prompt(self):
        refresh = self.refresh
        def disconnected():
            refresh()
            if "pending_ssh_qr" in self.ledger:
                raise SystemExit("Apply ended")
        self.refresh = disconnected
        with self.assertRaisesRegex(SystemExit, "Apply ended"):
            self.complete()
        self.assertEqual(self.events[-1], "enroll")
        self.assertEqual(recovery.load_ledger(self.run)["pending_ssh_qr"]["boot_id"], self.boot)

    def test_lost_server_record_cannot_finish_apply(self):
        write = recovery.write_ledger
        def drop_final(run, ledger):
            if ledger["stage"] != "setup-verified":
                write(run, ledger)
        self.replace(recovery, "write_ledger", drop_final)
        with self.assertRaises(SystemExit):
            self.complete()
        self.assertEqual(self.events[-1], "verify-server")
        self.assertNotEqual(recovery.load_ledger(self.run)["stage"], "setup-verified")

    def test_unexpected_prompt_is_not_a_wait_signal(self):
        self.replace(post, "inspect_console", lambda *a: "join")
        with self.assertRaises(SystemExit):
            self.complete()
        self.assertEqual((self.events, self.elapsed), ([], 0))

    def test_one_bounded_wait_for_the_offer_rechecks_live_state_each_poll(self):
        checks = []
        refresh = self.refresh
        def observe():
            refresh()
            checks.append(self.elapsed)
        self.refresh = observe
        self.frame = b""
        with self.assertRaises(SystemExit):
            self.complete()
        self.assertEqual(self.elapsed, 1200)
        self.assertGreaterEqual(len(set(checks)), 80)
        self.assertFalse(self.line or self.events)

    def test_missing_return_cannot_block_forever(self):
        self.answer["ERASE"] = b""
        original = select.select
        def poll(read, write, error, timeout):
            ready = original(read, write, error, 0)
            if timeout and not ready[0]:
                self.pause(timeout)
            return ready
        self.replace(recovery, "select", SimpleNamespace(select=poll))
        with self.assertRaises(SystemExit):
            self.complete()
        self.assertEqual(self.events, ["ERASE"])
        self.assertEqual(self.elapsed, 1200)
