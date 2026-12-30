"""Exercise the one-apply gate without a cloud provider or a server profile."""
from __future__ import annotations

from contextlib import redirect_stderr, redirect_stdout
import io
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
with patch.object(sys, "path", [str(ROOT / "scripts"), *sys.path]):
    import netboot_session

IDS = {"hcloud_firewall.brain": 11, "hcloud_ssh_key.brain": 12, "hcloud_server.brain": 13}


class Session(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.run_dir = Path(self.temp.name).resolve()
        self.workspace = self.run_dir / "terraform"
        self.workspace.mkdir()
        self.env = {"PATH": os.environ["PATH"], "HOME": str(self.run_dir),
                    "CHECKPOINT_DISABLE": "1", "TF_CLI_CONFIG_FILE": os.devnull}
        self.events = []
        self.completed = []
        self.state = {"version": 4, "terraform_version": "1.16.2", "resources": [
            {"type": key.split(".")[0], "name": "brain", "mode": "managed",
             "provider": 'provider["registry.terraform.io/hetznercloud/hcloud"]',
             "instances": [{"attributes": {"id": str(number), "labels": {"brain-run": "trial"}}}]}
            for key, number in IDS.items()]}

    def record(self, output, code):
        self.events.append((output, code))

    def finish(self, ids, guard):
        self.assertEqual(ids, IDS)
        self.assertEqual(len(self.events), 1)
        self.assertIsNone(self.events[0][1])
        markers = [json.loads(line)["type"] for line in self.events[0][0].splitlines()]
        self.assertIn("provision_start", markers)
        self.assertNotIn("provision_complete", markers)
        guard()
        self.completed.append(ids)

    def terraform(self, *args):
        cmd = ["terraform", f"-chdir={self.workspace}", *args]
        return subprocess.run(cmd, env=self.env, stdin=subprocess.DEVNULL, check=True,
                              capture_output=True, timeout=15, umask=0o077).stdout

    def apply_with_local_provider(self, finish):
        module = (ROOT / "terraform/hetzner/main.tf").read_text()
        provisioner = module.split('resource "terraform_data" "setup"')[1].split(
            'provisioner "local-exec"', 1)[1].split("\n}", 1)[0]
        hcl = f'''
resource "terraform_data" "source" {{
  input = {json.dumps({"ids": IDS, "run_id": "trial"})}
}}
resource "terraform_data" "setup" {{
  count = 1
  input = terraform_data.source.output
  provisioner "local-exec"{provisioner}
}}
'''
        (self.workspace / "main.tf").write_text(hcl)
        self.terraform("init", "-backend=false")
        self.terraform("plan", "-out=review.tfplan")

        def builtins(resources, ids):
            self.assertEqual(len(resources), 1)
            self.assertEqual(resources[0]["type"], "terraform_data")
            self.assertEqual(resources[0]["instances"][0]["attributes"]["input"]["value"],
                             {"ids": IDS, "run_id": "trial"})

        with patch.object(netboot_session, "_verify_resources", builtins):
            cmd = ["terraform", f"-chdir={self.workspace}", "apply", "-json", "review.tfplan"]
            netboot_session.apply(cmd, self.env, self.run_dir, "trial", self.record, finish)

    @unittest.skipUnless(shutil.which("terraform"), "Terraform 1.16.2 required")
    def test_real_apply_holds_writer_lock_until_callback_and_releases_before_destroy(self):
        self.apply_with_local_provider(self.finish)
        self.assertEqual(self.completed, [IDS])
        self.assertEqual(self.events[-1][1], 0)
        self.assertTrue(self.events[-1][0].startswith(self.events[0][0]))
        self.assertIn(b'"provision_complete"', self.events[-1][0])
        self.terraform("plan", "-detailed-exitcode")
        self.terraform("destroy", "-auto-approve")
        self.assertEqual(json.loads((self.workspace / "terraform.tfstate").read_bytes())["resources"], [])

    @unittest.skipUnless(shutil.which("terraform"), "Terraform 1.16.2 required")
    def test_failed_callback_taints_only_the_local_record_and_allows_reviewed_destroy(self):
        def disconnect(ids, guard):
            self.finish(ids, guard)
            raise SystemExit("Lost receipt acknowledgment")

        with self.assertRaisesRegex(SystemExit, "Lost receipt acknowledgment"):
            self.apply_with_local_provider(disconnect)

        self.assertEqual(self.completed, [IDS])
        self.assertEqual(self.events[-1][1], 1)
        self.assertFalse((self.workspace / ".terraform.tfstate.lock.info").exists())
        state = json.loads((self.workspace / "terraform.tfstate").read_bytes())
        instances = {r["name"]: r["instances"][0] for r in state["resources"]}
        self.assertEqual(instances["setup"]["status"], "tainted")
        self.assertNotIn("status", instances["source"])

        self.terraform("plan", "-out=retry.tfplan")
        retry = json.loads(self.terraform("show", "-json", "retry.tfplan"))
        actions = {r["address"]: r["change"]["actions"] for r in retry["resource_changes"]}
        self.assertEqual(actions, {"terraform_data.source": ["no-op"], "terraform_data.setup[0]": ["delete", "create"]})

        self.terraform("plan", "-destroy", "-out=destroy.tfplan")
        retire = json.loads(self.terraform("show", "-json", "destroy.tfplan"))
        self.assertEqual({r["address"]: r["change"]["actions"] for r in retire["resource_changes"]},
                         {addr: ["delete"] for addr in actions})
        events = self.terraform("apply", "-json", "destroy.tfplan")
        self.assertNotIn(b'"provision_start"', events)
        self.assertEqual(json.loads((self.workspace / "terraform.tfstate").read_bytes())["resources"], [])

    def simulate(self, *, callback=None, marker="terraform_data.setup[0]", request=None,
                 lock=True, state=None, client="", prelude="", after="", code=0):
        progress = json.dumps({"type": "provision_start", "hook": {
            "resource": {"addr": marker}, "provisioner": "local-exec"}})
        payload = {"ids": IDS, "run_id": "trial"} if request is None else request
        line = (payload if isinstance(payload, bytes) else json.dumps(payload).encode()) + b"\n"
        script = f"""
from pathlib import Path
import fcntl, os, socket, sys, time
os.chdir("terraform")
with Path("terraform.tfstate").open("wb") as state:
    if {lock!r}:
        fcntl.lockf(state, fcntl.LOCK_EX)
    state.write({json.dumps(self.state if state is None else state).encode()!r})
    state.flush()
    print({progress!r}, flush=True)
    {prelude}
    with socket.socket(socket.AF_UNIX) as stream:
        stream.connect(os.environ["BRAIN_SESSION"])
        stream.sendall({line!r})
        {client}
        if stream.recv(3) != b"OK\\n":
            sys.exit(1)
    {after}
    print('{{"type":"provision_complete"}}', flush=True)
    sys.exit({code})
"""
        netboot_session.apply([sys.executable, "-IB", "-c", script], self.env,
                              self.run_dir, "trial", self.record, callback or self.finish)

    def test_gate_requires_exact_request_under_the_launched_writer(self):
        self.simulate()
        self.assertEqual(self.completed, [IDS])
        self.assertEqual(self.events[-1][1], 0)
        self.assertNotIn("BRAIN_SESSION", self.env)

    def test_wrong_request_marker_or_missing_lock_prevents_completion(self):
        for change in [
            {"request": {"ids": IDS, "run_id": "wrong"}},
            {"request": {"ids": {**IDS, "hcloud_server.brain": "13"}, "run_id": "trial"}},
            {"request": {"ids": {**IDS, "hcloud_server.brain": 14}, "run_id": "trial"}},
            {"request": {"ids": IDS, "run_id": "trial", "command": "unused"}},
            {"marker": "terraform_data.setup[1]"},
            {"lock": False},
        ]:
            with self.subTest(change=change), self.assertRaises(RuntimeError):
                self.simulate(**change)
            self.assertEqual(self.completed, [])
            self.assertIsNotNone(self.events[-1][0])

    def test_callback_cancellation_closes_client_and_reports_failure(self):
        def cancel(ids, guard):
            guard()
            raise KeyboardInterrupt

        with self.assertRaises(KeyboardInterrupt):
            self.simulate(callback=cancel)
        self.assertEqual([code for _, code in self.events], [None, 1])

    def test_nonzero_exit_after_verified_callback_still_fails(self):
        with self.assertRaises(RuntimeError):
            self.simulate(code=17)
        self.assertEqual(self.completed, [IDS])
        self.assertEqual(self.events[-1][1], 17)

    def test_replaced_changed_or_unlocked_state_stops_approval(self):
        path = self.workspace / "resume"

        def finish(ids, guard):
            path.touch()
            for _ in range(200):
                if not path.exists():
                    break
                time.sleep(0.005)
            guard()
            self.fail("Guard accepted a changed state or disconnected client")

        for mutation in [
            'state.seek(0); state.write(b" "); state.flush()',
            'Path("terraform.tfstate").rename("saved")',
            'fcntl.lockf(state, fcntl.LOCK_UN)',
            'stream.close()',
        ]:
            with self.subTest(mutation=mutation):
                with self.assertRaises(RuntimeError):
                    self.simulate(callback=finish, client='\n        while not Path("resume").exists(): time.sleep(0.005)'
                                  f'\n        {mutation}\n        Path("resume").unlink()')
                self.assertFalse(path.exists())

    def test_extra_or_ambiguous_resource_never_calls_setup(self):
        for change in ("extra", "foreign", "indexed", "tainted", "duplicate", "module", "provider", "missing"):
            fixture = json.loads(json.dumps(self.state))
            resources = fixture["resources"]
            if change == "extra":
                resources.append(resources[0])
            elif change == "foreign":
                resources[0]["name"] = "other"
            elif change == "indexed":
                resources[0]["instances"][0]["index_key"] = 0
            elif change == "tainted":
                resources[0]["instances"][0]["status"] = "tainted"
            elif change == "duplicate":
                resources[0]["instances"] *= 2
            elif change == "module":
                resources[0]["module"] = "module.nested"
            elif change == "provider":
                resources[0]["provider"] = "unreviewed"
            else:
                resources.pop()
            with self.subTest(change=change), self.assertRaises(RuntimeError):
                self.simulate(state=fixture)
            self.assertEqual(self.completed, [])

    def test_no_callback_even_on_zero_exit_and_no_canary_in_transcript(self):
        words = 'import os; print(\'{"type":"version"}\'); os.write(2, b"PRIVATE" * 200000)'
        with redirect_stdout(io.StringIO()) as out, redirect_stderr(io.StringIO()) as err:
            with self.assertRaises(RuntimeError) as caught:
                netboot_session.apply([sys.executable, "-IB", "-c", words], self.env, self.run_dir,
                                      "trial", self.record, self.finish)
        self.assertEqual(self.events, [(b'{"type":"version"}\n', 0)])
        self.assertNotIn("PRIVATE", out.getvalue() + err.getvalue() + str(caught.exception))
        self.assertEqual(self.completed, [])

    def test_drain_output_while_callback_is_running_without_inheriting_private_data(self):
        marker = self.workspace / "drained"
        fd = os.open(self.workspace / "secret", os.O_CREAT | os.O_RDWR, 0o600)
        self.addCleanup(os.close, fd)
        os.set_inheritable(fd, True)

        def finish(ids, guard):
            for _ in range(200):
                if marker.exists():
                    break
                time.sleep(0.005)
            self.assertTrue(marker.exists())
            self.finish(ids, guard)

        with patch.dict(os.environ, {"PRIVATE_INPUT": "canary"}):
            self.simulate(
                prelude='assert "PRIVATE_INPUT" not in os.environ; '
                        f'assert not os.path.exists("/dev/fd/{fd}") or not '
                        f'os.path.samefile("secret", "/dev/fd/{fd}")',
                client='os.write(2, b"PRIVATE" * 200000); print(\'{"type":"progress","body":"\' + '
                       '\'a\' * 500000 + \'"}\', flush=True); Path("drained").touch()',
                callback=finish)
        self.assertGreater(len(self.events[-1][0]), 500000)
        self.assertNotIn(b"PRIVATE", self.events[-1][0])

    def test_timeout_stops_a_stuck_callback_and_restores_timer(self):
        before = signal.getsignal(signal.SIGALRM)

        def retry_transient_operation(ids, guard):
            try:
                time.sleep(0.4)
            except Exception:
                guard()

        with patch.object(netboot_session, "_SETUP_TIMEOUT", 0.05), self.assertRaises(RuntimeError):
            self.simulate(callback=retry_transient_operation)
        self.assertEqual(signal.getsignal(signal.SIGALRM), before)
        self.assertEqual(signal.getitimer(signal.ITIMER_REAL)[0], 0)
        self.assertEqual(self.events[-1][1], 1)

    def test_bogus_command_still_relays_an_empty_log_without_command_details(self):
        before = os.listdir("/dev/fd")
        for _ in range(3):
            with self.assertRaises(netboot_session.NotStarted) as caught:
                netboot_session.apply(["/bad/path/PRIVATE"], self.env, self.run_dir, "trial", self.record, self.finish)
            self.assertNotIn("PRIVATE", str(caught.exception))
        self.assertEqual(self.events, [(b"", None)] * 3)
        self.assertCountEqual(os.listdir("/dev/fd"), before)

    def test_external_client_cannot_claim_real_process_lock(self):
        payload = json.dumps({"run_id": "trial", "ids": IDS}).encode() + b"\n"
        client = ('import os,socket; s=socket.socket(socket.AF_UNIX); '
                  's.connect(os.environ["BRAIN_SESSION"]); '
                  f's.sendall({payload!r}); s.recv(3)')
        with self.assertRaises(RuntimeError):
            self.simulate(prelude='import subprocess; subprocess.run([sys.executable, "-IB", "-c", '
                          f'{client!r}], start_new_session=True, timeout=5); sys.exit(1)')
        self.assertEqual(self.completed, [])

    def test_busy_alarm_is_never_replaced(self):
        signal.setitimer(signal.ITIMER_REAL, 15)
        try:
            with self.assertRaises(RuntimeError):
                self.simulate()
            self.assertGreater(signal.getitimer(signal.ITIMER_REAL)[0], 0)
            self.assertFalse((self.workspace / "terraform.tfstate").exists())
        finally:
            signal.setitimer(signal.ITIMER_REAL, 0)

    def test_duplicate_provisioning_events_fail(self):
        with self.assertRaises(RuntimeError):
            self.simulate(after='print(\'{"type":"provision_start","hook":{"resource":'
                          '{"addr":"terraform_data.setup[0]"},"provisioner":"local-exec"}}\')')
        self.assertEqual(self.completed, [IDS])

    def test_shutdown_terminates_descendants_that_ignore_term(self):
        script = ('import signal, time, pathlib; signal.signal(signal.SIGTERM, signal.SIG_IGN); '
                  'pathlib.Path("child").touch(); time.sleep(0.8); pathlib.Path("escaped").touch()')
        with self.assertRaises(RuntimeError):
            self.simulate(prelude='import subprocess; subprocess.Popen([sys.executable, "-IB", "-c", '
                          f'{script!r}])\n    while not Path("child").exists(): time.sleep(0.005)'
                          '\n    sys.exit(1)')
        self.assertTrue((self.workspace / "child").exists())
        time.sleep(0.9)
        self.assertFalse((self.workspace / "escaped").exists())

    def test_output_reader_startup_failure_stops_the_process(self):
        with patch("netboot_session.ThreadPoolExecutor.submit", side_effect=OSError()), self.assertRaises(RuntimeError):
            netboot_session.apply(
                [sys.executable, "-IB", "-c", 'import time; time.sleep(3)'],
                self.env, self.run_dir, "trial", self.record, self.finish)
        self.assertLess(self.events[-1][1], 0)

    def test_oversized_log_stops_setup_and_retains_partial_evidence(self):
        with patch.object(netboot_session, "_MAX_OUTPUT", 64), self.assertRaises(RuntimeError):
            self.simulate()
        self.assertEqual(self.completed, [])
        self.assertIn(b'"provision_start"', self.events[-1][0])

    def test_duplicate_request_keys_stop_setup(self):
        payload = json.dumps({"run_id": "trial", "ids": IDS})
        with self.assertRaises(RuntimeError):
            self.simulate(request=('{"run_id":"wrong",' + payload[1:]).encode())
        self.assertEqual(self.completed, [])
