"""Exercise run ownership and approval without an account or network."""
from contextlib import ExitStack, contextmanager, redirect_stderr
import hashlib
import importlib.util
import io
import ipaddress
import json
import os
import secrets
import shlex
import shutil
import subprocess
from pathlib import Path
import sys
import tempfile
import unittest
import zlib
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import netboot  # noqa: E402


def state(*entries):
    return {netboot.ADDRESSES[key]: value for key, value in entries}


# Ubuntu Lat15-{Fixed16,VGA16}.psf.gz. Only the 16 scan lines of the public text
# "Begin: Running /scripts/local-top ... Please unlock disk brain-crypt:".
# Each byte is one 8-pixel character row. Prefix and cursor vary independently.
UNLOCK_ROWS = {
    "Fixed16": (
        "78dadd92bd8ac3301084179142850b95e22a5757bb0c6231cb608ccb7b0015879ec3e4d96fa42871724975e5093cb396763f"
        "fd8afcb7e6df79ec5f6ff17013e7297614c87e8df75eec9a879a770d7ad6c3042f90206875346908d7bb7f41f00c912b44ee"
        "104d314701728e39c949951ef4e4559510cd1dc25f1564fa22295272d69845337288c0e24b8594e2cb229e812f3b3c034ebf"
        "a374087f211c0336593da514f8c21e943dee84702f7bad012166f4608418b714807e26704608c7ec8bc82a702c34d6713b97"
        "06d93a244c66844c81d9b3d71bc4fc659e2e57c837211385e350ce592176ae90a541ce128606192a04c74acc1b063b563250"
        "ea92e506193d62878c32ba0671e32bc475c84688dbee904fd483d50ac15a13b4eed17c091460ad90223146426a82acf58097"
        "7ab08b14a311f55142dc15336743029d64559bf340514db30cbce2069935f18a13d80d4933255b62a19acbc3fd9dc9f1e41e"
        "ded173fcb6b996a14787fe01a2ccf8019f6568cf"),
    "VGA16": (
        "78dacd93a18ec3300c86ad81a18041833d44d114d08709322a8e0aacd31e2dc8288f1030345c78a0aaee5f9aad9b4eba49a7"
        "031729b6f3c7feea3629d17f193311afae7aaafe40e4e9360ff72cdf02f80b1d19e6f2283890acb1bc40ba7551833a64dba3"
        "408e61c2a3a0abd558494bda3579f7238456481b1d8b465f00c9a5f81269af0a3feb9e5547a6594b83e8a84ab94016ea3dcc"
        "58465f488b9599d532a30dcd222c999c5964e9ccb16152676b8bca861dca0279a0816f263a145a34c1eb2c153234088704df"
        "05664bcacb1d1278d1b054481a297318494459962415922a441aa4f32900e23b64e7ad93c029fbb4413c20e15698c203c20f"
        "487015e2c277886b900110373c4358ec0592cc003959c2cb037202841927ca96efdf440081592106c88967d51e4fbb46915e"
        "94ceaa53af473df7aab1a7238ee40681161146817ca5d8c3e81451a8d3871ed1aadbae6f0bc3d38d0eefaefcbe66e44dc8bf"
        "80b89a316e420ba7a79ce91de473faa3bff80b2d9fcfc3"),
}


# Additional public text "Begin: Mounting root file system ... " before local-top.
MOUNT_ROWS = {
    "Fixed16": (
        "78dabdd0b10ac2400c06e07053861b32062727674791508e9f22f80ad2a9838fe074f4d94dcdb554c5d540e16ff3417f42f4"
        "efe1af9059df448d1dfc9186c413b714034ab4208aec883e909d7550ba1b06d1e14c839923652383893d02a1e7d11130561e"
        "7b1a814a9519be41c5353a39f27fddfc9330fa79f5ea042a28d210a677541a9ae888a34c0d95d38c10e8b4a2421959ca82f6"
        "0c5dd07e83d221ad0816e832235b9117df61eea4aa540d1d5e9740eee075cd3249d7f90992650b1477a4f5b49b499b6c3ff2"
        "e6e509a5cc31a4"),
    "VGA16": (
        "78daadd2ad8ec4201405e0a346558cbca20f816a107d18c40635ba5971b2cf567515baaa8fb0d954ae206468611b66b32336"
        "1912c209f9b8fc04e0552d029207cdfd2a65ea0a2bb6a6d27c415fb99b8a0c6e22359d6867a9993278c32fc4c9ae1931acd1"
        "ae135632c25921a88cfc3c103548aeb668f0467cc0a46ab0892834274da5523a90fe20bf232792e0d499b414343f2257d10c"
        "abd6cc0d92bf50a7dd89f4444345c38e8e330dba40f2734472dcb7e3e4fbd1131bd9631bc77cbb0ff6d403015df3fe6dc6a5"
        "c9e1497e58f1fe24e3fb7fbfe00ef40f6eab"),
}


def unlock_screen(font="Fixed16", prefix="", cursor=False):
    rows = zlib.decompress(bytes.fromhex(UNLOCK_ROWS[font]))
    mount = zlib.decompress(bytes.fromhex(MOUNT_ROWS[font])) if prefix == "mount" else b""
    frame = bytearray(1280*800*2)
    for y in range(16):
        line = rows[y*69:(y+1)*69]
        if mount:
            line = mount[y*37:(y+1)*37] + line
        elif not prefix:
            line = line[-31:]
        if cursor and y >= 14:
            line += b"\x00\xff"
        for x, bits in enumerate(line):
            offset = ((784 + y)*1280 + x*8)*2
            for pixel in range(8):
                if bits & (128 >> pixel):
                    frame[offset + 2*pixel:offset + 2*pixel + 2] = b"\xff\xff"
    return bytes(frame)


def qr_screen(*frames):
    from PIL import Image
    import zxingcpp as z

    screen = Image.new("L", (1280, 800))
    for i, frame in enumerate(frames):
        code = z.create_barcode(frame, z.BarcodeFormat.QRCode)
        tile = Image.fromarray(z.write_barcode_to_image(code, scale=5))
        screen.paste(tile, (i*640, 0))
    return Image.merge("LA", (screen, screen)).tobytes()  # Black or white BGR16 pixels.


UNLOCK_TOOLS = shutil.which("age") and shutil.which("age-keygen") and importlib.util.find_spec("PIL")
INSPECT_TOOLS = UNLOCK_TOOLS and importlib.util.find_spec("zxingcpp")


