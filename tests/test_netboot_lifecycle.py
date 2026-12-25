"""Exercise run ownership and approval without an account or network."""
from contextlib import ExitStack
import ipaddress
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import netboot  # noqa: E402


def state(*entries):
    return {netboot.ADDRESSES[key]: value for key, value in entries}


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


class Cli(RunFixture):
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
        if cmd == "init":
            (run / "tf-data/providers").mkdir(parents=True, exist_ok=True)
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
