"""Drive the supervised purchase from the real CLI with isolated cloud and guest boundaries."""
from contextlib import ExitStack, redirect_stderr
import io
import json
import os
from pathlib import Path
import secrets
import sys
from types import SimpleNamespace
from unittest.mock import patch

import test_netboot_lifecycle as lifecycle

brain = lifecycle.netboot
MARKER = "terraform_data.desktop[0]"
LOCAL = {"address": MARKER, "mode": "managed", "type": "terraform_data", "name": "desktop", "index": 0,
         "provider_name": "terraform.io/builtin/terraform"}


class ThroughDesktop(lifecycle.ProvisioningFixture):
    def setUp(self):
        super().setUp()
        os.environ.pop("TOGETHER_API_KEY", None)
        os.environ.pop("TS_AUTHKEY", None)
        self.credential = {"TS_AUTHKEY": f"tskey-auth-{secrets.token_hex(6)}-{secrets.token_hex(15)}",
                           "TOGETHER_API_KEY": secrets.token_hex(25)}
        self.run = self.run.resolve()
        self.backup = self.parent.resolve() / "separate.age"
        self.created["server"][0]["status"] = "running"
        self.proof = None
        self.calls = []
        self.guarded = False
        self.profile = self.parent / "settings.json"
        self.profile.write_text('{"theme":"dark"}')
        self.mocks = ExitStack()
        self.addCleanup(self.mocks.close)
        self.mocks.enter_context(redirect_stderr(io.StringIO()))
        read_fd, write_fd = os.pipe()
        self.reader = self.mocks.enter_context(os.fdopen(read_fd, "rb", buffering=0))
        self.writer = self.mocks.enter_context(os.fdopen(write_fd, "wb", buffering=0))
        self.mocks.enter_context(patch.object(brain, "sys", SimpleNamespace(
            platform="darwin", stdin=self.reader, executable=sys.executable)))

    def terraform(self, run, cmd, *flags, **kwargs):
        self.assertFalse(self.guarded, "A second CLI command entered the active Terraform transaction")
        result = super().terraform(run, cmd, *flags, **kwargs)
        if cmd == "plan" and self.plan["variables"].get("setup_desktop", {}).get("value"):
            action = "delete" if "-destroy" in flags else "no-op" if self.proof else "create"
            if action != "delete" or self.proof:
                after = self.proof or {"input": {"run_id": "test", "ids": {}}}
                change = {"actions": [action], "before": self.proof, "after": None if action == "delete" else after,
                          "after_unknown": {"id": True, "input": {"ids": dict.fromkeys(self.state, True)}}}
                self.plan["resource_changes"].append(LOCAL | {"change": change})
        if cmd == "apply":
            self.proof = None
        if cmd == "show" and len(flags) == 1 and self.proof:
            state = json.loads(result)
            state["values"]["root_module"]["resources"].append(LOCAL | {"values": self.proof})
            return json.dumps(state)
        return result

    def plan_desktop(self):
        with patch.dict(os.environ, self.credential):
            summary = self.cli("plan", *self.first, "--through-desktop")
        self.assertIn("Desktop", summary)
        self.assertTrue(json.loads((self.run / "inputs.json").read_text())["setup_desktop"])
        for filename in ("inputs.json", "ledger.json", "review.tfplan"):
            self.check_public((self.run / filename).read_text())
        self.mocks.enter_context(patch.object(brain.mac_desktop, "PROFILE", self.profile))
        self.mocks.enter_context(patch.object(brain.mac_desktop, "require_quit"))
        self.capture = self.mocks.enter_context(patch.object(brain.mac_desktop, "capture", side_effect=self.ready))
        self.mocks.enter_context(patch.object(brain.netboot_session, "apply", side_effect=self.session))
        self.completion = self.mocks.enter_context(patch.object(brain.netboot_install, "complete", side_effect=self.guest))

    def ready(self, command, *args):
        if command.endswith("ssh-add"):
            self.assertIn("-T", args)
            self.assertEqual(Path(args[-1]).read_text().strip(), self.PUBLIC)
            return ""
        if command == "tailscale":
            return json.dumps({"BackendState": "Running", "Self": {"Online": True, "ID": "mac"}, "Peer": {}})
        self.assertTrue(command.endswith("plutil"))
        return "1.50.1"

    def check_public(self, text):
        for value in self.credential.values():
            self.assertNotIn(value, text)

    def events(self, state):
        items = [{"type": "version", "terraform": "1.16.2"}]
        for address, number in state.items():
            hook = {"resource": {"addr": address}, "action": "create"}
            items += [{"type": "apply_start", "hook": hook},
                      {"type": "apply_complete", "hook": hook | {"id_key": "id", "id_value": str(number)}}]
        return b"\n".join(json.dumps(item).encode() for item in items)

    def session(self, command, env, run, run_id, on_events, complete):
        self.calls.append(command)
        self.assertEqual(command, ["terraform", f"-chdir={self.run / 'terraform'}", "apply", "-json",
                                   "-input=false", "-lock-timeout=10s", str(self.run / "review.tfplan")])
        self.check_public(str((command, env)))
        self.assertEqual((run, run_id), (self.run, "test"))
        self.assertEqual(brain.recovery.load_ledger(run)["write_pending"], "apply")
        self.ids, self.inventory = dict(self.state), self.created
        self.guarded = True
        try:
            on_events(self.events(self.state), None)
            complete(dict(self.state), lambda: self.assertTrue(self.guarded))
            self.assertEqual(brain.recovery.load_ledger(run)["stage"], "desktop-verified")
            data = {"run_id": run_id, "ids": self.ids}
            uuid = "50d6c654-6e27-4c23-907d-bcfdc844687b"
            self.proof = {"id": uuid, "input": data, "output": data}
            on_events(self.events(self.state | {MARKER: uuid}), 0)
        finally:
            self.guarded = False

    def guest(self, run, ledger, inputs, refresh, lock_fd, *, guard):
        guard()
        self.assertTrue(self.guarded)
        self.assertTrue(os.path.samestat(os.fstat(lock_fd), (run / "run.lock").stat()))
        self.assertEqual(ledger["stage"], "created")
        self.assertEqual(ledger["live_ids"], self.ids)
        self.assertIsNone(ledger["write_pending"])
        self.assertEqual(inputs.backup, self.backup)
        self.assertTrue(inputs.ts_authkey == self.credential["TS_AUTHKEY"])
        self.assertTrue(inputs.together_api_key == self.credential["TOGETHER_API_KEY"])
        self.check_public(str(inputs))
        refresh()
        ledger.update(stage="desktop-verified", boot_id="current", desktop_pairing_sha256="4" * 64)
        brain.recovery.write_ledger(run, ledger)

    def purchase(self, *flags, keys=None):
        with patch.dict(os.environ, self.credential if keys is None else keys):
            return self.cli("apply", "--approve", self.approve(), "--backup", str(self.backup), *flags)

    def test_one_apply_to_desktop_then_noop_and_independent_retirement(self):
        self.plan_desktop()
        output = self.purchase()
        self.assertIn("desktop-verified", output)
        self.check_public(output + (self.run / "ledger.json").read_text())
        self.cli("plan")
        self.assertIn("No changes", self.cli("apply", "--approve", self.approve()))
        self.retire()
        self.assertEqual(len(self.calls), 1)
        self.completion.assert_called_once()

    def retire(self):
        self.cli("destroy")
        self.assertIn("destroyed", self.cli("destroy", "--approve", self.approve()))
        self.assertFalse(self.ids or self.proof)

    def test_missing_key_invalid_key_and_cancel_are_pre_purchase(self):
        self.plan_desktop()
        for keys in ({}, {"TS_AUTHKEY": ""}, {"TOGETHER_API_KEY": "tgo_invalid"}):
            with self.assertRaises(SystemExit):
                self.purchase(keys=keys)
        with patch.object(brain.netboot_credentials, "ask", side_effect=SystemExit("Cancelled")), \
                self.assertRaisesRegex(SystemExit, "Cancelled"):
            self.purchase("--ask-keys", keys={})
        self.assertEqual(self.calls, [])
        with patch.object(brain.netboot_credentials, "ask", side_effect=self.credential.get) as ask:
            self.purchase("--ask-keys", keys={"TS_AUTHKEY": self.credential["TS_AUTHKEY"]})
            ask.assert_called_once_with("TOGETHER_API_KEY")

    def test_wrong_options_profile_or_backup_cannot_spend(self):
        self.plan_desktop()
        self.assertEqual(self.calls, [])
        for flags in ([], ["--backup", "relative"], ["--backup", str(self.run / "internal")],
                      ["--backup", str(self.pub)], ["--back", str(self.backup)], ["--backup", str(self.backup)] * 2):
            with self.subTest(flags=flags), patch.dict(os.environ, self.credential), self.assertRaises(SystemExit):
                self.cli("apply", "--approve", self.approve(), *flags)
        self.profile.write_text('{"externalGoosed":{"url":"other"}}')
        with self.assertRaises(SystemExit):
            self.purchase()
        self.assertEqual(self.calls, [])

    def test_wrong_host_or_inactive_tailnet_stops_before_purchase(self):
        self.plan_desktop()
        self.capture.side_effect = lambda cmd, *args: "{}" if cmd == "tailscale" else self.ready(cmd, *args)
        with self.assertRaises(SystemExit):
            self.purchase()
        self.capture.side_effect = lambda cmd, *args: "other" if cmd.endswith("plutil") else self.ready(cmd, *args)
        with self.assertRaises(SystemExit):
            self.purchase()
        self.assertEqual(self.calls, [])

    def test_service_dialog_cannot_approve_new_price(self):
        self.plan_desktop()

        def changed(name):
            self.amount = "32"
            return self.credential[name]

        with patch.object(brain.netboot_credentials, "ask", side_effect=changed), self.assertRaises(SystemExit):
            self.purchase("--ask-keys", keys={})
        self.assertEqual(self.calls, [])

    def test_failed_install_preserves_latest_receipt_and_can_be_retired(self):
        self.plan_desktop()

        def stop(run, ledger, *args, **kwargs):
            ledger.update(stage="receipt-pending", offer_sha256="1" * 64)
            brain.recovery.write_ledger(run, ledger)
            raise SystemExit("Uncertain receipt")

        self.completion.side_effect = stop
        with self.assertRaisesRegex(SystemExit, "Uncertain receipt"):
            self.purchase()
        self.assertEqual(json.loads(self.cli("status"))["stage"], "receipt-pending")
        with self.assertRaises(SystemExit):
            self.cli("plan")
        self.retire()
        self.assertEqual(len(self.calls), 1)

    def test_ledger_change_or_live_firewall_drift_during_setup_invalidates_success(self):
        self.plan_desktop()

        def drift(run, ledger, inputs, refresh, lock_fd, *, guard):
            self.guest(run, ledger, inputs, refresh, lock_fd, guard=guard)
            self.inventory["firewall"][0]["rules"].append("unexpected")

        self.completion.side_effect = drift
        with self.assertRaisesRegex(SystemExit, "Firewall"):
            self.purchase()
        self.assertEqual(len(self.calls), 1)

    def test_omitted_proof_or_foreign_marker_cannot_pass(self):
        self.plan_desktop()
        change = self.plan["resource_changes"].pop()
        with self.assertRaises(SystemExit):
            self.purchase()
        self.plan["resource_changes"].append(change)
        self.assertFalse(self.calls)
        self.purchase()
        self.proof["input"]["run_id"] = "different"
        with self.assertRaises(SystemExit):
            self.cli("destroy")

    def test_state_loss_after_verified_install_recovers_ids_for_retirement(self):
        self.plan_desktop()
        self.purchase()
        self.ids, self.proof = {}, None
        self.assertEqual(json.loads(self.cli("status"))["server_id"], 10)
        self.assertEqual(self.ids, self.state)
        self.retire()

    def test_resumed_destroy_cannot_hide_a_record_still_in_state(self):
        self.plan_desktop()
        self.purchase()
        self.cli("destroy")
        self.plan["resource_changes"].pop()
        with self.assertRaises(SystemExit):
            self.cli("destroy", "--approve", self.approve())
        self.assertEqual(self.ids, self.state)

    def test_no_child_cannot_leave_a_pending_charge(self):
        self.plan_desktop()
        with patch.object(brain.netboot_session, "apply", side_effect=brain.netboot_session.NotStarted()), \
                self.assertRaises(SystemExit):
            self.purchase()
        status = json.loads(self.cli("status"))
        self.assertIsNone(status["write_pending"])
        self.assertEqual(status["stage"], "prepared")
        self.cli("plan")
        self.purchase()

    def test_exit_after_launch_with_no_proof_stays_pending(self):
        self.plan_desktop()
        with patch.object(brain.netboot_session, "apply", side_effect=RuntimeError()), self.assertRaises(RuntimeError):
            self.purchase()
        self.assertEqual(json.loads(self.cli("status"))["write_pending"], "apply")
        with self.assertRaises(SystemExit):
            self.cli("plan")

    def test_eof_or_preloaded_input_rejected_before_spending(self):
        self.plan_desktop()
        self.writer.write(b"ERASE x\n")
        with self.assertRaises(SystemExit):
            self.purchase()
        self.reader.readline()
        self.writer.close()
        with self.assertRaises(SystemExit):
            self.purchase()
        self.assertEqual(self.calls, [])

    def test_no_console_libraries_no_purchase(self):
        self.plan_desktop()
        for dependency in ("websockets.sync.client", "zxingcpp", "PIL"):
            with self.subTest(dependency=dependency), patch.dict(sys.modules, {dependency: None}), \
                    self.assertRaises(SystemExit):
                self.purchase()
        self.assertEqual(self.calls, [])

    def test_cloud_token_cannot_be_used_as_a_service_key(self):
        self.plan_desktop()
        with self.assertRaisesRegex(SystemExit, "TOGETHER_API_KEY"):
            self.purchase(keys=self.credential | {"TOGETHER_API_KEY": os.environ["HCLOUD_TOKEN"]})
        self.assertEqual(self.calls, [])

    def test_account_switch_during_private_entry_is_rejected_before_spend(self):
        self.plan_desktop()
        original = self.ready

        def switched(name):
            self.capture.side_effect = lambda *args: original(*args).replace('"mac"', '"changed"')
            return self.credential[name]

        with patch.object(brain.netboot_credentials, "ask", side_effect=switched), self.assertRaises(SystemExit):
            self.purchase("--ask-keys", keys={})
        self.assertEqual(self.calls, [])

    def test_dialog_cannot_overwrite_a_changed_journal(self):
        self.plan_desktop()

        def changed(name):
            current = brain.recovery.load_ledger(self.run)
            brain.recovery.write_ledger(self.run, current | {"changed": True})
            return self.credential[name]

        with patch.object(brain.netboot_credentials, "ask", side_effect=changed), self.assertRaises(SystemExit):
            self.purchase("--ask-keys", keys={})
        self.assertTrue(brain.recovery.load_ledger(self.run)["changed"])
        self.assertEqual(self.calls, [])

    def test_guest_cannot_start_on_mismatched_creation_events(self):
        self.plan_desktop()
        original = self.events
        with patch.object(self, "events", side_effect=lambda ids: original(ids | {"hcloud_server.brain": 99})), \
                self.assertRaisesRegex(SystemExit, "Creation events"):
            self.purchase()
        self.completion.assert_not_called()

    def test_corrupt_ledger_cannot_be_overwritten_by_a_late_callback(self):
        self.plan_desktop()

        def interfere(run, ledger, inputs, refresh, lock_fd, *, guard):
            brain.recovery.write_ledger(run, ledger | {"stage": "receipt-pending"})
            refresh()

        self.completion.side_effect = interfere
        with self.assertRaises(SystemExit):
            self.purchase()
        self.assertEqual(brain.recovery.load_ledger(self.run)["stage"], "receipt-pending")

    def test_plain_plan_cannot_gain_desktop_authority(self):
        self.cli("plan", *self.first)
        with self.assertRaises(SystemExit):
            self.cli("plan", "--through-desktop")
        with self.assertRaises(SystemExit):
            self.purchase()
        self.assertFalse(self.applied)