class RunFixture(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.run = Path(self.temp.name)
        self.ledger = {
            "run_id": "test", "project": "trial", "method": "terraform-netboot",
            "stage": "planned", "server_type": "cpx42", "location": "hel1",
            "owner_ssh_public_key": "ssh-ed25519 PUBLIC",
            "initial_inventory": {}, "write_pending": "apply",
        }
        labels = {"brain-run": "test"}
        self.live = {
            "firewall": [{"id": 20, "name": "brain-test", "labels": labels, "rules": [],
                          "applied_to": [{"type": "server", "server": {"id": 10}}]}],
            "ssh_key": [{"id": 30, "name": "brain-test", "labels": labels,
                         "public_key": "ssh-ed25519 PUBLIC"}],
            "server": [{"id": 10, "name": "brain-test", "labels": labels, "iso": None,
                        "server_type": {"name": "cpx42"}, "location": {"name": "hel1"},
                        "volumes": [], "private_net": [], "backup_window": None,
                        "load_balancers": [], "placement_group": None, "rescue_enabled": False,
                        "image": {"name": "debian-13"},
                        "public_net": {"floating_ips": [], "firewalls": [{"id": 20, "status": "applied"}],
                                       "ipv4": {"id": 41, "ip": "192.0.2.1"},
                                       "ipv6": {"id": 42, "ip": "2001:db8::/64"}}}],
            "primary_ip": [{"id": ident, "type": family, "ip": addr, "assignee_type": "server",
                            "assignee_id": 10, "auto_delete": True} for ident, family, addr in
                           [(41, "ipv4", "192.0.2.1"), (42, "ipv6", "2001:db8::")]],
            "volume": [], "image": [],
        }
        self.state = state(("server", 10), ("firewall", 20), ("ssh_key", 30))


class GuestSetup(unittest.TestCase):
    """Run the exact sudo payload with isolated fake guest paths and executable boundaries."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.boot = "0c17d663-493f-49ce-964d-88f347a69a66"
        self.marker = json.dumps(dict(run_id="test", server_id=10, disk_serial="HC-123", disk_bytes=343597383680))
        self.api = secrets.token_hex().encode()
        self.frame = b"TOGETHER_API_KEY=" + self.api + b"\n"
        (self.root / "boot").write_text(self.boot)
        (self.root / "marker").write_text(self.marker)
        (self.root / "expected").write_text(hashlib.sha256(self.api + b"\n").hexdigest())
        (self.root / "service").write_text("inactive")
        for name in ("systemctl", "pgrep", "bash"):
            program = self.root / name
            program.write_text("#!" + sys.executable + "\n" + """
from pathlib import Path
import hashlib, re, sys
root = Path(__file__).parent
if sys.argv[0].endswith("systemctl"):
    if sys.argv[1] == "show":
        print((root / "service").read_text())
    else:
        assert sys.argv[1:3] == ["is-active", "--quiet"]
        sys.exit(int((root / "failed-service").exists()))
elif sys.argv[0].endswith("pgrep"):
    assert sys.argv[1] == "-f"
    if (root / "broken-scan").exists():
        sys.exit(2)
    process = root / "process"
    sys.exit(0 if process.exists() and re.search(sys.argv[2], process.read_text()) else 1)
elif sys.argv[1].endswith("/scripts/setup-brain.sh"):
    assert len(sys.argv) == 2
    provider = root / "provider.env"
    data = sys.stdin.buffer.read()
    if provider.exists():
        assert not data
    else:
        assert hashlib.sha256(data).hexdigest() == (root / "expected").read_text()
        provider.write_text("preserved")
    (root / "started").touch()
    sys.exit(int((root / "interrupted").exists()))
else:
    assert sys.argv[1].endswith("/scripts/check-together.sh") and sys.argv[2:] == ["--check-config"]
    sys.exit(int((root / "failed-config").exists()))
""")
            program.chmod(0o700)

    def execute(self, frame):
        source = ROOT / "scripts/netboot_guest_setup.py"
        self.assertTrue(source.exists(), "Missing the non-interactive privileged setup guard")
        program = source.read_text()
        for path, substitute in (("/proc/sys/kernel/random/boot_id", "boot"), ("/etc/brain-netboot.json", "marker"),
                                 ("/opt/brain-setup", ""), ("/etc/personal-ai", "")):
            program = program.replace(path, str(self.root / substitute))
        return subprocess.run([sys.executable, "-I", "-c", program, self.boot, self.marker],
                              input=frame, capture_output=True, timeout=10, env={"PATH": str(self.root)})

    def test_unconsumed_password_or_invalid_frame_cannot_reach_setup(self):
        for frame in (b"", self.api + b"\n", self.frame.strip(), self.frame + b"extra", b"2"*48 + b"\n" + self.frame,
                      b"TOGETHER_API_KEY=bad key\n", self.frame + b"\n", b"TOGETHER_API_KEY=\n"):
            result = self.execute(frame)
            self.assertEqual(result.returncode, 78 if frame == b"TOGETHER_API_KEY=\n" else 1)
            self.assertNotIn(self.api, result.stdout + result.stderr)
            self.assertFalse((self.root / "started").exists())

    def test_busy_guest_failed_scan_changed_identity_or_boot_cannot_reach_setup(self):
        cases = [("boot", "another"), ("marker", "{}"), ("service", "active"), ("broken-scan", ""),
                 ("process", "bash /opt/brain-setup/scripts/first-boot.sh"),
                 ("process", "/bin/bash scripts/setup-brain.sh"), ("process", "tailscale up --hostname=ai-brain")]
        for name, value in cases:
            with self.subTest(name=name, value=value):
                target = self.root / name
                previous = target.read_bytes() if target.exists() else None
                target.write_text(value.replace("/opt/brain-setup", str(self.root)))
                self.assertNotEqual(self.execute(self.frame).returncode, 0)
                self.assertFalse((self.root / "started").exists())
                if previous is None:
                    target.unlink()
                else:
                    target.write_bytes(previous)

    def test_recheck_rejects_numerically_equal_markers_of_a_different_type(self):
        expected = json.loads(self.marker) | {"server_id": 1}
        self.marker = json.dumps(expected)
        for change in ({"server_id": True}, {"server_id": 1.0}, {"disk_bytes": 343597383680.0}):
            with self.subTest(change=change):
                (self.root / "marker").write_text(json.dumps(expected | change))
                self.assertEqual(self.execute(b"TOGETHER_API_KEY=\n").returncode, 1)
                self.assertEqual(self.execute(self.frame).returncode, 1)
        self.assertFalse((self.root / "started").exists())

    def test_unknown_provider_path_is_not_a_request_for_a_key(self):
        (self.root / "provider.env").mkdir()
        self.assertEqual(self.execute(b"TOGETHER_API_KEY=\n").returncode, 1)
        self.assertFalse((self.root / "started").exists())

    def test_retry_after_saved_provider_preserves_it_until_every_check_succeeds(self):
        (self.root / "service").write_text("failed")
        frame = self.frame
        for failure in ("interrupted", "failed-config", "failed-service"):
            stop = self.root / failure
            stop.touch()
            self.assertNotEqual(self.execute(frame).returncode, 0)
            self.assertTrue((self.root / "provider.env").exists())
            self.assertFalse((self.root / ".complete").exists())
            stop.unlink()
            frame = b"TOGETHER_API_KEY=another\n" if failure == "interrupted" else b"TOGETHER_API_KEY=\n"
        finished = self.execute(frame)
        self.assertEqual(finished.returncode, 0, finished.stderr)
        self.assertEqual((self.root / "provider.env").read_text(), "preserved")
        self.assertTrue((self.root / ".complete").is_file())


class Lifecycle(RunFixture):
    def test_timeout_then_matching_live_state_never_buys_again(self):
        netboot.reconcile(self.ledger, self.live, self.state)
        self.assertEqual(self.ledger["server_id"], 10)
        self.assertEqual(self.ledger["ipv4_id"], 41)
        self.assertEqual(ipaddress.ip_network(self.ledger["ipv6_network"]).prefixlen, 64)
        self.assertEqual(self.ledger["stage"], "created")
        self.assertFalse(self.ledger["write_pending"])

    def test_missing_state_recovers_only_proven_id(self):
        self.ledger.update(server_id=10, firewall_id=20, ssh_key_id=30)
        self.assertEqual(netboot.reconcile(self.ledger, self.live, {}),
                         self.state)
        self.ledger.pop("server_id")
        with self.assertRaises(SystemExit):
            netboot.reconcile(self.ledger, self.live, {})

    def test_ambiguous_or_changed_ownership_and_attachments(self):
        for change in ("volume", "extra-firewall-user", "wrong-id", "extra-ip"):
            with self.subTest(change=change):
                from copy import deepcopy
                live = deepcopy(self.live)
                if change == "volume":
                    live["server"][0]["volumes"] = [99]
                elif change == "extra-firewall-user":
                    live["firewall"][0]["applied_to"].append({"type": "server", "server": {"id": 11}})
                elif change == "wrong-id":
                    live["ssh_key"][0]["id"] += 1
                else:
                    live["primary_ip"].append(dict(live["primary_ip"][0], id=50))
                with self.assertRaises(SystemExit):
                    netboot.reconcile(dict(self.ledger), live, self.state)

    def test_replacement_and_unknown_address_rejected(self):
        for actions in (["create", "delete"], ["delete", "create"], ["delete"], ["update"]):
            with self.subTest(actions=actions), self.assertRaises(SystemExit):
                netboot.review_changes([{"address": netboot.ADDRESSES["server"],
                                         "change": {"actions": actions, "before": {"id": "10"}}}],
                                       self.state, destroy=False)

    def test_project_binding_rejects_different_token(self):
        with patch.dict(os.environ, {"HCLOUD_TOKEN": "one", "HCLOUD_CONTEXT": ""}):
            self.ledger["project_binding"] = netboot.binding("test")
        with patch.dict(os.environ, {"HCLOUD_TOKEN": "two", "HCLOUD_CONTEXT": ""}), self.assertRaises(SystemExit):
            netboot.check_project(self.ledger)

    def test_recovery_progress_is_preserved(self):
        self.ledger["stage"] = "disk-approved"
        netboot.reconcile(self.ledger, self.live, self.state)
        self.assertEqual(self.ledger["stage"], "disk-approved")


class Prices(unittest.TestCase):
    def test_shared_price_selects_gross_server_and_ipv4_at_one_location(self):
        from decimal import Decimal

        def rates(amount):
            return [{"location": "hel1", "price_monthly": {"gross": amount}}]

        catalog = {"currency": "EUR", "server_types": [{"id": 4, "prices": rates("7.21")}],
                   "primary_ips": [{"type": "ipv4", "prices": rates("0.54")}]}
        with patch.object(netboot.hetzner, "hcloud", return_value={"pricing": catalog}):
            self.assertEqual(netboot.hetzner.monthly_prices(4, "hel1"),
                             (Decimal("7.21"), Decimal("0.54"), "EUR"))


class ProvisioningFixture(RunFixture):
    """Use the real parser, renderer, ledger and lock with fake external commands."""
    PUBLIC = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIO5+LPS4Xj7gM3NmdCnN8F6drsTBHnV+IMyKLc1f1nHq"

    def setUp(self):
        super().setUp()
        from copy import deepcopy

        self.baseline = {kind: [] for kind in self.live}
        self.baseline.update(network=[], floating_ip=[], load_balancer=[])
        self.created = deepcopy(self.baseline) | self.live
        self.created["ssh_key"][0]["public_key"] = self.PUBLIC
        self.inventory = dict(self.baseline)
        self.ids = {}
        self.plans = []
        self.applied = []
        self.amount = "9.75"
        self.timeout_next_apply = False
        self.parent = self.run
        self.run = self.parent / "new private run"
        self.pub = self.parent / "owner.pub"
        self.pub.write_text(self.PUBLIC + " owner\n")
        self.first = ["--run-id", "test", "--project", "trial", "--ssh-public-key", str(self.pub),
                      "--recipient", "age1" + "q" * 58, "--identity", str(self.parent / "identity")]
        self.real_tf = netboot.tf
        context = ExitStack()
        self.addCleanup(context.close)
        context.enter_context(patch.dict(os.environ, {"HCLOUD_TOKEN": "test-only", "HCLOUD_CONTEXT": ""}))
        context.enter_context(patch.object(netboot.recovery, "preflight"))
        context.enter_context(patch.object(netboot.hetzner, "hcloud", side_effect=self.hcloud))
        context.enter_context(patch.object(netboot, "tf", side_effect=self.terraform))
        self.old_umask = os.umask(0o077)
        self.addCleanup(os.umask, self.old_umask)

    def hcloud(self, command, path, *args):
        if command == "server-type" and path == "describe":
            return {"name": "cpx42", "cores": 8, "memory": 16, "disk": 320, "id": 4,
                    "architecture": "x86", "locations": [{"name": "hel1", "available": True}]}
        if path == "/pricing":
            def rates(amount):
                return [{"location": "hel1", "price_monthly": {"gross": amount}}]
            return {"pricing": {"currency": "EUR", "server_types": [{"id": 4, "prices": rates(self.amount)}],
                                "primary_ips": [{"type": "ipv4", "prices": rates("0.55")}]}}
        self.assertEqual(command, "api")
        plural = path.split("?")[0][1:]
        return {plural: self.inventory[plural[:-1]], "meta": {"pagination": {"next_page": None}}}

    def terraform(self, run, cmd, *flags, journal=None):
        import json
        provider = run / "tf-data/providers/test-platform/hcloud"
        if cmd == "init":
            self.assertIn("-lockfile=readonly", flags)
            provider.parent.mkdir(parents=True, exist_ok=True)
            provider.write_bytes(b"complete package")
        elif cmd == "validate":
            if not provider.exists() or provider.read_bytes() != b"complete package":
                raise SystemExit("Missing or incomplete provider for this platform")
        elif cmd == "plan":
            self.assertIn("-lock-timeout=10s", flags)
            self.plans.append("destroy" if "-destroy" in flags else "apply")
            variables = json.loads((run / "inputs.json").read_text())
            self.plan = {"complete": True, "variables": {k: {"value": v} for k, v in variables.items()},
                         "resource_changes": []}
            for addr in netboot.ADDRESSES.values():
                existing = self.ids.get(addr)
                if "-destroy" in flags and not existing:
                    continue
                action = "delete" if "-destroy" in flags else "no-op" if existing else "create"
                before = {"id": str(existing)} if existing else None
                self.plan["resource_changes"].append({"address": addr, "change": {"actions": [action], "before": before}})
            (run / "review.tfplan").write_text(json.dumps(self.plan) + f"\n{len(self.plans)}")
        elif cmd == "apply":
            self.assertEqual(flags[-1], str(run / "review.tfplan"))
            ledger = netboot.recovery.load_ledger(run)
            self.assertEqual(ledger["write_pending"], self.plans[-1])
            self.assertNotIn("review", ledger)
            self.applied.append((run / "review.tfplan").read_bytes())
            if self.plans[-1] == "destroy":
                self.ids, self.inventory = {}, dict(self.baseline)
            elif self.timeout_next_apply:
                self.timeout_next_apply = False
                raise SystemExit("Timed out")
            else:
                self.ids, self.inventory = dict(self.state), self.created
        elif cmd == "show" and len(flags) == 1:
            return json.dumps({"values": {"root_module": {"resources": [
                {"address": addr, "mode": "managed", "values": {"id": str(number)}} for addr, number in self.ids.items()
            ]}}})
        elif cmd == "show":
            return json.dumps(self.plan)
        elif cmd == "import":
            addr, value = flags[-2:]
            self.assertEqual(int(value), self.state[addr])
            self.ids[addr] = int(value)
        else:
            self.fail((cmd, flags))
        return ""

    def cli(self, action, *flags):
        import contextlib
        import io

        output = io.StringIO()
        with patch.object(sys, "argv", ["netboot.py", action, str(self.run), *flags]), contextlib.redirect_stdout(output):
            netboot.main()
        return output.getvalue()

    def approve(self):
        return netboot.recovery.load_ledger(self.run)["review"]["code"]

    def awaiting_boot(self, stage="disk-approved"):
        self.cli("plan", *self.first)
        self.cli("apply", "--approve", self.approve())
        ledger = netboot.recovery.load_ledger(self.run)
        ledger.update(stage=stage, disk_serial="HC-123", disk_bytes=343597383680)
        netboot.recovery.write_ledger(self.run, ledger)
        self.inventory["server"][0]["status"] = "off"


class Cli(ProvisioningFixture):
    def test_only_requested_resume_credential_survives_parsing(self):
        self.awaiting_boot()
        together, enrollment = secrets.token_hex(), secrets.token_hex()
        for action, step in [("plan", ""), ("status", ""), ("apply", ""), ("destroy", ""),
                             ("resume", "together"), ("resume", "verify-server"), ("resume", "pairing"), ("resume", "enroll"),
                             ("resume", "inspect-console")]:
            os.environ.update(TOGETHER_API_KEY=together, TS_AUTHKEY=enrollment)
            flags = ["--step", step] if step else (["--approve", "unused"] if action == "apply" else [])
            with self.subTest(action=action, step=step), patch.object(netboot, "operate") as operate:
                self.cli(action, *flags)
                self.assertFalse("TOGETHER_API_KEY" in os.environ or "TS_AUTHKEY" in os.environ)
                args = operate.call_args.args[1]
                self.assertTrue(getattr(args, "together_api_key", None) == (together if step == "together" else None))
                self.assertTrue(getattr(args, "ts_authkey", None) == (enrollment if step == "enroll" else None))

    def test_ask_key_only_selects_one_credential_step_without_browser(self):
        self.awaiting_boot()
        with patch.object(netboot, "operate") as operate, redirect_stderr(io.StringIO()):
            for step in ("enroll", "together"):
                try:
                    self.cli("resume", "--step", step, "--ask-key")
                except SystemExit:
                    self.fail(f"Missing private entry for {step}")
                self.assertTrue(operate.call_args.args[1].ask_key)
            operate.reset_mock()
            for flags in (["--step", "enroll", "--browser"], ["--step", "together", "--browser"],
                          ["--step", "enroll", "--step", "together"], ["--step", "verify-server"],
                          ["--step", "pairing"], ["--step", "recover"]):
                with self.subTest(flags=flags), self.assertRaises(SystemExit):
                    self.cli("resume", *flags, "--ask-key")
            operate.assert_not_called()

    def test_resume_after_poweroff_requires_guest_proof(self):
        self.awaiting_boot()
        status = json.loads(self.cli("status"))
        self.assertEqual(status.get("power"), "off")
        self.assertEqual(status["stage"], "disk-approved")
        with self.assertRaisesRegex(SystemExit, "running"):
            self.cli("resume", "--step", "verify-guest")
        self.assertEqual(netboot.recovery.load_ledger(self.run)["stage"], "disk-approved")
        self.assertEqual(len(self.applied), 1)

    def test_resume_after_unlock_skips_installer(self):
        self.awaiting_boot("installed")
        self.inventory["server"][0]["status"] = "running"
        with self.assertRaisesRegex(SystemExit, "console"):
            self.cli("resume", "--step", "verify-guest")
        self.assertEqual(netboot.recovery.load_ledger(self.run)["stage"], "recheck-pending")
        self.assertEqual(len(self.applied), 1)

    def test_optical_ledger_stays_on_optical_path(self):
        self.run.mkdir(mode=0o700)
        netboot.recovery.write_ledger(self.run, dict(method="optical", server_id=101))
        with self.assertRaisesRegex(SystemExit, "optical"):
            self.cli("status")
        self.assertEqual(self.applied, [])
        self.assertEqual(netboot.recovery.load_ledger(self.run), dict(method="optical", server_id=101))

    def pending_fixture(self):
        import hashlib
        self.awaiting_boot("receipt-pending")
        self.inventory["server"][0]["status"] = "running"
        identity = self.parent / "identity"
        subprocess.run(["age-keygen", "-o", str(identity)], check=True, capture_output=True)
        recipient = subprocess.check_output(["age-keygen", "-y", str(identity)], text=True).strip()
        ledger = netboot.recovery.load_ledger(self.run)
        marker = dict(run_id="test", server_id=10, disk_serial="HC-123", disk_bytes=343597383680)
        payload = dict(marker, version=1, luks_password="1"*48, admin_password="2"*48, receipt="3"*40)
        cipher = netboot.recovery.age(["-r", recipient], json.dumps(payload).encode())
        ledger.update(recipient=recipient, recovery_sha256=hashlib.sha256(cipher).hexdigest())
        binding = netboot.recovery.inventory_binding(ledger, "HC-123", 343597383680)
        ledger["offer_sha256"] = hashlib.sha256(netboot.recovery.OFFER + binding + cipher).hexdigest()
        primary = self.run / ("recovery-" + ledger["recovery_sha256"] + ".age")
        backup = self.parent / "offsite.age"
        for path in (primary, backup):
            netboot.recovery.save_copy(path, cipher)
        ledger["backup_file"] = str(backup)
        netboot.recovery.write_ledger(self.run, ledger)
        ip, pin = "100.64.0.8", "SHA256:ZkAslGjFiUHdGf/WUL8rQvkib4PTvQatUV0OUQSncCA"
        scan = "100.64.0.8 ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIAABAgMEBQYHCAkKCwwNDg8QERITFBUWFxgZGhscHR4f"
        ancestry = [{"type": "disk", "serial": "HC-123", "size": 343597383680}]
        for kind in ("part", "crypt", "lvm"):
            ancestry = [{"type": kind, "children": ancestry}]
        facts = dict(marker=marker, instance="10", dmi="10", os="ubuntu", version="24.04", arch="x86_64",
                     root=ancestry, hostname="ai-brain", ip=ip, ssh_listeners=[ip + ":22"],
                     storage=True, complete=False, setup="inactive",
                     boot_id="0c17d663-493f-49ce-964d-88f347a69a66")
        for name, source in (("ssh-keyscan", "print(" + repr(scan) + ")"),
                             ("ssh", "import os,sys\nfrom pathlib import Path\n"
                              "assert 'StrictHostKeyChecking=yes' in sys.argv and 'ForwardAgent=no' in sys.argv\n"
                              "assert 'IdentitiesOnly=yes' in sys.argv and '-i' in sys.argv\n"
                              "assert Path(sys.argv[sys.argv.index('-i') + 1]).read_text().strip() == " + repr(self.PUBLIC) + "\n"
                              "assert 'HCLOUD_TOKEN' not in os.environ and 'brainadmin@100.64.0.8' in sys.argv\n"
                              "assert sys.stdin.read() == '2'*48 + chr(10)\n"
                              "filename = 'endpoint' if 'openssl x509' in sys.argv[-1] else 'facts'\n"
                              "print(Path(__file__).with_name(filename).read_text())")):
            path = self.parent / name
            path.write_text("#!" + sys.executable + "\n" + source)
            path.chmod(0o700)
        return facts, ip, pin, marker, primary, backup, cipher

    @unittest.skipUnless(shutil.which("age") and shutil.which("age-keygen"), "age tools required")
    def test_pending_receipt_reconciles_only_with_authenticated_installed_guest_and_two_copies(self):
        facts, ip, pin, marker, primary, backup, cipher = self.pending_fixture()
        endpoint = ["--step", "verify-guest", "--ip", ip, "--ssh-pin", pin]
        with patch.dict(os.environ, {"PATH": str(self.parent) + os.pathsep + os.environ["PATH"]}):
            record = self.parent / "facts"
            for field, mismatch in (("instance", "11"), ("dmi", "11"), ("os", "debian"), ("version", "22.04"),
                                    ("marker", dict(marker, disk_bytes=1)), ("root", []), ("storage", False),
                                    ("root", [{"type": "disk"}]), ("hostname", "stranger"), ("ssh_listeners", ["0.0.0.0:22"])):
                record.write_text(json.dumps(facts | {field: mismatch}))
                with self.subTest(field=field), self.assertRaises(SystemExit):
                    self.cli("resume", *endpoint)
                self.assertEqual(netboot.recovery.load_ledger(self.run)["stage"], "receipt-pending")
            record.write_text(json.dumps(facts))
            backup.unlink()
            with self.assertRaises(SystemExit):
                self.cli("resume", *endpoint)
            os.link(primary, backup)
            with self.assertRaises(SystemExit):
                self.cli("resume", *endpoint)
            backup.unlink()
            netboot.recovery.save_copy(backup, cipher)
            with self.assertRaises(SystemExit):
                self.cli("resume", *endpoint[:-1], "SHA256:" + "A"*43)
            self.cli("resume", *endpoint)
            self.assertEqual(netboot.recovery.load_ledger(self.run)["stage"], "installed")
            self.cli("resume", "--step", "verify-guest")
            self.assertEqual(len(self.applied), 1)

    def console_fixture(self, stage):
        from contextlib import nullcontext
        from unittest.mock import Mock

        self.facts, self.ip, self.pin, _, self.primary, self.backup, self.cipher = self.pending_fixture()
        ledger = netboot.recovery.load_ledger(self.run)
        binding = hashlib.sha256(json.dumps(["test", 10, "HC-123", 343597383680, ledger["recipient"]],
                                           separators=(",", ":")).encode()).digest()
        self.frame = b"BRAIN-NETBOOT/1 " + binding + self.cipher
        self.digest = hashlib.sha256(self.frame).hexdigest()
        if stage == "created":
            for field in ("disk_serial", "disk_bytes", "offer_sha256", "recovery_sha256", "backup_file"):
                ledger.pop(field)
            self.primary.unlink()
            self.backup.unlink()
        netboot.recovery.write_ledger(self.run, ledger | {"stage": stage})
        self.server = self.inventory["server"][0]
        self.keys = []
        self.console = Mock(size=(1280, 800))
        self.console.press.side_effect = self.keys.append

        def cloud(command, path, *args, **kwargs):
            if command == "server":
                self.assertEqual(args, (10,))
                if path == "poweron":
                    self.assertEqual((self.server["status"], kwargs), ("off", {"action": True}))
                    self.server["status"] = "running"
                    return
                self.assertEqual(path, "request-console")
                return {"wss_url": "wss://private.invalid"}
            if path == "/servers/10":
                return {"server": self.server}
            if path == "/firewalls/20":
                return {"firewall": self.inventory["firewall"][0]}
            return self.hcloud(command, path, *args)

        context = ExitStack()
        self.addCleanup(context.close)
        context.enter_context(patch.object(netboot.hetzner, "hcloud", side_effect=cloud))
        context.enter_context(patch.object(netboot.mac_prompt, "launch", side_effect=AssertionError("Terminal")))
        module = netboot.postboot.installer_console
        context.enter_context(patch.object(module, "connection", return_value=nullcontext(self.console)))
        self.qr = context.enter_context(patch.object(module, "read_qr", return_value=self.frame))

    @unittest.skipUnless(shutil.which("age") and shutil.which("age-keygen"), "age tools required")
    def test_private_preview_and_receipt_are_bound_to_the_same_live_offer(self):
        self.console_fixture("created")
        preview = json.loads(self.cli("resume", "--step", "inspect-disk"))
        self.assertEqual(preview, dict(project="trial", run_id="test", server_id=10,
                                       disk_serial="HC-123", disk_bytes=343597383680, offer_sha256=self.digest))
        self.assertFalse(any(self.run.rglob("*.age")) or self.backup.exists() or self.keys)
        self.assertEqual(netboot.recovery.load_ledger(self.run)["stage"], "created")
        receipt = ("--step", "recover", "--backup", str(self.backup), "--approve-disk", self.digest)
        # A different, still decryptable offer for the same disk cannot inherit approval.
        ledger = netboot.recovery.load_ledger(self.run)
        plain = netboot.recovery.age(["-d", "-i", ledger["identity_file"]], self.cipher)
        other = self.frame[:-len(self.cipher)] + netboot.recovery.age(["-r", ledger["recipient"]], plain)
        self.qr.return_value = other
        with self.assertRaises(SystemExit):
            self.cli("resume", *receipt)
        self.assertFalse(any(self.run.rglob("*.age")) or self.backup.exists() or self.keys)
        self.qr.return_value = self.frame
        with patch.object(netboot.mac_prompt, "require_owner_tty", side_effect=SystemExit("owner only")), \
                self.assertRaisesRegex(SystemExit, "owner only"):
            self.cli("resume", *receipt)
        self.assertFalse(self.keys)
        with patch.object(netboot.recovery, "confirm_disk", return_value=True) as confirm:
            self.qr.side_effect = [self.frame, other]
            with self.assertRaises(SystemExit):
                self.cli("resume", *receipt)
            self.assertEqual(self.keys, [])
            self.qr.side_effect = [self.frame, self.frame, b"BRAIN-ACCEPTED/1 " + self.digest.encode()]
            output = self.cli("resume", *receipt)
            self.assertEqual(confirm.call_count, 2)
            self.assertEqual(confirm.call_args.args[0], preview)
        self.assertEqual(self.keys, [ord("x"), *[ord("3")]*40, 65293])
        self.assertEqual(netboot.recovery.load_ledger(self.run)["stage"], "disk-approved")
        self.assertEqual(self.primary.read_bytes(), self.cipher)
        self.assertEqual(self.backup.read_bytes(), self.cipher)
        for field in ("receipt", "luks_password", "admin_password"):
            self.assertNotIn(json.loads(plain)[field], output)

    @unittest.skipUnless(shutil.which("age") and shutil.which("age-keygen"), "age tools required")
    def test_preview_rejects_wrong_recipient_and_changed_disk_or_cloud(self):
        self.console_fixture("created")
        for frame in (self.frame[:-10], b"BRAIN-NETBOOT/1 " + bytes(32) + self.cipher):
            self.qr.return_value = frame
            with self.assertRaises(SystemExit):
                self.cli("resume", "--step", "inspect-disk")
        self.qr.return_value = self.frame
        with patch.dict(self.server, volumes=[11]), self.assertRaises(SystemExit):
            self.cli("resume", "--step", "inspect-disk")
        with patch.dict(os.environ, BRAIN_RECOVERY_SERVER_ID="11"), self.assertRaises(SystemExit):
            self.cli("resume", "--step", "inspect-disk")
        Path(netboot.recovery.load_ledger(self.run)["identity_file"]).write_bytes(b"invalid")
        with self.assertRaises(SystemExit):
            self.cli("resume", "--step", "inspect-disk")
        self.assertFalse(any(self.run.rglob("*.age")) or self.backup.exists() or self.keys)

    @unittest.skipUnless(shutil.which("age") and shutil.which("age-keygen"), "age tools required")
    def test_pending_ack_requires_the_original_digest_and_never_replays(self):
        self.console_fixture("receipt-pending")
        self.qr.return_value = b"BRAIN-ACCEPTED/1 " + self.digest.encode()
        flags = ("--step", "recover", "--backup", str(self.backup), "--approve-disk")
        with self.assertRaises(SystemExit):
            self.cli("resume", *flags, "f"*64)
        self.assertEqual(netboot.recovery.load_ledger(self.run)["stage"], "receipt-pending")
        self.cli("resume", *flags, self.digest)
        self.assertEqual(netboot.recovery.load_ledger(self.run)["stage"], "disk-approved")
        self.assertEqual(self.keys, [])

    def test_disk_flags_require_one_exact_explicit_recovery_approval(self):
        from contextlib import redirect_stderr
        import io

        self.awaiting_boot("created")
        self.inventory["server"][0]["status"] = "running"
        backup = ("--backup", str(self.parent / "backup.age"))
        approve = ("--approve-disk", "e"*64)
        for step, flags in (("recover", backup), ("recover", approve), ("recover", ("--backup", "x", *approve)),
                            ("recover", (*backup, "--approve-disk", "e"*63)), ("recover", (*backup, "--approve", "e"*64)),
                            ("recover", backup + approve + approve), ("recover", backup + backup + approve),
                            ("recover", ("--step", "recover", *backup, *approve)), ("recover", ("--ip", "100.64.0.1")),
                            ("inspect-disk", backup + approve), ("unlock-console", approve),
                            ("inspect-console", ("--ask-key",)), ("inspect-console", ("--browser",)),
                            ("inspect-console", backup + approve), ("inspect-console", ("--ip", "100.64.0.8")),
                            ("inspect-disk", ("--browser",)), ("unlock-console", ("--ssh-pin", "x"))):
            with self.subTest(step=step, flags=flags), patch.object(netboot, "tf", side_effect=AssertionError), \
                    redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                self.cli("resume", "--step", step, *flags)

    def power_on(self):
        self.server["status"] = "off"
        self.cli("resume", "--step", "power-on")

    def assert_inspection(self, expected):
        before = netboot.recovery.load_ledger(self.run)
        with redirect_stderr(io.StringIO()) as errors:
            try:
                output = self.cli("resume", "--step", "inspect-console")
            except SystemExit:
                self.fail(f"Missing passive console signal {expected}")
        self.assertEqual((output, errors.getvalue()), (expected + "\n", ""))
        self.assertEqual(netboot.recovery.load_ledger(self.run), before | {"power": "running"})

    def assert_signal(self, pixels, expected):
        self.console.frame.reset_mock()
        self.console.frame.return_value = pixels
        self.keys.clear()
        self.assert_inspection(expected)
        self.console.frame.assert_called_once_with(800, complete=True)
        self.assertEqual(self.keys, [])

    @contextmanager
    def rfb(self, size, *frames):
        from contextlib import nullcontext
        import struct
        from unittest.mock import Mock

        module = netboot.postboot.installer_console
        socket = Mock()
        header = b"RFB 003.008\n\x01\x01" + bytes(4) + struct.pack(">HH", *size) + bytes(20)
        socket.recv.side_effect = [header, *frames]
        with patch.object(module, "connection", return_value=nullcontext(module.Console(socket))):
            yield socket
        self.assertFalse(any(call.args[0][0] == 4 for call in socket.send.call_args_list))

    @unittest.skipUnless(UNLOCK_TOOLS, "age tools and Pillow required")
    def test_inspect_console_waits_without_requesting_pixels_at_early_boot_sizes(self):
        self.console_fixture("disk-approved")
        self.power_on()
        for size in ((720, 400), (1024, 768)):
            with self.subTest(size=size), self.rfb(size) as socket:
                self.assert_inspection("waiting")
                with self.assertRaises(SystemExit):
                    self.cli("resume", "--step", "unlock-console")
                self.assertFalse(any(call.args[0][0] == 3 for call in socket.send.call_args_list))
        self.assertEqual(netboot.recovery.load_ledger(self.run)["unlock_console"], "armed")

    @unittest.skipUnless(UNLOCK_TOOLS, "age tools and Pillow required")
    def test_unsupported_console_size_stops_before_pixels_or_input(self):
        self.console_fixture("disk-approved")
        self.power_on()
        for step in ("inspect-console", "unlock-console"):
            with self.subTest(step=step), self.rfb((1280, 720)) as socket:
                with self.assertRaisesRegex(SystemExit, "Unrecognized console"):
                    self.cli("resume", "--step", step)
                self.assertFalse(any(call.args[0][0] == 3 for call in socket.send.call_args_list))
                self.assertEqual(netboot.recovery.load_ledger(self.run)["unlock_console"], "armed")

    @unittest.skipUnless(INSPECT_TOOLS, "age tools, Pillow and zxing-cpp required")
    def test_inspect_console_offer_is_verified_without_saving_or_acknowledging(self):
        self.console_fixture("created")
        files = set(self.run.rglob("*"))
        self.assert_signal(qr_screen(), "waiting")
        self.assert_signal(qr_screen(self.frame), "offer")
        for wrong in (b"BRAIN-NETBOOT/1 " + bytes(32) + self.cipher, self.frame[:-8]):
            self.console.frame.return_value = qr_screen(wrong)
            with self.assertRaises(SystemExit):
                self.cli("resume", "--step", "inspect-console")
        self.assertEqual(set(self.run.rglob("*")), files)
        self.assertFalse(self.backup.exists() or self.keys)

    @unittest.skipUnless(INSPECT_TOOLS, "age tools, Pillow and zxing-cpp required")
    def test_inspect_console_then_unlock_checks_both_fonts_prefixes_and_cursors(self):
        self.console_fixture("disk-approved")
        self.power_on()
        armed = netboot.recovery.load_ledger(self.run)
        for font in ("Fixed16", "VGA16"):
            for prefix in ("", "local-top", "mount"):
                for cursor in (False, True):
                    with self.subTest(font=font, prefix=prefix, cursor=cursor):
                        netboot.recovery.write_ledger(self.run, armed)
                        self.assert_signal(unlock_screen(font, prefix, cursor), "unlock")
                        self.console.frame.reset_mock()
                        self.cli("resume", "--step", "unlock-console")
                        with self.assertRaises(SystemExit):
                            self.cli("resume", "--step", "unlock-console")
                        self.assertEqual(self.console.frame.call_count, 2)
                        self.assertEqual(self.keys, [*[ord("1")]*48, 65293])
                        self.assertEqual(netboot.recovery.load_ledger(self.run)["unlock_console"], "attempted")

    @unittest.skipUnless(INSPECT_TOOLS, "age tools, Pillow and zxing-cpp required")
    def test_inspect_console_rejects_changed_mount_prefix_or_trailing_text(self):
        self.console_fixture("disk-approved")
        self.power_on()
        prompt = unlock_screen(prefix="mount", cursor=True)
        for column in (0, 108):  # Replace the initial B or add text after the cursor.
            with self.subTest(column=column):
                changed = bytearray(prompt)
                for y in range(784, 800):
                    row = y*1280*2
                    start = row + column*16
                    changed[start:start+16] = prompt[row+16:row+32]
                self.assert_signal(bytes(changed), "waiting")
                with self.assertRaisesRegex(SystemExit, "Expected the Ubuntu"):
                    self.cli("resume", "--step", "unlock-console")
                self.assertEqual(self.keys, [])
                self.assertEqual(netboot.recovery.load_ledger(self.run)["unlock_console"], "armed")

    @unittest.skipUnless(INSPECT_TOOLS, "age tools, Pillow and zxing-cpp required")
    def test_inspect_console_unlock_requires_a_fresh_guard_even_on_subsequent_boot(self):
        self.console_fixture("unlock-required")
        ledger = netboot.recovery.load_ledger(self.run)
        ledger.update(tailnet_ip=self.ip, ssh_pin=self.pin, pairing_sha256="c"*64)
        netboot.recovery.write_ledger(self.run, ledger)
        self.assert_signal(unlock_screen(), "waiting")
        self.power_on()
        self.assert_signal(qr_screen(), "waiting")
        self.assert_signal(unlock_screen(), "unlock")
        armed = netboot.recovery.load_ledger(self.run)
        netboot.recovery.write_ledger(self.run, armed | {"unlock_console": "attempted"})
        self.assert_signal(unlock_screen(), "waiting")

    @unittest.skipUnless(INSPECT_TOOLS, "age tools, Pillow and zxing-cpp required")
    def test_inspect_console_only_recognizes_one_bound_initial_request(self):
        self.enrollment_fixture()
        self.console.size = (1280, 800)
        ledger = netboot.recovery.load_ledger(self.run)
        netboot.recovery.write_ledger(self.run, ledger | {"unlock_console": "attempted"})
        self.assert_signal(unlock_screen(), "waiting")
        self.assert_signal(qr_screen(self.join), "join")
        self.assert_signal(qr_screen(self.join), "join")
        self.assert_signal(qr_screen(self.frame), "ssh")
        self.assert_signal(qr_screen(b"https://login.tailscale.com/a/private-canary"), "waiting")
        for frames in ((self.frame, self.join), (self.join + b"\n",), (self.frame + b"\xff",),
                       (self.frame.replace(self.ip.encode(), b"192.0.2.1"),),
                       (self.join.replace(self.binding.encode(), b"0"*32),),
                       (self.frame.replace(self.binding.encode(), b"0"*32),)):
            self.console.frame.return_value = qr_screen(*frames)
            with self.subTest(count=len(frames)), self.assertRaises(SystemExit):
                self.cli("resume", "--step", "inspect-console")
        self.show_login.assert_not_called()
        self.assertEqual(self.keys, [])

    @unittest.skipUnless(INSPECT_TOOLS, "age tools, Pillow and zxing-cpp required")
    def test_inspect_console_rejects_unsafe_states_and_cloud_changes_before_reading(self):
        self.console_fixture("disk-approved")
        self.power_on()
        self.cli("status")
        armed = netboot.recovery.load_ledger(self.run)
        self.console.frame.return_value = unlock_screen()
        for change in (dict(stage="planned"), dict(stage="receipt-pending"), dict(stage="recheck-pending"),
                       dict(stage="setup-verified", boot_id="preserve"), dict(pending_ssh_qr={}),
                       dict(write_pending="apply"), dict(write_pending="destroy"), dict(server_id=11),
                       dict(method="optical"), dict(runtime_rev="0"*40), dict(project_binding="0"*64)):
            netboot.recovery.write_ledger(self.run, armed | change)
            with self.subTest(change=change), self.assertRaises(SystemExit):
                self.cli("resume", "--step", "inspect-console")
            self.assertEqual(netboot.recovery.load_ledger(self.run), armed | change)
        netboot.recovery.write_ledger(self.run, armed)
        for change in (dict(volumes=[11]), dict(status="starting"), dict(status="off")):
            with patch.dict(self.server, change), self.assertRaises(SystemExit):
                self.cli("resume", "--step", "inspect-console")
        self.assertNotIn("unlock_console", netboot.recovery.load_ledger(self.run))
        with patch.dict(self.inventory["firewall"][0], rules=[{}]), self.assertRaises(SystemExit):
            self.cli("resume", "--step", "inspect-console")
        self.console.frame.assert_not_called()
        self.assertEqual(self.keys, [])

    @unittest.skipUnless(UNLOCK_TOOLS, "age tools and Pillow required")
    def test_console_unlock_once_per_observed_power_on_until_guest_proof(self):
        self.console_fixture("disk-approved")
        self.console.frame.return_value = unlock_screen()
        self.cli("resume", "--step", "power-on")  # already running
        with self.assertRaises(SystemExit):
            self.cli("resume", "--step", "unlock-console")
        self.power_on()
        self.assertEqual(json.loads(self.cli("status"))["unlock_console"], "armed")
        self.assertEqual(self.keys, [])
        output = self.cli("resume", "--step", "unlock-console")
        self.assertEqual(self.console.frame.call_count, 2)
        self.assertEqual(self.keys, [*[ord("1")]*48, 65293])
        self.assertEqual(self.primary.read_bytes(), self.cipher)
        self.assertEqual(self.backup.read_bytes(), self.cipher)
        status = json.loads(self.cli("status"))
        self.assertEqual((status["stage"], status["unlock_console"]), ("disk-approved", "attempted"))
        for secret in ("1"*48, "2"*48, "3"*40):
            self.assertNotIn(secret, output + json.dumps(status) + (self.run / "ledger.json").read_text())
        self.cli("resume", "--step", "power-on")
        with self.assertRaises(SystemExit):
            self.cli("resume", "--step", "unlock-console")
        endpoint = ("--step", "verify-guest", "--ip", self.ip, "--ssh-pin", self.pin)
        with patch.dict(os.environ, PATH=str(self.parent) + os.pathsep + os.environ["PATH"]):
            (self.parent / "facts").write_text(json.dumps(self.facts | {"storage": False}))
            with self.assertRaises(SystemExit):
                self.cli("resume", *endpoint)
            self.assertEqual(json.loads(self.cli("status"))["unlock_console"], "attempted")
            (self.parent / "facts").write_text(json.dumps(self.facts))
            self.cli("resume", *endpoint)
        self.assertIsNone(json.loads(self.cli("status")).get("unlock_console"))
        self.power_on()
        self.cli("resume", "--step", "unlock-console")
        self.assertEqual(self.keys, [*[ord("1")]*48, 65293]*2)
        self.assertEqual(json.loads(self.cli("status"))["stage"], "unlock-required")

    @unittest.skipUnless(UNLOCK_TOOLS, "age tools and Pillow required")
    def test_console_rejects_unsettled_or_stale_boot_and_changed_recovery(self):
        self.console_fixture("receipt-pending")
        self.console.frame.return_value = unlock_screen()
        self.power_on()
        with self.assertRaises(SystemExit):
            self.cli("resume", "--step", "unlock-console")
        ledger = netboot.recovery.load_ledger(self.run)
        netboot.recovery.write_ledger(self.run, ledger | {"stage": "disk-approved"})
        self.power_on()
        self.server["status"] = "off"
        self.cli("status")
        self.server["status"] = "running"
        with self.assertRaises(SystemExit):
            self.cli("resume", "--step", "unlock-console")
        self.power_on()
        armed = netboot.recovery.load_ledger(self.run)
        for change in (dict(stage="installed"), dict(stage="recheck-pending"), dict(stage="receipt-pending"),
                       dict(write_pending="apply"), dict(write_pending="destroy"), dict(pending_ssh_qr={})):
            netboot.recovery.write_ledger(self.run, armed | change)
            with self.subTest(change=change), self.assertRaises(SystemExit):
                self.cli("resume", "--step", "unlock-console")
        netboot.recovery.write_ledger(self.run, armed)
        self.backup.write_bytes(self.cipher[:-1])
        with self.assertRaises(SystemExit):
            self.cli("resume", "--step", "unlock-console")
        self.assertEqual(self.keys, [])

    @unittest.skipUnless(UNLOCK_TOOLS, "age tools and Pillow required")
    def test_uncertain_console_input_is_durable_before_the_first_key(self):
        self.console_fixture("disk-approved")
        self.power_on()
        self.console.frame.return_value = unlock_screen()

        def interrupt(code):
            self.keys.append(code)
            self.assertEqual(netboot.recovery.load_ledger(self.run)["unlock_console"], "attempted")
            raise ConnectionError

        self.console.press.side_effect = interrupt
        with self.assertRaisesRegex(SystemExit, "--step unlock"):
            self.cli("resume", "--step", "unlock-console")
        self.power_on()
        with self.assertRaisesRegex(SystemExit, "--step unlock"):
            self.cli("resume", "--step", "unlock-console")
        self.assertEqual(self.keys, [ord("1")])

    @unittest.skipUnless(UNLOCK_TOOLS, "age tools and Pillow required")
    def test_both_full_screen_reads_must_show_the_exact_final_empty_prompt(self):
        import struct

        self.console_fixture("disk-approved")
        self.power_on()
        prompt = unlock_screen()
        last = 1280*16*2
        changed = bytearray(prompt)
        changed[-last:-last+2] = b"\xff\xff"
        typed = bytearray(prompt)
        typed[-last+512:-last+514] = b"\xff\xff"
        stale = prompt[last:] + bytes(last)
        for first, second in ((changed, prompt), (prompt, typed), (prompt, stale), (prompt, prompt[:-2])):
            self.console.frame.side_effect = [first, second]
            with self.assertRaises(SystemExit):
                self.cli("resume", "--step", "unlock-console")
        self.assertEqual(self.keys, [])
        # A partial RFB rectangle paints the right label but omits all preceding rows.
        partial = struct.pack(">BxHHHHHI", 0, 1, 0, 784, 1280, 16, 0) + prompt[-last:]
        for step in ("inspect-console", "unlock-console"):
            with self.rfb((1280, 800), partial, partial), self.assertRaises(SystemExit):
                self.cli("resume", "--step", step)

    def enrollment_fixture(self):
        from contextlib import nullcontext
        from unittest.mock import Mock

        facts, ip, pin, marker, *_ = self.pending_fixture()
        ledger = netboot.recovery.load_ledger(self.run)
        netboot.recovery.write_ledger(self.run, ledger | {"stage": "disk-approved"})
        self.facts = self.parent / "facts"
        self.facts.write_text(json.dumps(facts | {"setup": "activating"}))
        self.ip, self.pin = ip, pin
        self.binding = hashlib.sha256(json.dumps(marker).encode()).hexdigest()[:32]
        self.auth = "tskey-auth-" + secrets.token_hex(6) + "-" + secrets.token_hex(16)
        self.peer = {"ID": "n123CNTRL", "HostName": "ai-brain", "Online": True, "TailscaleIPs": [ip]}
        self.status = {"BackendState": "Running", "Peer": {"node": self.peer}}
        self.boot_tag = hashlib.sha256((facts["boot_id"] + "\n").encode()).hexdigest()[:16].encode()
        self.digest = pin.removeprefix("SHA256:").encode()
        self.frame = f"BRAIN-SSH/1 {self.binding} {self.boot_tag.decode()} {self.peer['ID']} {ip} ".encode() + self.digest
        key = self.parent / "guest.agekey"
        subprocess.run(["age-keygen", "-o", key], check=True, capture_output=True)
        recipient = subprocess.check_output(["age-keygen", "-y", key]).strip()
        self.join = f"BRAIN-JOIN/1 {self.binding} ".encode() + recipient
        self.keys = []
        self.console = Mock()

        def press(code):
            self.keys.append(code)
            if code == 65293:
                self.facts.write_text(json.dumps(facts))

        def cloud(command, path, *args):
            if path == "request-console":
                self.assertEqual((command, *args), ("server", 10))
                return {"wss_url": "wss://private.invalid"}
            return self.hcloud(command, path, *args)

        self.console.press.side_effect = press
        context = ExitStack()
        self.addCleanup(context.close)
        context.enter_context(patch.object(sys, "platform", "darwin"))
        context.enter_context(patch.dict(os.environ, {"PATH": str(self.parent) + os.pathsep + os.environ["PATH"]}))
        context.enter_context(patch.object(netboot.hetzner, "hcloud", side_effect=cloud))
        module = netboot.postboot.installer_console
        context.enter_context(patch.object(module, "connection", return_value=nullcontext(self.console)))
        self.qr = context.enter_context(patch.object(module, "read_qr", return_value=self.frame))
        self.owner = context.enter_context(patch.object(netboot.mac_prompt, "require_owner_tty"))
        self.show_login = context.enter_context(patch.object(module, "show_login"))
        context.enter_context(patch.object(netboot.goose_server, "capture",
                                           side_effect=lambda *args: json.dumps(self.status)))

    def enroll(self, key=None, *flags):
        os.environ.pop("TS_AUTHKEY", None)
        if key is not None:
            os.environ["TS_AUTHKEY"] = key
        return self.cli("resume", "--step", "enroll", *flags)

    @unittest.skipUnless(shutil.which("age") and shutil.which("age-keygen"), "age tools required")
    def test_private_enrollment_reopens_the_same_join_prompt_before_sending_once(self):
        self.enrollment_fixture()
        events = []

        @contextmanager
        def connection(ticket):
            events.append("open")
            try:
                yield self.console
            finally:
                events.append("close")

        def ask(name):
            self.assertEqual(name, "TS_AUTHKEY")
            self.assertEqual(events, ["open", "read", "close"])
            self.assertFalse(self.keys)
            events.append("prompt")
            return self.auth

        def read(console):
            self.assertFalse(self.keys)
            events.append("read")
            return self.join

        self.qr.side_effect = read
        with patch.object(netboot.postboot.installer_console, "connection", new=connection), \
                patch.object(netboot.netboot_credentials, "ask", new=ask):
            try:
                output = self.enroll(None, "--ask-key")
            except SystemExit as error:
                self.fail(f"Private enrollment stopped at the correct prompt: {error}")
        self.assertEqual(events[4:], ["open", "read", "close"])
        self.assertEqual(self.keys[-1:], [65293])
        sealed = bytes.fromhex("".join(map(chr, self.keys[:-1])))
        self.assertEqual(netboot.recovery.age(["-d", "-i", str(self.parent / "guest.agekey")], sealed),
                         self.auth.encode())
        self.assertNotIn(self.auth, output + (self.run / "ledger.json").read_text())
        self.show_login.assert_not_called()

    @unittest.skipUnless(shutil.which("age") and shutil.which("age-keygen"), "age tools required")
    def test_private_enrollment_skips_supplied_keys_and_refuses_wrong_or_changed_prompts(self):
        self.enrollment_fixture()
        changed = self.join.replace(self.binding.encode(), b"a"*32)
        with patch.object(netboot.netboot_credentials, "ask", side_effect=self.fail):
            for frame in (self.frame, changed, b"https://login.tailscale.com/a/abcdefghijk"):
                self.qr.return_value = frame
                with self.assertRaises(SystemExit):
                    self.enroll(None, "--ask-key")
            self.qr.return_value = self.join
            for key in ("", "bad"):
                with self.assertRaises(SystemExit):
                    self.enroll(key, "--ask-key")
                with self.assertRaises(SystemExit):
                    self.enroll(key, "--browser")
        for value in (SystemExit("Cancelled"), self.auth):
            self.qr.side_effect = [self.join, changed]
            with patch.object(netboot.netboot_credentials, "ask", side_effect=[value]) as ask, \
                    self.assertRaises(SystemExit):
                self.enroll(None, "--ask-key")
            ask.assert_called_once_with("TS_AUTHKEY")
        self.assertFalse(self.keys)
        self.show_login.assert_not_called()
        self.qr.side_effect = None
        with patch.object(netboot.netboot_credentials, "ask", side_effect=self.fail):
            self.enroll(self.auth, "--ask-key")
        self.assertEqual(self.keys[-1:], [65293])

    @unittest.skipUnless(shutil.which("age") and shutil.which("age-keygen"), "age tools required")
    def test_seal_one_key_only_for_the_current_installed_server(self):
        self.enrollment_fixture()
        self.qr.return_value = self.join
        run = subprocess.run
        calls = []

        def observe(command, **kwargs):
            if command[0] == "age":
                calls.append((command, kwargs.get("env", {})))
                self.assertEqual(set(kwargs.get("env", {})), {"PATH"})
            return run(command, **kwargs)

        with patch.object(subprocess, "run", new=observe):
            output = self.enroll(self.auth)
        self.assertNotIn(self.auth, output + repr(calls) + (self.run / "ledger.json").read_text())
        self.assertEqual(self.keys[-1:], [65293])
        code = "".join(map(chr, self.keys[:-1]))
        self.assertRegex(code, "^[a-f0-9]+$")
        sealed = bytes.fromhex(code)
        self.assertTrue(sealed.startswith(netboot.recovery.AGE))
        self.assertEqual(netboot.recovery.age(["-d", "-i", str(self.parent / "guest.agekey")], sealed),
                         self.auth.encode())
        self.assertEqual(self.qr.call_count, 2)
        self.show_login.assert_not_called()

    @unittest.skipUnless(shutil.which("age") and shutil.which("age-keygen"), "age tools required")
    def test_enrollment_never_sends_on_stale_wrong_or_already_verified_runs(self):
        self.enrollment_fixture()
        login = b"https://login.tailscale.com/a/abcdefghijk"
        changed = self.join.replace(self.binding.encode(), b"a" * 32)
        for frame, second in ((login, login), (changed, changed), (self.join, changed),
                              (self.join + b"\n", self.join), (self.join[:-1], self.join), (self.frame, self.frame)):
            self.qr.side_effect = [frame, second]
            with self.subTest(frame=frame), self.assertRaises(SystemExit):
                self.enroll(self.auth)
        self.qr.side_effect = None
        self.qr.return_value = self.join
        ledger = netboot.recovery.load_ledger(self.run)
        for update in (dict(stage="installed"), dict(stage="recheck-pending"), dict(stage="unlock-required"),
                       dict(tailnet_ip=self.ip), dict(ssh_pin=self.pin), dict(tls_pin="already paired"),
                       dict(pairing_sha256="c"*64), dict(disk_bytes=1)):
            netboot.recovery.write_ledger(self.run, ledger | update)
            with self.subTest(update=update), self.assertRaises(SystemExit):
                self.enroll(self.auth)
        self.assertEqual(self.keys, [])
        self.show_login.assert_not_called()

    @unittest.skipUnless(shutil.which("age") and shutil.which("age-keygen"), "age tools required")
    def test_browser_login_requires_explicit_selection_without_an_auth_key(self):
        self.enrollment_fixture()
        login = b"https://login.tailscale.com/a/abcdefghijk"
        self.qr.return_value = login
        for key in (None, "", "tskey-auth-bad", "tskey-api-" + secrets.token_hex(), self.auth + "\n", self.auth + " "):
            with self.assertRaises(SystemExit) as error:
                self.enroll(key)
            if key:
                self.assertNotIn(key, str(error.exception))
        with self.assertRaises(SystemExit):
            self.enroll(self.auth, "--browser")
        self.assertEqual(self.keys, [])
        self.show_login.assert_not_called()
        self.qr.return_value = self.join
        self.owner.side_effect = SystemExit("owner terminal required")
        with self.assertRaisesRegex(SystemExit, "owner terminal"):
            self.enroll(None, "--browser")
        self.assertFalse(self.keys)
        self.owner.side_effect = None
        self.qr.side_effect = [self.join, self.join, login]
        output = self.enroll(None, "--browser")
        self.show_login.assert_called_once_with([login.decode()])
        self.assertNotIn(login.decode(), output)
        self.assertEqual(self.keys, [65293])

    @unittest.skipUnless(shutil.which("age") and shutil.which("age-keygen"), "age tools required")
    def test_console_ssh_requires_the_exact_online_peer_and_pinned_guest_proof(self):
        self.enrollment_fixture()
        for update in (dict(ID="other"), dict(Online=False), dict(HostName="other"), dict(TailscaleIPs=["100.64.0.9"])):
            self.status["Peer"] = {"node": self.peer | update}
            with self.subTest(update=update), self.assertRaises(SystemExit):
                self.cli("resume", "--step", "verify-guest")
        for other in (self.peer, self.peer | {"ID": "other", "TailscaleIPs": ["100.64.0.9"]}):
            self.status["Peer"] = {"node": self.peer, "other": other}
            with self.assertRaises(SystemExit):
                self.cli("resume", "--step", "verify-guest")
        self.status["Peer"] = {"node": self.peer}
        self.status["BackendState"] = "Stopped"
        with self.assertRaises(SystemExit):
            self.cli("resume", "--step", "verify-guest")
        self.status["BackendState"] = "Running"
        for wrong in (self.join, self.frame + b"\n", self.frame.replace(self.binding.encode(), b"0"*32),
                      self.frame.replace(self.digest, b"A"*43), self.frame[:-1], self.frame + b"A",
                      self.frame.replace(self.digest, self.pin.encode()),
                      self.frame.replace(self.ip.encode(), b"192.0.2.34")):
            self.qr.return_value = wrong
            with self.subTest(wrong=wrong), self.assertRaises(SystemExit):
                self.cli("resume", "--step", "verify-guest")
        self.qr.return_value = self.frame
        self.facts.write_text(json.dumps(json.loads(self.facts.read_bytes()) | {"storage": False}))
        with self.assertRaises(SystemExit):
            self.cli("resume", "--step", "verify-guest")
        self.assertEqual(self.keys, [])
        self.assertNotIn("ssh_pin", netboot.recovery.load_ledger(self.run))

    @unittest.skipUnless(shutil.which("age") and shutil.which("age-keygen"), "age tools required")
    def test_console_ssh_can_resume_after_pinning_without_dismissing_a_different_prompt(self):
        self.enrollment_fixture()
        self.qr.side_effect = [self.frame, self.join]
        with self.assertRaises(SystemExit):
            self.cli("resume", "--step", "verify-guest")
        self.assertEqual(self.keys, [])
        self.qr.side_effect = None
        self.qr.return_value = self.frame
        original = self.console.press.side_effect
        self.console.press.side_effect = KeyboardInterrupt
        with self.assertRaises(KeyboardInterrupt):
            self.cli("resume", "--step", "verify-guest")
        ledger = netboot.recovery.load_ledger(self.run)
        self.assertEqual((ledger["tailnet_ip"], ledger["ssh_pin"]), (self.ip, self.pin))
        self.console.press.side_effect = original
        self.cli("resume", "--step", "verify-guest")
        self.assertEqual(self.keys, [65293])
        self.qr.side_effect = AssertionError("Reboot with saved pins must not type at a console")
        self.cli("resume", "--step", "verify-guest")
        self.assertEqual(self.keys, [65293])
        self.assertEqual(netboot.recovery.load_ledger(self.run)["stage"], "installed")
        self.assertEqual(len(self.applied), 1)

    def interrupt_console(self):
        self.enrollment_fixture()
        self.console.press.side_effect = KeyboardInterrupt
        with self.assertRaises(KeyboardInterrupt):
            self.cli("resume", "--step", "verify-guest")
        self.console.press.side_effect = self.keys.append
        return netboot.recovery.load_ledger(self.run)["pending_ssh_qr"]

    def reboot_guest(self, setup):
        facts = json.loads(self.facts.read_bytes())
        facts.update(boot_id="fb4d1531-0289-47bd-a4c8-b47883472a81", setup=setup)
        self.facts.write_text(json.dumps(facts))
        return facts["boot_id"]

    def assert_dismissal_pending(self, pending):
        ledger = netboot.recovery.load_ledger(self.run)
        self.assertEqual(ledger["stage"], "recheck-pending")
        self.assertIsNone(ledger["boot_id"])
        self.assertEqual(ledger["pending_ssh_qr"], pending)
        self.assertEqual((ledger["tailnet_ip"], ledger["ssh_pin"]), (self.ip, self.pin))

    @unittest.skipUnless(shutil.which("age") and shutil.which("age-keygen"), "age tools required")
    def test_identical_ssh_qr_after_reboot_cannot_receive_return(self):
        pending = self.interrupt_console()
        self.inventory["server"][0]["status"] = "off"
        self.assertEqual(json.loads(self.cli("status"))["stage"], "unlock-required")
        self.inventory["server"][0]["status"] = "running"
        self.reboot_guest("activating")
        with patch("time.sleep"), self.assertRaisesRegex(SystemExit, "rebooted"):
            self.cli("resume", "--step", "verify-guest")
        self.assertEqual(self.keys, [])
        self.assert_dismissal_pending(pending)

    @unittest.skipUnless(shutil.which("age") and shutil.which("age-keygen"), "age tools required")
    def test_reboot_during_ssh_console_reconnect_gets_no_return(self):
        pending = self.interrupt_console()

        def same_qr_after_reboot(_):
            self.reboot_guest("activating")
            return self.frame

        self.qr.side_effect = same_qr_after_reboot
        with patch("time.sleep"), self.assertRaisesRegex(SystemExit, "rebooted"):
            self.cli("resume", "--step", "verify-guest")
        self.assertEqual(self.keys, [])
        self.assert_dismissal_pending(pending)

    @unittest.skipUnless(shutil.which("age") and shutil.which("age-keygen"), "age tools required")
    def test_reboot_during_ssh_final_qr_read_gets_no_return(self):
        pending = self.interrupt_console()
        reads = []

        def read(_):
            reads.append(True)
            if len(reads) == 1:
                return self.frame
            boot = self.reboot_guest("activating")
            tag = hashlib.sha256((boot + "\n").encode()).hexdigest()[:16].encode()
            return self.frame.replace(self.boot_tag, tag)

        self.qr.side_effect = read
        with patch("time.sleep"), self.assertRaises(SystemExit):
            self.cli("resume", "--step", "verify-guest")
        self.assertEqual(len(reads), 2)
        self.assertEqual(self.keys, [])
        self.assert_dismissal_pending(pending)

    @unittest.skipUnless(shutil.which("age") and shutil.which("age-keygen"), "age tools required")
    def test_wrong_ssh_boot_tag_never_persists_the_endpoint(self):
        self.enrollment_fixture()
        for tag in (b"1"*16, b"x"*16, b"1"*15):
            self.qr.return_value = self.frame.replace(self.boot_tag, tag)
            with self.subTest(tag=tag), self.assertRaises(SystemExit):
                self.cli("resume", "--step", "verify-guest")
            self.assertEqual(self.keys, [])
            ledger = netboot.recovery.load_ledger(self.run)
            for key in ("ssh_pin", "tailnet_ip", "pending_ssh_qr"):
                self.assertNotIn(key, ledger)
        self.qr.return_value = self.frame
        self.cli("resume", "--step", "verify-guest")
        self.assertEqual(self.keys, [65293])
        self.assertEqual(netboot.recovery.load_ledger(self.run)["ssh_pin"], self.pin)

    @unittest.skipUnless(shutil.which("age") and shutil.which("age-keygen"), "age tools required")
    def test_reboot_during_ssh_exit_poll_preserves_pending_verification(self):
        self.enrollment_fixture()
        saved = []

        def reboot_after_return(key):
            self.keys.append(key)
            saved.append(netboot.recovery.load_ledger(self.run)["pending_ssh_qr"])
            self.reboot_guest("inactive")

        self.console.press.side_effect = reboot_after_return
        with patch("time.sleep"), self.assertRaisesRegex(SystemExit, "rebooted"):
            self.cli("resume", "--step", "verify-guest")
        self.assertEqual(self.keys, [65293])
        self.assert_dismissal_pending(saved[0])

    @unittest.skipUnless(shutil.which("age") and shutil.which("age-keygen"), "age tools required")
    def test_only_independent_manual_ssh_proof_replaces_a_pending_boot(self):
        pending = self.interrupt_console()
        boot = self.reboot_guest("inactive")
        self.qr.side_effect = AssertionError("The replacement boot must not get console input")
        for step, flags in (("verify-guest", []), ("verify-guest", ["--ip", self.ip]),
                            ("together", ["--ip", self.ip, "--ssh-pin", self.pin]), ("verify-server", []), ("pairing", [])):
            with self.subTest(step=step, flags=flags), self.assertRaisesRegex(SystemExit, "rebooted"):
                self.cli("resume", "--step", step, *flags)
            self.assert_dismissal_pending(pending)
        flags = ["--step", "verify-guest", "--ip", self.ip, "--ssh-pin", self.pin]
        original = json.loads(self.facts.read_bytes())
        self.facts.write_text(json.dumps(original | {"storage": False}))
        with self.assertRaises(SystemExit):
            self.cli("resume", *flags)
        self.assert_dismissal_pending(pending)
        self.facts.write_text(json.dumps(original))
        self.cli("resume", *flags)
        self.assertEqual(self.keys, [])
        ledger = netboot.recovery.load_ledger(self.run)
        self.assertNotIn("pending_ssh_qr", ledger)
        self.assertEqual((ledger["stage"], ledger["boot_id"]), ("installed", boot))

    @unittest.skipUnless(shutil.which("age") and shutil.which("age-keygen"), "age tools required")
    def test_slow_first_boot_is_bounded_and_a_late_exit_needs_no_second_return(self):
        self.enrollment_fixture()
        self.console.press.side_effect = self.keys.append
        with patch("time.sleep"), self.assertRaisesRegex(SystemExit, "has not exited"):
            self.cli("resume", "--step", "verify-guest")
        self.assertEqual(self.keys, [65293])
        self.facts.write_text(json.dumps(json.loads(self.facts.read_bytes()) | {"setup": "inactive"}))
        self.qr.side_effect = AssertionError("The service has exited")
        self.cli("resume", "--step", "verify-guest")
        self.assertEqual(self.keys, [65293])
        self.assertNotIn("pending_ssh_qr", netboot.recovery.load_ledger(self.run))

    @unittest.skipUnless(shutil.which("age") and shutil.which("age-keygen"), "age tools required")
    def test_stale_ssh_frame_on_a_stopped_or_completed_guest_never_starts_dismissal(self):
        self.enrollment_fixture()
        initial = json.loads(self.facts.read_bytes())
        for change in (dict(setup="inactive"), dict(setup="failed"), dict(complete=True)):
            self.facts.write_text(json.dumps(initial | change))
            with self.subTest(change=change), self.assertRaises(SystemExit):
                self.cli("resume", "--step", "verify-guest")
            self.assertEqual(self.keys, [])
            self.assertNotIn("pending_ssh_qr", netboot.recovery.load_ledger(self.run))

    def provider_fixture(self):
        facts, ip, pin, *_ = self.pending_fixture()
        self.facts = self.parent / "facts"
        self.facts.write_text(json.dumps(facts))
        (self.parent / "endpoint").write_text("\n".join([
            facts["boot_id"], ip + ":22", ip + ":3284", "sha256 Fingerprint=" + ":".join(["AB"] * 32)]))
        self.api = "tgp_v1_" + secrets.token_hex()
        self.answer = self.api
        self.events = []
        self.statuses = []
        real_run = subprocess.run

        def invoke(command, *args, **kwargs):
            self.assertNotIn(self.api, repr(command))
            if command[0] in ("/usr/bin/osascript", "/usr/bin/open"):
                self.fail("An external UI would expose the private prompt")
            if command[2:3] == [str(netboot.SKILL / "mac_ssh.py")] and "flock -n" in command[-1]:
                self.assertTrue(self.statuses, "Unexpected private setup or credential retry")
                self.assertEqual(command[5:7], [ip, pin])
                self.assertFalse({"TS_AUTHKEY", "TOGETHER_API_KEY", "HCLOUD_TOKEN"} & kwargs["env"].keys())
                self.assertEqual(kwargs["stdout"], subprocess.DEVNULL)
                self.assertEqual(kwargs["stderr"], subprocess.DEVNULL)
                prefix = b"2"*48 + b"\nTOGETHER_API_KEY="
                self.assertIn(kwargs["input"], [prefix + b"\n", prefix + self.api.encode() + b"\n"])
                self.events.append("check" if kwargs["input"] == prefix + b"\n" else "key")
                return subprocess.CompletedProcess(command, self.statuses.pop(0))
            return real_run(command, *args, **kwargs)

        context = ExitStack()
        self.addCleanup(context.close)
        context.enter_context(patch.dict(os.environ, PATH=str(self.parent) + os.pathsep + os.environ["PATH"]))
        context.enter_context(patch.object(sys, "platform", "darwin"))

        def hidden_input(prompt):
            self.assertIn("Together", prompt)
            self.events.append("ask")
            return self.answer

        self.key = secrets.token_hex()
        self.verify = context.enter_context(patch.object(netboot.goose_server, "verify", return_value=self.key))
        context.enter_context(patch.object(netboot.mac_prompt, "hidden_input", new=hidden_input))
        context.enter_context(patch.object(subprocess, "run", new=invoke))
        self.cli("resume", "--step", "verify-guest", "--ip", ip, "--ssh-pin", pin)
        return facts

    @unittest.skipUnless(shutil.which("age") and shutil.which("age-keygen"), "age tools required")
    def test_private_together_prompts_only_after_missing_status_on_the_proven_guest(self):
        facts = self.provider_fixture()
        for changed in ({"marker": facts["marker"] | {"server_id": 10.0}}, {"setup": "activating"},
                        {"complete": 0}, {"root": []}):
            self.facts.write_text(json.dumps(facts | changed))
            with self.subTest(changed=changed), self.assertRaises(SystemExit):
                self.cli("resume", "--step", "together", "--ask-key")
            self.assertEqual(self.events, [])
        self.facts.write_text(json.dumps(facts))
        self.statuses = [1, 78, 78, 0]
        with self.assertRaises(SystemExit):
            self.cli("resume", "--step", "together", "--ask-key")
        with self.assertRaises(SystemExit):
            self.cli("resume", "--step", "together")
        self.assertEqual(self.events, ["check", "check"])
        try:
            output = self.cli("resume", "--step", "together", "--ask-key")
        except SystemExit as error:
            self.fail(f"Missing private provider setup after status 78: {error}")
        self.assertEqual(self.events, ["check", "check", "check", "ask", "key"])
        self.assertIn("setup-verified", output)
        self.assertNotIn(self.api, output + (self.run / "ledger.json").read_text())

    @unittest.skipUnless(shutil.which("age") and shutil.which("age-keygen"), "age tools required")
    def test_private_together_never_sends_cross_service_admin_or_empty_credentials(self):
        self.provider_fixture()
        for invalid in ("tskey-auth-bad", "tskey-client-example", "tgo_v1_example", "tgp_v1_", "tgp_v1_.-=", "="):
            with self.subTest(source="environment", invalid=invalid):
                os.environ["TOGETHER_API_KEY"] = invalid
                with self.assertRaisesRegex(SystemExit, "Invalid TOGETHER_API_KEY"):
                    self.cli("resume", "--step", "together", "--ask-key")
                self.assertFalse(self.events)
            with self.subTest(source="terminal", invalid=invalid):
                self.answer = invalid
                self.statuses = [78]
                with self.assertRaisesRegex(SystemExit, "Invalid TOGETHER_API_KEY"):
                    self.cli("resume", "--step", "together", "--ask-key")
                self.assertEqual(self.events, ["check", "ask"])
            self.events.clear()

    @unittest.skipUnless(shutil.which("age") and shutil.which("age-keygen"), "age tools required")
    def test_private_together_skips_provided_saved_and_completed_keys_without_retry(self):
        facts = self.provider_fixture()
        wrong_key = "tskey-auth-" + secrets.token_hex(6) + "-" + secrets.token_hex(16)
        for invalid in ("", "bad key", wrong_key):
            os.environ["TOGETHER_API_KEY"] = invalid
            with self.assertRaisesRegex(SystemExit, "Invalid TOGETHER_API_KEY"):
                self.cli("resume", "--step", "together", "--ask-key")
        self.assertFalse(self.events)
        self.statuses = [78, 0, 0]
        os.environ["TOGETHER_API_KEY"] = self.api
        with self.assertRaises(SystemExit):
            self.cli("resume", "--step", "together", "--ask-key")
        os.environ["TOGETHER_API_KEY"] = self.api
        self.cli("resume", "--step", "together", "--ask-key")
        self.cli("resume", "--step", "together", "--ask-key")
        self.facts.write_text(json.dumps(facts | {"complete": True}))
        self.cli("resume", "--step", "together", "--ask-key")
        self.assertEqual(self.events, ["key", "key", "check"])

    @unittest.skipUnless(shutil.which("age") and shutil.which("age-keygen"), "age tools required")
    def test_private_together_cancel_and_repeated_missing_status_cannot_retry(self):
        self.provider_fixture()
        self.statuses = [78, 78, 78]
        with patch.object(netboot.netboot_credentials, "ask", side_effect=SystemExit("Cancelled")), \
                self.assertRaisesRegex(SystemExit, "Cancelled"):
            self.cli("resume", "--step", "together", "--ask-key")
        self.assertEqual(self.events, ["check"])
        with self.assertRaises(SystemExit):
            self.cli("resume", "--step", "together", "--ask-key")
        self.assertEqual(self.events, ["check", "check", "ask", "key"])

    @unittest.skipUnless(shutil.which("age") and shutil.which("age-keygen"), "age tools required")
    def test_together_and_rechecks_use_pinned_ssh_and_acp_without_prompts(self):
        facts, ip, pin, *_ = self.pending_fixture()
        (self.parent / "facts").write_text(json.dumps(facts))
        tls = ":".join(["AB"] * 32)
        (self.parent / "endpoint").write_text("\n".join([
            facts["boot_id"], ip + ":22", ip + ":3284", "sha256 Fingerprint=" + tls]))
        post = netboot.postboot
        api, unrelated, key = secrets.token_hex(), secrets.token_hex(), secrets.token_hex()
        calls = []
        real_run = subprocess.run

        def invoke(command, *args, **kwargs):
            self.assertFalse(any(value in repr(command) for value in (api, unrelated, key, "2"*48)))
            self.assertFalse({"TOGETHER_API_KEY", "TS_AUTHKEY"} & os.environ.keys())
            if command[2:3] == [str(post.SCRIPTS / "mac_ssh.py")]:
                self.assertNotIn("--tty", command)
                self.assertEqual(command[3:7], ["--identity-public", str(self.run.resolve() / "owner-ssh.pub"), ip, pin])
                self.assertTrue(command[-1].startswith("sudo -kS -p '' "))
                self.assertFalse({"OTHER_CREDENTIAL", "HCLOUD_TOKEN"} & kwargs["env"].keys())
                if "flock -n /run/brain-netboot-setup.lock" in command[-1]:
                    command_line = shlex.split(command[-1])
                    self.assertEqual(command_line[:10], ["sudo", "-kS", "-p", "", "flock", "-n",
                                     "/run/brain-netboot-setup.lock", "python3", "-I", "-c"])
                    self.assertEqual(command_line[10], (ROOT / "scripts/netboot_guest_setup.py").read_text())
                    self.assertEqual(command_line[11], facts["boot_id"])
                    self.assertEqual(json.loads(command_line[12]), facts["marker"])
                    self.assertGreater(kwargs["timeout"], 120)
                    self.assertTrue(kwargs["input"] == ("2"*48 + "\nTOGETHER_API_KEY=" + api + "\n").encode())
                    self.assertEqual(kwargs["stdout"], subprocess.DEVNULL)
                    self.assertEqual(kwargs["stderr"], subprocess.DEVNULL)
                    calls.append("setup")
                    return subprocess.CompletedProcess(command, 0)
                if command[-1].endswith("cat /etc/personal-ai/pairing.env"):
                    self.assertTrue(kwargs["input"] == ("2"*48 + "\n").encode())
                    calls.append("pair")
                    return subprocess.CompletedProcess(command, 0, ("GOOSE_SERVER__SECRET_KEY=" + key).encode(), b"")
            if command[0] in ("/usr/bin/pgrep", "/usr/bin/open", "/usr/bin/plutil", "/usr/sbin/lsof", "/usr/bin/osascript"):
                self.fail("Server setup must run independently of local apps")
            return real_run(command, *args, **kwargs)

        peer = {"HostName": "ai-brain", "Online": True, "TailscaleIPs": [ip]}
        status = json.dumps({"Peer": {"a": peer}, "BackendState": "Running"})
        with patch.dict(os.environ, PATH=str(self.parent) + os.pathsep + os.environ["PATH"],
                        TOGETHER_API_KEY=api, TS_AUTHKEY=unrelated, OTHER_CREDENTIAL=unrelated), \
                patch.object(sys, "platform", "darwin"), patch("getpass.getpass", side_effect=self.fail), \
                patch.object(netboot.goose_server, "capture", return_value=status), \
                patch.object(netboot.goose_server, "authenticate") as authenticate, \
                patch.object(subprocess, "run", side_effect=invoke):
            output = self.cli("resume", "--step", "together", "--ip", ip, "--ssh-pin", pin)
            self.assertIn("setup-verified", output)
            authenticate.assert_called_once_with(ip, tls, key)
            (self.parent / "facts").write_text(json.dumps(facts | {"complete": True}))
            output += self.cli("resume", "--step", "verify-server")
            self.assertEqual(calls, ["setup", "pair", "pair"])
            self.assertEqual(authenticate.call_count, 2)
            for call in authenticate.call_args_list:
                self.assertEqual(call.args, (ip, tls, key))
            ledger = netboot.recovery.load_ledger(self.run)
            self.assertEqual(ledger["stage"], "setup-verified")
            self.assertEqual(ledger["tls_pin"], tls)
            self.assertEqual(ledger["pairing_sha256"], hashlib.sha256(key.encode()).hexdigest())
            for value in (api, unrelated, key, "2"*48):
                self.assertFalse(value in output or any(value.encode() in p.read_bytes()
                                 for p in self.run.rglob("*") if p.is_file()))

    @unittest.skipUnless(shutil.which("age") and shutil.which("age-keygen"), "age tools required")
    def test_verify_server_and_pairing_require_finished_setup_and_fresh_acp(self):
        facts = self.provider_fixture()
        with patch.object(netboot.mac_prompt, "require_owner_tty"), patch("builtins.input", side_effect=self.fail):
            for step in ("verify-server", "pairing"):
                with self.subTest(step=step), self.assertRaisesRegex(SystemExit, "completed"):
                    self.cli("resume", "--step", step)
                self.verify.assert_not_called()
            self.facts.write_text(json.dumps(facts | {"complete": True}))
            self.verify.side_effect = SystemExit("ACP refused")
            for step in ("together", "verify-server", "pairing"):
                with self.subTest(step=step), self.assertRaisesRegex(SystemExit, "ACP refused"):
                    self.cli("resume", "--step", step)
                ledger = netboot.recovery.load_ledger(self.run)
                self.assertEqual(ledger["stage"], "installed")
                self.assertNotIn("pairing_sha256", ledger)
        self.assertEqual(self.events, [])

    @unittest.skipUnless(shutil.which("age") and shutil.which("age-keygen"), "age tools required")
    def test_manual_pairing_requires_foreground_show_and_never_stores_the_key(self):
        facts = self.provider_fixture()
        self.facts.write_text(json.dumps(facts | {"complete": True}))
        output = self.cli("resume", "--step", "verify-server")
        self.assertNotIn(self.key, output + self.cli("status"))
        before = netboot.recovery.load_ledger(self.run)
        with patch.object(netboot.mac_prompt, "require_owner_tty", side_effect=SystemExit("private terminal")), \
                patch("builtins.input", side_effect=self.fail), self.assertRaisesRegex(SystemExit, "private terminal"):
            self.cli("resume", "--step", "pairing")
        self.assertEqual(before, netboot.recovery.load_ledger(self.run))
        with patch.object(netboot.mac_prompt, "require_owner_tty"), \
                patch("builtins.input", side_effect=["SHOW 11", "SHOW 10", ""]):
            with self.assertRaisesRegex(SystemExit, "Cancelled"):
                self.cli("resume", "--step", "pairing")
            output = self.cli("resume", "--step", "pairing")
        self.assertIn("https://100.64.0.8:3284", output)
        self.assertIn(":".join(["AB"] * 32), output)
        self.assertIn("/data/goose", output)
        self.assertEqual(output.count(self.key), 1)
        self.assertLess(output.index("\x1b[?1049h"), output.index(self.key))
        self.assertLess(output.index(self.key), output.index("\x1b[?1049l"))
        self.assertNotIn("2"*48, output)
        self.assertNotIn("1"*48, output)
        self.assertNotIn(self.key, self.cli("status") + (self.run / "ledger.json").read_text())
        self.assertGreaterEqual(self.verify.call_count, 3)
        self.assertEqual(self.events, [])

    @unittest.skipUnless(shutil.which("age") and shutil.which("age-keygen"), "age tools required")
    def test_incomplete_verified_pins_cannot_be_replaced_during_resume(self):
        facts = self.provider_fixture()
        self.facts.write_text(json.dumps(facts | {"complete": True}))
        self.cli("resume", "--step", "verify-server")
        original = netboot.recovery.load_ledger(self.run)
        self.verify.reset_mock()
        for key in ("tailnet_ip", "ssh_pin", "tls_pin", "pairing_sha256"):
            damaged = dict(original)
            damaged.pop(key)
            netboot.recovery.write_ledger(self.run, damaged)
            with self.subTest(key=key), self.assertRaisesRegex(SystemExit, "pairing"):
                self.cli("resume", "--step", "verify-server", "--ip", original["tailnet_ip"],
                         "--ssh-pin", original["ssh_pin"])
            self.assertNotIn(key, netboot.recovery.load_ledger(self.run))
        self.verify.assert_not_called()

    @unittest.skipUnless(shutil.which("age") and shutil.which("age-keygen"), "age tools required")
    def test_changed_pairing_cannot_be_silently_adopted_or_shown(self):
        facts = self.provider_fixture()
        self.facts.write_text(json.dumps(facts | {"complete": True}))
        self.cli("resume", "--step", "verify-server")
        digest = hashlib.sha256(self.key.encode()).hexdigest()
        changed = secrets.token_hex()
        self.verify.return_value = changed
        with patch.object(netboot.mac_prompt, "require_owner_tty"), patch("builtins.input", side_effect=self.fail):
            for step in ("together", "verify-server", "pairing"):
                with self.subTest(step=step), self.assertRaisesRegex(SystemExit, "pairing") as stopped:
                    self.cli("resume", "--step", step)
                ledger = netboot.recovery.load_ledger(self.run)
                self.assertEqual(ledger["stage"], "installed")
                self.assertEqual(ledger["pairing_sha256"], digest)
                self.assertNotIn(changed, str(stopped.exception) + self.cli("status") + json.dumps(ledger))
        self.verify.return_value = self.key
        self.cli("resume", "--step", "verify-server")
        self.assertEqual(json.loads(self.cli("status"))["stage"], "setup-verified")

    @unittest.skipUnless(shutil.which("age") and shutil.which("age-keygen"), "age tools required")
    def test_reboot_requires_current_proof_and_preserves_the_original_pins(self):
        facts = self.provider_fixture()
        self.facts.write_text(json.dumps(facts | {"setup": "activating"}))
        with self.assertRaisesRegex(SystemExit, "still active"):
            self.cli("resume", "--step", "together")
        self.facts.write_text(json.dumps(facts))
        for key in ("one\ntwo", "invalid\r", "bad key", "$bad"):
            with patch.dict(os.environ, TOGETHER_API_KEY=key), self.assertRaisesRegex(SystemExit, "Invalid TOGETHER_API_KEY"):
                self.cli("resume", "--step", "together")
        self.facts.write_text(json.dumps(facts | {"complete": True}))
        self.cli("resume", "--step", "together")
        listeners = self.parent / "endpoint"
        self.check_verification_checkpoints(self.facts, listeners)
        self.inventory["server"][0]["status"] = "off"
        self.assertEqual(json.loads(self.cli("status"))["stage"], "unlock-required")
        with self.assertRaisesRegex(SystemExit, "running"):
            self.cli("resume", "--step", "verify-server")
        self.inventory["server"][0]["status"] = "running"
        with self.assertRaisesRegex(SystemExit, "boot"):
            self.cli("resume", "--step", "verify-server")
        reboot = "e23063a6-f9e5-43d5-90dc-0fff5c1b1920"
        self.facts.write_text(json.dumps(facts | {"complete": True, "boot_id": reboot}))
        with self.assertRaisesRegex(SystemExit, "boot"):
            self.cli("resume", "--step", "verify-server")
        self.assertEqual(json.loads(self.cli("status"))["stage"], "installed")
        listeners.write_text(listeners.read_text().replace(facts["boot_id"], reboot))
        self.verify.return_value = secrets.token_hex()
        with self.assertRaisesRegex(SystemExit, "pairing"):
            self.cli("resume", "--step", "verify-server")
        self.verify.return_value = self.key
        self.cli("resume", "--step", "verify-server")
        status = json.loads(self.cli("status"))
        self.assertEqual((status["stage"], status["boot_id"]), ("setup-verified", reboot))
        self.assertEqual(len(self.applied), 1)
        self.assertFalse(self.events)

    def check_verification_checkpoints(self, observed, listeners):
        facts = json.loads(observed.read_text())
        services = listeners.read_text()
        digest = hashlib.sha256(self.key.encode()).hexdigest()
        for label, step, expected in (
                ("interrupted cloud observation", "verify-server", "recheck-pending"),
                ("wrong mounted root", "verify-guest", "recheck-pending"),
                ("public Goose listener", "verify-server", "installed"),
                ("changed certificate", "together", "installed")):
            with self.subTest(label=label):
                self.cli("resume", "--step", "verify-server")
                self.assertEqual(json.loads(self.cli("status"))["stage"], "setup-verified")
                self.verify.reset_mock()
                with ExitStack() as boundary:
                    if label == "interrupted cloud observation":
                        boundary.enter_context(patch.object(netboot, "state_ids", side_effect=SystemExit("interrupted")))
                    elif label == "wrong mounted root":
                        observed.write_text(json.dumps(facts | {"root": []}))
                    elif label == "public Goose listener":
                        listeners.write_text(services.replace(facts["ip"] + ":3284", "0.0.0.0:3284"))
                    else:
                        listeners.write_text(services.replace("AB:", "CD:"))
                    with self.assertRaises(SystemExit):
                        self.cli("resume", "--step", step)
                self.verify.assert_not_called()
                status = json.loads(self.cli("status"))
                self.assertEqual(status["stage"], expected)
                self.assertEqual(status["boot_id"], facts["boot_id"] if expected == "installed" else None)
                self.assertEqual(netboot.recovery.load_ledger(self.run)["pairing_sha256"], digest)
            observed.write_text(json.dumps(facts))
            listeners.write_text(services)
        self.cli("resume", "--step", "verify-server")
        self.assertEqual(json.loads(self.cli("status"))["stage"], "setup-verified")

    def test_previous_runtime_pin_cannot_be_changed_during_resume(self):
        self.cli("plan", *self.first)
        ledger = netboot.recovery.load_ledger(self.run)
        self.assertRegex(ledger["runtime_rev"], r"^[0-9a-f]{40}$")
        ledger["runtime_rev"] = "f" * 40
        netboot.recovery.write_ledger(self.run, ledger)
        with patch.object(netboot.hetzner, "hcloud", side_effect=AssertionError), self.assertRaisesRegex(SystemExit, "revision"):
            self.cli("resume", "--step", "power-on")

    def test_unversioned_run_cannot_acquire_a_revision_on_status(self):
        self.cli("plan", *self.first)
        ledger = netboot.recovery.load_ledger(self.run)
        del ledger["runtime_rev"]
        netboot.recovery.write_ledger(self.run, ledger)
        before = (self.run / "ledger.json").read_bytes()
        with patch.object(netboot, "binding", side_effect=AssertionError("cloud credential accessed")), \
                patch.object(netboot, "tf", side_effect=AssertionError("Terraform accessed")), self.assertRaisesRegex(
                    SystemExit, "revision"):
            self.cli("status")
        self.assertEqual((self.run / "ledger.json").read_bytes(), before)

    def test_public_recovery_uses_original_runtime_and_checks_state_before_console(self):
        self.awaiting_boot("created")
        ctrl = self.parent / "portable"
        shutil.copytree(netboot.SKILL.parent, ctrl)
        pin = netboot.recovery.load_ledger(self.run)["runtime_rev"]
        (ctrl / "runtime.rev").write_text("e" * 40)
        home = self.parent / "isolated"
        cache = home / ".cache/hetzner-brain/runtimes"
        cache.mkdir(parents=True, mode=0o700)
        checkout = cache / pin
        git = shutil.which("git")
        env = dict(PATH=os.environ["PATH"], HOME=str(home), GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
        for cmd in (["init", "--quiet", str(checkout)], ["fetch", "--quiet", "--depth=1", str(ROOT), pin],
                    ["checkout", "--quiet", "--detach", pin]):
            subprocess.run([git, *cmd], cwd=checkout if checkout.exists() else self.parent, env=env,
                           check=True, capture_output=True)
        calls = self.parent / "calls"
        for tool in ("git", "terraform", "hcloud"):
            path = self.parent / tool
            path.write_text("#!" + sys.executable + "\nimport os, sys\nfrom pathlib import Path\n"
                            + f"if {tool!r} == 'git' and 'fetch' not in sys.argv: os.execv({git!r}, [{git!r}, *sys.argv[1:]])\n"
                            + f"with Path({str(calls)!r}).open('a') as out: out.write({tool!r} + chr(10))\n"
                            + "sys.exit(1)\n")
            path.chmod(0o700)
        env.update(PATH=str(self.parent) + ":" + env["PATH"], HCLOUD_TOKEN="test-only")

        def invoke(server):
            calls.unlink(missing_ok=True)
            entry = [sys.executable, "-B", str(ctrl / "scripts/mac_prompt.py")]
            if sys.platform != "darwin":
                # Exercise the same __main__ guard on Linux without launching Terminal.
                entry = [sys.executable, "-IB", "-c", "import runpy,sys; from pathlib import Path; "
                         "sys.argv.pop(0); sys.platform='darwin'; sys.path.insert(0,str(Path(sys.argv[0]).parent)); "
                         "runpy.run_path(sys.argv[0],run_name='__main__')", str(ctrl / "scripts/mac_prompt.py")]
            proc = subprocess.run([*entry, "recover-netboot", str(self.run), str(server)], cwd=self.parent,
                                  env=env, capture_output=True)
            self.assertNotEqual(proc.returncode, 0)
            return (calls.read_text().splitlines() if calls.exists() else []), proc.stderr

        before = (self.run / "ledger.json").read_bytes()
        self.assertEqual(invoke(11)[0], [])
        commands, error = invoke(10)
        if (checkout / "skills/setup-hetzner-brain/scripts/goose_server.py").is_file():
            self.assertEqual(set(commands), {"terraform"})  # disputed state stops before hcloud/console
        else:
            # A working tree can be testing the new launcher against a pin that still opens a window.
            self.assertEqual(commands, [])
            self.assertIn(b"original pinned release", error)
        self.assertEqual((self.run / "ledger.json").read_bytes(), before)
        checkout.rename(self.parent / "unavailable")
        self.assertEqual(invoke(10)[0], ["git"])
        self.assertEqual((self.run / "ledger.json").read_bytes(), before)

    def test_recovery_rechecks_requested_id_under_run_lock(self):
        self.awaiting_boot("created")
        self.inventory["server"][0]["status"] = "running"
        before = (self.run / "ledger.json").read_bytes()
        with patch.dict(os.environ, {"BRAIN_RECOVERY_SERVER_ID": "11"}), \
                patch.object(netboot.hetzner, "hcloud", side_effect=AssertionError), \
                patch.object(netboot, "tf", side_effect=AssertionError), self.assertRaisesRegex(SystemExit, "server ID"):
            self.cli("resume", "--step", "recover")
        self.assertEqual((self.run / "ledger.json").read_bytes(), before)
        with patch.dict(os.environ, {"BRAIN_RECOVERY_SERVER_ID": "10"}), patch.object(sys, "platform", "darwin"), \
                patch.object(netboot.recovery, "launch_recovery") as broker:
            self.cli("resume", "--step", "recover")
            broker.assert_called_once_with(self.run.resolve(), 10, netboot.mac_prompt.launch)

    @unittest.skipUnless(shutil.which("age") and shutil.which("age-keygen"), "age tools required")
    def test_power_and_private_prompts_do_not_confirm_an_expired_receipt(self):
        self.pending_fixture()
        server = self.inventory["server"][0]
        server["status"] = "off"
        def api(command, path, *args, **kwargs):
            if (command, path) == ("server", "poweron"):
                self.assertEqual((args, kwargs), ((10,), {"action": True}))
                server["status"] = "running"
                return None
            return self.hcloud(command, path, *args)
        with patch.object(netboot.hetzner, "hcloud", side_effect=api):
            self.cli("resume", "--step", "power-on")
            self.cli("resume", "--step", "power-on")
        with patch.object(netboot.mac_prompt, "require_owner_tty"), patch("builtins.input", return_value="SHOW 10"):
            (self.parent / "identity").unlink()
            with self.assertRaisesRegex(SystemExit, "identity is unavailable"):
                self.cli("resume", "--step", "unlock")
        self.assertEqual(json.loads(self.cli("status"))["stage"], "receipt-pending")
        self.assertEqual(len(self.applied), 1)

    @unittest.skipUnless(shutil.which("age") and shutil.which("age-keygen"), "age tools required")
    def test_resume_cancels_when_server_starts_while_verifying_recovery_copies(self):
        self.console_fixture("disk-approved")
        self.server["status"] = "off"
        read_copies = netboot.postboot.read_copies

        def change_after_check(*args):
            result = read_copies(*args)
            self.server["status"] = "running"
            return result

        with patch.object(netboot.postboot, "read_copies", change_after_check), self.assertRaises(SystemExit):
            self.cli("resume", "--step", "power-on")
        self.assertNotIn("unlock_console", netboot.recovery.load_ledger(self.run))

    @unittest.skipUnless(shutil.which("age") and shutil.which("age-keygen"), "age tools required")
    def test_power_on_refreshes_after_reading_copies_before_cloud_action(self):
        from argparse import Namespace
        self.pending_fixture()
        ledger = netboot.recovery.load_ledger(self.run) | {"power": "off", "stage": "disk-approved"}
        netboot.recovery.write_ledger(self.run, ledger)
        events = []
        read_copies = netboot.postboot.read_copies

        def read(*args):
            payload = read_copies(*args)
            events.append("read")
            return payload

        def refresh():
            events.append("refresh")
            raise SystemExit("stale power")

        with patch.object(netboot.postboot, "read_copies", new=read), \
                patch.object(netboot.hetzner, "hcloud", side_effect=AssertionError("power-on after drift")), \
                self.assertRaisesRegex(SystemExit, "stale power"):
            netboot.postboot.postboot(self.run, ledger, Namespace(step="power-on"), refresh=refresh)
        self.assertEqual(events, ["read", "refresh"])
        self.assertNotIn("unlock_console", netboot.recovery.load_ledger(self.run))

    @unittest.skipUnless(shutil.which("age") and shutil.which("age-keygen"), "age tools required")
    def test_private_display_refuses_redirects_before_disarming_unlock(self):
        self.console_fixture("disk-approved")
        self.power_on()
        for step in ("unlock", "admin-password"):
            with self.subTest(step=step), patch.object(netboot.mac_prompt, "require_owner_tty",
                                                      side_effect=SystemExit("private terminal")), \
                    patch("builtins.input", side_effect=self.fail), self.assertRaisesRegex(SystemExit, "private terminal"):
                self.cli("resume", "--step", step)
            self.assertEqual(netboot.recovery.load_ledger(self.run)["unlock_console"], "armed")

    @unittest.skipUnless(shutil.which("age") and shutil.which("age-keygen"), "age tools required")
    def test_confirmation_cannot_survive_lost_foreground_terminal_or_interrupted_input(self):
        from contextlib import redirect_stdout

        self.console_fixture("disk-approved")
        self.power_on()
        ledger = netboot.recovery.load_ledger(self.run)
        for calls, answers in (([None, SystemExit("private terminal")], ["SHOW 10"]), ([None], [EOFError()])):
            with self.subTest(answers=answers), redirect_stdout(io.StringIO()) as output, \
                    patch.object(netboot.mac_prompt, "require_owner_tty", side_effect=calls), \
                    patch("builtins.input", side_effect=answers), self.assertRaises(SystemExit):
                netboot.postboot.reveal(self.run, ledger, "unlock")
            self.assertNotIn("1"*48, output.getvalue())
            self.assertEqual(netboot.recovery.load_ledger(self.run)["unlock_console"], "armed")
        with redirect_stdout(io.StringIO()) as output, patch.object(netboot.mac_prompt, "require_owner_tty"), \
                patch("builtins.input", side_effect=["SHOW 10", EOFError()]), self.assertRaises(SystemExit):
            netboot.postboot.reveal(self.run, ledger, "unlock")
        self.assertIn("1"*48, output.getvalue())
        self.assertTrue(output.getvalue().endswith("\x1b[?1049l"))
        self.assertNotIn("unlock_console", netboot.recovery.load_ledger(self.run))

    @unittest.skipUnless(shutil.which("age") and shutil.which("age-keygen"), "age tools required")
    def test_owner_reads_one_password_only_in_foreground_private_terminal(self):
        self.console_fixture("disk-approved")
        self.power_on()
        with patch.object(netboot.mac_prompt, "require_owner_tty"), \
                patch("builtins.input", side_effect=["wrong", "SHOW 10", "", "SHOW 10", ""]):
            with self.assertRaisesRegex(SystemExit, "Cancelled"):
                self.cli("resume", "--step", "unlock")
            for step, expected, omitted in (("unlock", "1"*48, "2"*48), ("admin-password", "2"*48, "1"*48)):
                output = self.cli("resume", "--step", step)
                self.assertIn("\x1b[?1049h", output)
                self.assertTrue(output.endswith("\x1b[?1049l"))
                self.assertIn(expected, output)
                self.assertNotIn(omitted, output)
                self.assertNotIn("3"*40, output)
                self.assertNotIn("unlock_console", netboot.recovery.load_ledger(self.run))

    def test_fresh_plan_through_missing_state_and_reviewed_teardown(self):
        import json

        self.assertIn("Monthly gross server 9.75 + IPv4 0.55 = 10.30 EUR", self.cli("plan", *self.first))
        self.assertEqual(self.run.stat().st_mode & 0o777, 0o700)
        inputs = json.loads((self.run / "inputs.json").read_bytes())
        self.assertEqual(inputs["owner_ssh_public_key"], self.PUBLIC)
        self.assertLessEqual(len(inputs["user_data"].encode()), 32768)
        self.assertNotIn("identity_file", inputs)
        approval = self.approve()
        with self.assertRaises(SystemExit):
            self.cli("apply", "--approve", "wrong")
        self.amount = "10"
        with self.assertRaisesRegex(SystemExit, "price"):
            self.cli("apply", "--approve", approval)
        self.assertEqual(self.applied, [])
        self.amount = "9.75"
        self.plan["variables"]["location"]["value"] = "fsn1"
        with self.assertRaisesRegex(SystemExit, "inputs"):
            self.cli("apply", "--approve", approval)
        self.cli("plan")
        reviewed = (self.run / "review.tfplan").read_bytes()
        self.cli("apply", "--approve", self.approve())
        self.assertEqual(self.applied, [reviewed])
        purchase = netboot.recovery.load_ledger(self.run)["approved_apply"]
        self.assertEqual(purchase["plan_sha256"], netboot.digest(reviewed))
        self.assertIn("Monthly gross", purchase["summary"][-1])
        self.assertEqual(json.loads(self.cli("status"))["stage"], "created")
        self.ids = {}
        self.assertEqual(json.loads(self.cli("status"))["server_id"], 10)
        self.assertEqual(self.ids, self.state)
        self.assertEqual(self.cli("plan").count("no-op"), 3)
        self.assertIn("No changes", self.cli("apply", "--approve", self.approve()))
        self.assertEqual(self.applied, [reviewed])
        self.assertIn("Auto-delete primary IP IDs 41, 42", self.cli("destroy"))
        self.inventory["server"][0]["volumes"] = [99]
        with self.assertRaisesRegex(SystemExit, "attachments"):
            self.cli("destroy", "--approve", self.approve())
        self.inventory["server"][0]["volumes"] = []
        self.cli("destroy", "--approve", self.approve())
        self.assertEqual(json.loads(self.cli("status"))["stage"], "destroyed")
        with self.assertRaisesRegex(SystemExit, "retired"):
            self.cli("plan")

    def test_lost_response_with_empty_api_is_journaled_across_commands(self):
        self.cli("plan", *self.first)
        self.timeout_next_apply = True
        with self.assertRaisesRegex(SystemExit, "Timed out"):
            self.cli("apply", "--approve", self.approve())
        with self.assertRaisesRegex(SystemExit, "unresolved"):
            self.cli("plan")
        self.assertEqual(self.plans, ["apply"])
        self.inventory = self.created
        with self.assertRaisesRegex(SystemExit, "saved ID"):
            self.cli("status")
        self.ids = dict(self.state)
        self.assertIn("created", self.cli("status"))
        self.assertEqual(self.cli("plan").count("no-op"), 3)

    def test_timeout_prefix_preserves_verified_id_without_a_complete_start_set(self):
        import json
        import subprocess

        self.cli("plan", *self.first)
        hook = {"resource": {"addr": netboot.ADDRESSES["firewall"]}, "action": "create"}
        lines = [{"type": "version", "terraform": "1.16.2"}, {"type": "apply_start", "hook": hook},
                 {"type": "apply_complete", "hook": dict(hook, id_key="id", id_value="20")}]
        output = ("\n".join(map(json.dumps, lines)) + '\n{"type":"apply_sta').encode()
        def timed_out(run, cmd, *flags, journal=None):
            if cmd == "apply":
                with patch.object(subprocess, "run", side_effect=subprocess.TimeoutExpired("terraform", 600, output=output)):
                    return self.real_tf(run, cmd, *flags, journal=journal)
            return self.terraform(run, cmd, *flags, journal=journal)
        with patch.object(netboot, "tf", side_effect=timed_out), self.assertRaises(subprocess.TimeoutExpired):
            self.cli("apply", "--approve", self.approve())
        self.assertEqual(netboot.recovery.load_ledger(self.run).get("firewall_id"), 20)
        self.inventory["firewall"] = [dict(self.created["firewall"][0], applied_to=[])]
        status = json.loads(self.cli("status"))
        self.assertEqual(self.ids, state(("firewall", 20)))
        self.assertEqual(status["write_pending"], "apply")
        with self.assertRaisesRegex(SystemExit, "unresolved"):
            self.cli("destroy")

    def test_unclassified_failure_with_no_starts_keeps_empty_run_paused(self):
        import json

        self.cli("plan", *self.first)
        ledger = netboot.recovery.load_ledger(self.run)
        ledger.update(write_pending="apply")
        events = [{"type": "version", "terraform": "1.16.2"},
                  {"type": "diagnostic", "diagnostic": {"severity": "error", "summary": "Connection interrupted"}}]
        netboot.record_create_events(self.run, ledger, b"\n".join(json.dumps(e).encode() for e in events), 1)
        with self.assertRaisesRegex(SystemExit, "unresolved"):
            self.cli("plan")

    def test_terminal_prewrite_rejection_requires_clean_state_inventory_and_fresh_review(self):
        import json
        import subprocess

        self.cli("plan", *self.first)
        old_code = self.approve()
        def stale(run, cmd, *flags, journal=None):
            if cmd == "apply":
                events = [{"type": "version", "terraform": "1.16.2"}, {"type": "diagnostic", "diagnostic":
                          {"severity": "error", "summary": "Saved plan is stale"}}]
                output = ("\n".join(map(json.dumps, events)) + "\n").encode()
                with patch.object(subprocess, "run", return_value=subprocess.CompletedProcess([], 1, output)):
                    return self.real_tf(run, cmd, *flags, journal=journal)
            return self.terraform(run, cmd, *flags, journal=journal)
        with patch.object(netboot, "tf", side_effect=stale), self.assertRaises(SystemExit):
            self.cli("apply", "--approve", old_code)
        self.inventory["volume"] = [{"id": 99}]
        with self.assertRaisesRegex(SystemExit, "inventory"):
            self.cli("plan")
        self.inventory["volume"] = []
        self.ids = state(("firewall", 20))
        with self.assertRaises(SystemExit):
            self.cli("plan")
        self.ids = {}
        with self.assertRaises(SystemExit):
            self.cli("apply", "--approve", old_code)
        self.cli("plan")
        self.assertNotEqual(old_code, self.approve())
        self.assertEqual(self.applied, [])

    def test_native_backend_lock_blocks_active_writer_and_allows_stale_metadata(self):
        import shutil
        import signal
        import subprocess
        import time

        if not shutil.which("terraform"):
            self.skipTest("Requires Terraform for the real local-backend lock.")
        self.cli("plan", *self.first)
        workspace = self.run / "terraform"
        helper = self.parent / "builtin"
        helper.mkdir()
        (helper / "main.tf").write_text('resource "terraform_data" "hold" {\n'
                                        'provisioner "local-exec" { command = "sleep 10" }\n}\n')
        env = dict(PATH=os.environ["PATH"], HOME=str(helper), CHECKPOINT_DISABLE="1", TF_CLI_CONFIG_FILE=os.devnull)
        args = ["terraform", f"-chdir={helper}", "apply", "-auto-approve", f"-state={workspace / 'terraform.tfstate'}"]
        lock_info = workspace / ".terraform.tfstate.lock.info"
        with subprocess.Popen(args, env=env, start_new_session=True, stdin=subprocess.DEVNULL,
                              stdout=subprocess.DEVNULL, stderr=subprocess.PIPE) as child:
            try:
                deadline = time.monotonic() + 5
                while not lock_info.exists() and time.monotonic() < deadline and child.poll() is None:
                    time.sleep(.03)
                self.assertTrue(lock_info.is_file())
                with self.assertRaisesRegex(SystemExit, "active Terraform writer"):
                    self.cli("status")
            finally:
                if child.poll() is None:
                    os.killpg(child.pid, signal.SIGKILL)
                child.communicate(timeout=5)
        self.assertTrue(lock_info.is_file())
        self.assertIn("planned", self.cli("status"))
        subprocess.run(["terraform", f"-chdir={helper}", "plan", "-input=false",
                        f"-state={workspace / 'terraform.tfstate'}"], env=env, check=True, capture_output=True, timeout=10)
        lock_info.unlink(missing_ok=True)
        lock_info.symlink_to(self.pub)
        with self.assertRaises(SystemExit):
            self.cli("status")

    def test_status_repairs_interrupted_provider_cache_and_preserves_the_saved_plan(self):
        self.cli("plan", *self.first)
        provider = self.run / "tf-data/providers/test-platform/hcloud"
        plan = (self.run / "review.tfplan").read_bytes()
        approval = self.approve()
        for damage in ("truncated", "other-platform"):
            with self.subTest(damage=damage):
                if damage == "truncated":
                    provider.write_bytes(b"partial")
                else:
                    provider.rename(provider.parent.parent / "other-platform")
                self.assertIn("planned", self.cli("status"))
                self.assertTrue(provider.is_file() and provider.read_bytes() == b"complete package")
        with patch.object(netboot, "tf", wraps=self.terraform) as calls:
            self.assertIn("planned", self.cli("status"))
            self.assertNotIn("init", [call.args[1] for call in calls.call_args_list])
        self.assertEqual((self.run / "review.tfplan").read_bytes(), plan)
        self.assertEqual(self.approve(), approval)
        self.assertEqual(self.applied, [])

    def test_duplicate_owner_key_blocks_first_plan(self):
        self.inventory["ssh_key"] = [{"name": "previous-key", "public_key": self.PUBLIC + " old comment",
                                     "labels": {}, "id": 30}]
        with self.assertRaisesRegex(SystemExit, "fresh owner-controlled"):
            self.cli("plan", *self.first)
        self.assertEqual(self.plans, [])
        self.assertEqual(self.applied, [])

    def test_proven_partial_apply_can_be_retired_without_buying_a_server(self):
        import json

        self.baseline["volume"] = [{"id": 900}]
        self.inventory = dict(self.baseline)
        self.cli("plan", *self.first)
        self.timeout_next_apply = True
        with self.assertRaisesRegex(SystemExit, "Timed out"):
            self.cli("apply", "--approve", self.approve())
        self.inventory["firewall"] = [dict(self.created["firewall"][0], applied_to=[])]
        self.ids = state(("firewall", 20))
        with self.assertRaisesRegex(SystemExit, "unresolved"):
            self.cli("destroy")
        ledger = netboot.recovery.load_ledger(self.run)
        hook = {"action": "create", "resource": {"addr": netboot.ADDRESSES["firewall"]}}
        events = [{"type": "version", "terraform": "1.16.2"},
                  {"type": "apply_start", "hook": hook},
                  {"type": "apply_complete", "hook": dict(hook, id_key="id", id_value="20")},
                  {"type": "diagnostic", "diagnostic": {"severity": "error"}}]
        def exited(output):
            return "\n".join(json.dumps(e) for e in output).encode()
        # A started server request without a verified ID is still unresolved.
        pending = {"type": "apply_start", "hook": {"action": "create", "resource": {"addr": netboot.ADDRESSES["server"]}}}
        uncertain = dict(ledger)
        netboot.record_create_events(self.parent, uncertain, exited(events[:-1] + [pending, events[-1]]), 1)
        netboot.reconcile(uncertain, self.inventory, self.ids)
        self.assertEqual(uncertain["write_pending"], "apply")
        netboot.record_create_events(self.run, ledger, exited(events), 1)
        self.ids = {}  # the recorded Terraform completion ID also supports a verified import
        self.assertIn("partial", self.cli("status"))
        with self.assertRaisesRegex(SystemExit, "partial"):
            self.cli("plan")
        output = self.cli("destroy")
        self.assertIn("hcloud_firewall.brain delete ID 20", output)
        self.assertNotIn("hcloud_server.brain", output)
        self.cli("destroy", "--approve", self.approve())
        self.assertEqual(self.inventory["volume"], [{"id": 900}])
        self.assertIn("destroyed", self.cli("status"))

    def test_concurrent_resume_and_changed_project_block_all_commands(self):
        self.cli("plan", *self.first)
        with netboot.recovery.exclusive(self.run / "run.lock"), self.assertRaisesRegex(SystemExit, "owns"):
            self.cli("apply", "--approve", self.approve())
        with patch.dict(os.environ, {"HCLOUD_TOKEN": "other"}), self.assertRaisesRegex(SystemExit, "project"):
            self.cli("destroy")
        self.assertEqual(self.applied, [])


class Isolation(unittest.TestCase):
    def test_inherited_selectors_cannot_redirect_terraform(self):
        import subprocess
        hostile = dict(TF_WORKSPACE="other", TF_CLI_ARGS_apply="-replace=hcloud_server.brain",
                       TF_VAR_run_id="foreign", TF_DATA_DIR="/foreign", HCLOUD_ENDPOINT="https://invalid",
                       HCLOUD_TOKEN="synthetic")
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, hostile), patch.object(
                subprocess, "run", return_value=subprocess.CompletedProcess([], 0, b"{}")) as runner:
            netboot.tf(Path(tmp), "show", "-json")
            env = runner.call_args.kwargs["env"]
            self.assertEqual(env["TF_DATA_DIR"], str(Path(tmp) / "tf-data"))
            self.assertEqual(env["HCLOUD_TOKEN"], "synthetic")
            self.assertEqual(env["TF_CLI_CONFIG_FILE"], os.devnull)
            self.assertFalse({"TF_WORKSPACE", "TF_CLI_ARGS_apply", "TF_VAR_run_id", "HCLOUD_ENDPOINT"} & set(env))

    def test_no_creation_if_local_recovery_is_unusable(self):
        from argparse import Namespace
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {"HCLOUD_TOKEN": "synthetic", "HCLOUD_CONTEXT": ""}), \
                patch.object(netboot.recovery, "preflight", side_effect=SystemExit("identity")), \
                patch.object(netboot.hetzner, "hcloud") as api, self.assertRaisesRegex(SystemExit, "identity"):
            args = Namespace(project="trial", ssh_public_key=Path(tmp) / "key.pub", identity=Path(tmp) / "identity",
                             recipient="age1" + "q" * 58, run_id="run")
            try:
                netboot.prepare(Path(tmp), args)
            finally:
                api.assert_not_called()
