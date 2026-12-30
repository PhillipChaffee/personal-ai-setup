"""Exercise the portable brain skill without cloud credentials, sudo or network."""
import json
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "skills/setup-hetzner-brain"
CHOICE = ("cx33", "fsn1", "45")


class SkillTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.env = dict(PATH=f"{tmp.name}:/usr/bin:/bin:/sbin:/opt/homebrew/bin", HOME=tmp.name,
                        HCLOUD_TOKEN="test-only-runner-credential")

    def run_cli(self, *args):
        result = subprocess.run(args, cwd=self.dir, text=True, capture_output=True,
                                env=self.env, timeout=12)
        output = result.stdout + result.stderr
        for secret in ("test-only-runner-credential", "hidden-password", "test-provider-secret"):
            self.assertNotIn(secret, output)
        return result.returncode, output


# Emulate the external CLI, including uncertain writes and sensitive stderr.
HCLOUD = r"""
import json, os, sys
from pathlib import Path
if "--context" in sys.argv:
    assert sys.argv[sys.argv.index("--context")+1] == "synthetic"
    assert "HCLOUD_TOKEN" not in os.environ
else:
    assert os.environ["HCLOUD_TOKEN"]
path = Path(__file__).parent / "project"
state = json.loads(path.read_text())
for key, expected in state.get("expected_env", {}).items():
    assert os.environ.get(key) == expected
args = sys.argv[1:]
op = " ".join(args[:2])
def option(key):
    return args[args.index("--"+key)+1]
def item(number):
    key, value = option("label").split("=")
    return dict(id=number, name=option("name"), labels={key:value})
if op in ("server list", "firewall list"):
    result = state[args[0]]
    if state["error"] == "context-drift" and op == "server list":
        Path(option("config")).write_text("project changed mid-command")
elif op == "server-type describe":
    result = dict(id=23, name="cx33", architecture=state["arch"], memory=8, cores=4,
                  disk=state.get("disk", 80), locations=[
                      dict(name="fsn1", available=state.get("available", True))])
elif op == "iso describe":
    result = dict(id=45, name=state["iso"], description="", architecture="x86",
                  type=state.get("media_type", "public"))
elif op == "api /pricing":
    def rate(amount):
        return [dict(location="fsn1", price_monthly=dict(gross=amount))]
    result = dict(pricing=dict(currency="EUR", server_types=[dict(id=23, name="cx33",
        prices=rate(state["price"]))], primary_ips=[dict(type="ipv4", prices=rate("0.60")),
        dict(type="ipv6", prices=rate("0.00"))]))
elif op in ("api /servers/77", "api /servers/78", "api /firewalls/66"):
    kind = "server" if "servers" in op else "firewall"
    result = {kind:state[kind][0]}
else:
    state["writes"].append(args)
    path.write_text(json.dumps(state))
    if op == "firewall create":
        fw = dict(item(66), rules=[], applied_to=[])
        state["firewall"].append(fw)
        result = dict(firewall=fw)
    elif op == "server create":
        if "--user-data-from-file" in args:
            assert option("user-data-from-file") == "-"
            (path.parent / "sent-cloud-config").write_bytes(sys.stdin.buffer.read())
        server = dict(item(77), status="off", iso=None, volumes=[],
            server_type=dict(name=option("type")), location=dict(name=option("location")),
            public_net=dict(firewalls=[dict(id=int(option("firewall")), status="applied")]))
        state["server"].append(server)
        if state["error"] == "drift":
            state["firewall"][0]["rules"] = [dict(direction="in")]
        if state["error"] == "extra":
            server["public_net"]["firewalls"].append(dict(id=99, status="applied"))
        result = dict(server=server, root_password="hidden-password")
    elif op == "server attach-iso":
        assert args[2:] == ["77","45"]
        state["server"][0]["iso"] = dict(id=45)
        result = {}
    elif op == "server detach-iso":
        assert args[2:] == ["77"]
        state["server"][0]["iso"] = None
        result = {}
    elif op == "server poweron":
        assert args[2:] == ["77"]
        state["server"][0]["status"] = "running"
        result = {}
    else:
        raise AssertionError(args)
    path.write_text(json.dumps(state))
    if op == "server create" and state["error"] == "timeout":
        sys.exit("hidden-password")
print(json.dumps(result))
"""


class Cloud(SkillTest):
    def setUp(self):
        super().setUp()
        cli = self.dir / "hcloud"
        compile(HCLOUD, str(cli), "exec")
        cli.write_text("#!" + sys.executable + "\n" + HCLOUD)
        cli.chmod(0o700)
        self.file = self.dir / "project"
        self.file.write_text(json.dumps(dict(arch="x86", iso="ubuntu-24.04.3-live-server-amd64.iso",
                                              price="6.00", server=[], firewall=[], writes=[], error="")))

    def project(self, **changes):
        data = json.loads(self.file.read_text())
        if changes:
            data.update(changes)
            self.file.write_text(json.dumps(data))
        return data

    def cloud(self, *args, success=True):
        tool = SKILL / "scripts/hetzner.py"
        self.assertTrue(tool.is_file(), "No CLI to quote, provision or resume a brain")
        code, out = self.run_cli(sys.executable, "-B", tool, *args)
        self.assertEqual(code == 0, success, out)
        return out

    def quote(self):
        out = self.cloud("quote", *CHOICE)
        self.assertIn("6.60 EUR", out)
        self.assertIn("fsn1", out)
        self.assertFalse(self.project()["writes"])
        return re.search(r"approval ([a-f0-9]{16})\b", out)[1]

    def test_unavailable_location_prevents_purchase(self):
        approval = self.quote()
        self.project(available=False)
        self.cloud("create", *CHOICE, approval, success=False)
        self.assertFalse(self.project()["writes"])

    def test_explicit_context_rechecks_credential_store_before_purchase(self):
        del self.env["HCLOUD_TOKEN"]
        self.env["HCLOUD_CONTEXT"] = "synthetic"
        config = self.dir / ".config/hcloud/cli.toml"
        config.parent.mkdir(parents=True)
        config.write_text("dummy")
        approval = self.quote()
        config.write_text("different project")
        self.cloud("create", *CHOICE, approval, success=False)
        self.assertFalse(self.project()["writes"])

    def test_context_change_during_inventory_prevents_writes(self):
        del self.env["HCLOUD_TOKEN"]
        self.env["HCLOUD_CONTEXT"] = "synthetic"
        config = self.dir / ".config/hcloud/cli.toml"
        config.parent.mkdir(parents=True)
        config.write_text("dummy")
        self.project(error="context-drift")
        self.cloud("create", *CHOICE, self.quote(), success=False)
        self.assertFalse(self.project()["writes"])

    def test_repeated_trials_have_distinct_approval_labels(self):
        self.env["BRAIN_RUN"] = "trial-123"
        approval = self.quote()
        self.env["BRAIN_RUN"] = "trial-456"
        self.assertNotEqual(self.quote(), approval)
        self.cloud("create", *CHOICE, approval, success=False)
        self.assertFalse(self.project()["writes"])

    def test_preserve_runner_network_settings_without_cli_overrides(self):
        route = dict(HTTPS_PROXY="http://proxy.invalid:8000", no_proxy="localhost",
                     SSL_CERT_FILE="/trusted/ca.pem")
        self.env.update(route, HCLOUD_ENDPOINT="https://example.invalid", HCLOUD_DEBUG="1",
                        OTHER_SECRET="do-not-forward")
        self.project(expected_env=dict(route, HCLOUD_ENDPOINT=None, HCLOUD_DEBUG=None,
                                       OTHER_SECRET=None))
        self.quote()

    def test_console_load_rejects_mismatched_server_before_request(self):
        approval = self.quote()
        self.cloud("create", *CHOICE, approval)
        for change in [("78", "45", approval), ("77", "46", approval), ("77", "45", "wrong")]:
            out = self.cloud("load", *change, "--fresh", success=False)
            self.assertNotIn("invalid choice", out)
        self.assertEqual(len(self.project()["writes"]), 4)

    def test_mac_console_rejects_wrong_stages_before_console_request(self):
        code = self.quote()
        self.cloud("create", *CHOICE, code)
        for args in [("enroll", "77", code), ("identity", "77", "46", code),
                     ("enroll", "77", "wrong"), ("identity", "78", "45", code)]:
            out = self.cloud(*args, success=False)
            self.assertNotIn("invalid choice", out)
        self.assertEqual(len(self.project()["writes"]), 4)

    def test_first_boot_has_firewall_and_iso(self):
        out = self.cloud("create", *CHOICE, self.quote())
        self.assertIn("77", out)
        writes = self.project()["writes"]
        self.assertEqual([w[:2] for w in writes], [["firewall", "create"], ["server", "create"],
                                                    ["server", "attach-iso"], ["server", "poweron"]])
        self.assertIn("--start-after-create=false", writes[1])
        self.assertNotIn("--volume", writes[1])
        self.assertIn("--user-data-from-file", writes[1])
        sent = (self.dir / "sent-cloud-config").read_bytes()
        self.assertTrue(sent.startswith(b"#cloud-config\n"))
        self.assertNotIn(self.env["HCLOUD_TOKEN"].encode(), sent)
        self.assertEqual(json.loads(sent.split(b"\n", 1)[1])["autoinstall"]["interactive-sections"],
                         ["storage", "identity"])
        self.assertEqual(self.project()["firewall"][0]["name"], "ai-brain-private")

    def test_wrong_approval_changed_cost_or_project_cannot_buy(self):
        approval = self.quote()
        self.cloud("create", *CHOICE, "0" * 16, success=False)
        self.project(price="6.01")
        self.cloud("create", *CHOICE, approval, success=False)
        self.project(price="6.00")
        self.env["HCLOUD_TOKEN"] = "another-project"
        self.cloud("create", *CHOICE, approval, success=False)
        self.assertFalse(self.project()["writes"])

    def test_missing_credentials_and_wrong_media_fail_before_create(self):
        for change in [dict(arch="arm"), dict(arch="x86", iso="ubuntu-22.04-live-server-amd64.iso"),
                       dict(iso="ubuntu-24.04-desktop-amd64.iso")]:
            self.project(**change)
            self.cloud("quote", *CHOICE, success=False)
        del self.env["HCLOUD_TOKEN"]
        self.assertIn("HCLOUD_TOKEN", self.cloud("quote", *CHOICE, success=False))
        self.assertFalse(self.project()["writes"])

    def test_existing_resources_are_never_adopted_by_name(self):
        approval = self.quote()
        self.project(server=[dict(name="ai-brain", id=78)])
        self.cloud("create", *CHOICE, approval, success=False)
        self.project(server=[], firewall=[dict(name="ai-brain-private", id=88, labels={})])
        self.cloud("create", *CHOICE, approval, success=False)
        self.assertFalse(self.project()["writes"])

    def test_timeout_after_purchase_retry_and_status_are_read_only(self):
        approval = self.quote()
        self.project(error="timeout")
        self.cloud("create", *CHOICE, approval, success=False)
        self.cloud("create", *CHOICE, approval, success=False)
        self.assertIn("off", self.cloud("status", "77"))
        self.assertEqual(len(self.project()["writes"]), 2)

    def test_reject_private_iso_even_with_official_looking_name(self):
        self.project(media_type="private")
        self.cloud("quote", *CHOICE, success=False)
        self.assertFalse(self.project()["writes"])

    def test_resume_after_only_firewall_creation_requires_verified_id(self):
        approval = self.quote()
        firewall = dict(name="ai-brain-private", id=66, labels={"brain-install": approval},
                        rules=[], applied_to=[])
        self.project(firewall=[firewall])
        self.cloud("create", *CHOICE, approval, "--firewall-id", "67", success=False)
        firewall["rules"] = [dict(direction="in")]
        self.project(firewall=[firewall])
        self.cloud("create", *CHOICE, approval, "--firewall-id", "66", success=False)
        self.assertFalse(self.project()["writes"])
        firewall["rules"] = []
        self.project(firewall=[firewall])
        self.cloud("create", *CHOICE, approval, "--firewall-id", "66")
        self.assertEqual(len(self.project()["writes"]), 3)

    def test_disk_size_is_in_approval(self):
        quote = self.cloud("quote", *CHOICE)
        self.assertIn("80 GB disk", quote)
        approval = self.quote()
        self.project(disk=160)
        self.cloud("create", *CHOICE, approval, success=False)
        self.assertFalse(self.project()["writes"])

    def test_renamed_server_and_malformed_inventory_cannot_buy(self):
        approval = self.quote()
        for change in [dict(server=[dict(name="renamed", id=80, labels={"brain-install": approval})]),
                       dict(server={}, firewall=[]), dict(server=[], firewall={})]:
            with self.subTest(change=change):
                self.project(**change, writes=[])
                self.cloud("create", *CHOICE, approval, success=False)
                self.assertFalse(self.project()["writes"])

    def test_renamed_firewall_is_an_interrupted_setup(self):
        approval = self.quote()
        self.project(firewall=[dict(name="renamed", id=90, labels={"brain-install": approval})])
        self.cloud("create", *CHOICE, approval, success=False)
        self.assertFalse(self.project()["writes"])

    def test_eject_requires_correct_label_media_and_confirmation(self):
        approval = self.quote()
        self.cloud("create", *CHOICE, approval)
        for args in [("77", "45", approval), ("77", "45", "wrong", "--installed"),
                     ("77", "46", approval, "--installed")]:
            self.cloud("eject", *args, success=False)
        self.assertEqual(len(self.project()["writes"]), 4)
        self.cloud("eject", "77", "45", approval, "--installed")
        self.cloud("eject", "77", "45", approval, "--installed")
        self.assertEqual(self.project()["writes"][4:], [["server", "detach-iso", "77"]])

    def test_changed_installer_invalidates_approval(self):
        approval = self.quote()
        copied = self.dir / "skill"
        shutil.copytree(SKILL, copied)
        with (copied / "scripts/first-boot.sh").open("a") as script:
            script.write("\n# Different release\n")
        rc, _ = self.run_cli(sys.executable, "-B", copied / "scripts/hetzner.py",
                             "create", *CHOICE, approval)
        self.assertNotEqual(rc, 0)
        self.assertFalse(self.project()["writes"])

    def test_changed_firewall_blocks_boot(self):
        for change in ["drift", "extra"]:
            with self.subTest(change=change):
                self.project(error=change, server=[], firewall=[], writes=[])
                self.cloud("create", *CHOICE, self.quote(), success=False)
                self.assertEqual(len(self.project()["writes"]), 2)


class Delivery(SkillTest):
    def test_shipped_portable_pin_starts_the_real_runtime_offline(self):
        skill = self.dir / "installed"
        shutil.copytree(SKILL, skill)
        launcher = skill / "scripts/netboot_runtime.py"
        self.assertTrue((skill / "runtime.rev").is_file(), "Portable release is missing its runtime pin")
        pin = (skill / "runtime.rev").read_text().strip()
        self.assertRegex(pin, r"^[0-9a-f]{40}$")
        self.env.update(GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_NOSYSTEM="1", GIT_ALLOW_PROTOCOL="file")
        checkout = self.dir / "runtime"
        for args in (("init", "--quiet", str(checkout)),
                     ("-C", str(checkout), "fetch", "--quiet", "--depth=1", str(ROOT), pin),
                     ("-C", str(checkout), "checkout", "--quiet", "--detach", pin)):
            code, output = self.run_cli("git", *args)
            self.assertEqual(code, 0, output)
        code, output = self.run_cli(sys.executable, "-IB", launcher, "--checkout", checkout,
                                    "resume", self.dir / "run", "--help")
        self.assertEqual(code, 0, output)
        choices = re.search(r"--step \{([^}]+)\}", output)
        self.assertIsNotNone(choices, output)
        for step in ("power-on", "unlock", "verify-guest", "together", "verify-server", "pairing",
                     "inspect-console", "inspect-disk", "unlock-console"):
            self.assertIn(step, choices[1].split(","))
        self.assertNotIn("desktop", choices[1].split(","))
        for option in ("--ask-key", "--backup", "--approve-disk"):
            self.assertIn(option, output.split())
        ledger = self.dir / "ledger.json"
        ledger.write_text("{}")
        ledger.chmod(0o600)
        for command, options in (("plan", ["--through-server"]),
                                 ("apply", ["--backup", "--ask-keys", "--approve", "--unlock-once"])):
            code, help_text = self.run_cli(sys.executable, "-IB", launcher, command, "--help")
            self.assertEqual(code, 0, help_text)
            for option in options:
                self.assertIn(option, help_text.split())
        code, output = self.run_cli(sys.executable, "-IB", launcher, "resume", ".", "-h")
        self.assertNotEqual(code, 0)
        self.assertIn("optical", output)
        self.assertNotEqual(self.run_cli(sys.executable, "-IB", launcher, "resume")[0], 0)

    def test_portable_bundle_contains_only_reviewed_files(self):
        bundle = SKILL / "assets/brain-v1.tar.gz"
        self.assertTrue(bundle.is_file(), "A clean copy has no server archive")
        sources = {p: ROOT / p for p in (
            "scripts/check-storage.sh", "scripts/check-brain.sh", "scripts/common.sh",
            "scripts/setup-brain.sh", "scripts/vps/systemd/goose-serve.service",
            "config/goose/config.yaml", "config/goose/custom_providers/together.json", "LICENSE")}
        sources["scripts/check-together.sh"] = SKILL / "scripts/check-together.sh"
        with tarfile.open(bundle) as archive:
            self.assertCountEqual(archive.getnames(), sources.keys())
            for member in archive:
                self.assertTrue(member.isfile())
                self.assertEqual(archive.extractfile(member).read(), sources[member.name].read_bytes())
                if member.name.endswith(".sh"):
                    self.assertTrue(member.mode & 0o100)
        code, output = self.run_cli("bash", SKILL / "scripts/build-bundle.sh", "rebuilt.tar.gz")
        self.assertEqual(code, 0, output)
        self.assertEqual(bundle.read_bytes(), (self.dir / "rebuilt.tar.gz").read_bytes())

    def test_paid_probe_is_explicit_and_keeps_credentials_off_argv(self):
        self.env["PATH"] = f"{self.dir}:{Path(sys.executable).parent}:/usr/bin:/bin:/opt/homebrew/bin"
        probe = SKILL / "scripts/check-together.sh"
        self.assertTrue(probe.is_file(), "No private Together connectivity probe")
        shutil.copytree(ROOT / "config/goose", self.dir / "config")
        (self.dir / "provider.env").write_text("TOGETHER_API_KEY=test-provider-secret\n")
        script = self.dir / "probe"
        script.write_text(probe.read_text().replace("/etc/personal-ai", str(self.dir))
                          .replace("/data/goose/config", str(self.dir / "config")))
        fake = self.dir / "curl"
        fake.write_text("""#!/bin/bash
set -eu
echo "$*" >> calls
[[ $* != *test-provider-secret* && $* == *"-H @-"* ]]
[[ $* == *"https://api.together.xyz/v1/chat/completions"* ]]
[[ $* == *zai-org/GLM-5.3-Flash* && $* == *'"max_tokens":1'* ]]
[[ $(cat) == 'Authorization: Bearer test-provider-secret' ]]
cat response
""")
        fake.chmod(0o700)
        calls = self.dir / "calls"
        self.assertNotEqual(self.run_cli("bash", script)[0], 0)
        self.assertFalse(calls.exists())
        response = self.dir / "response"
        response.write_text('{"error":"test-provider-secret"}')
        self.assertNotEqual(self.run_cli("bash", script, "--allow-charge")[0], 0)
        response.write_text('{"choices":[{"message":{"role":"assistant","content":"OK"}}]}')
        code, output = self.run_cli("bash", script, "--allow-charge")
        self.assertEqual(code, 0, output)
        self.assertNotIn("test-provider-secret", calls.read_text())
        self.assertEqual(len(calls.read_text().splitlines()), 2)
        (self.dir / "config/config.yaml").write_text("GOOSE_MODEL: another-model\n")
        self.assertNotEqual(self.run_cli("bash", script, "--allow-charge")[0], 0)
        self.assertEqual(len(calls.read_text().splitlines()), 2)
        # Goose migrates flat keys when Desktop saves the provider.
        active = """active_provider: together
providers:
  other:
    model: unrelated
  together:
    enabled: true
    configured: true
    model: "zai-org/GLM-5.3-Flash"
"""
        for content in [active.replace("active_provider: together", "active_provider: other"),
                        active.replace("enabled: true", "enabled: false"),
                        active.replace('model: "zai-org/GLM-5.3-Flash"', 'model: null') +
                        "GOOSE_MODEL: zai-org/GLM-5.3-Flash\n",
                        active.replace("GLM-5.3-Flash", "different"),
                        active + "active_provider: other\n", "active_provider: [broken",
                        "GOOSE_PROVIDER: together\nGOOSE_MODEL: zai-org/GLM-5.3-Flash\n" +
                        active.replace("GLM-5.3-Flash", "different")]:
            (self.dir / "config/config.yaml").write_text(content)
            self.assertNotEqual(self.run_cli("bash", script, "--allow-charge")[0], 0)
        self.assertEqual(len(calls.read_text().splitlines()), 2)
        (self.dir / "config/config.yaml").write_text(active)
        code, output = self.run_cli("bash", script, "--check-config")
        self.assertEqual(code, 0, output)
        self.assertEqual(len(calls.read_text().splitlines()), 2)
        code, output = self.run_cli("bash", script, "--allow-charge")
        self.assertEqual(code, 0, output)
        self.assertEqual(len(calls.read_text().splitlines()), 3)
        self.assertEqual((self.dir / "config/config.yaml").read_text(), active)

    def test_console_extracts_a_verified_copy_and_refuses_tampering(self):
        guide = SKILL / "references/console.md"
        self.assertTrue(guide.is_file(), "Console users have no authenticated transfer procedure")
        snippet = next(b for b in re.findall(r'```bash\n(.*?)```', guide.read_text(), re.S)
                       if "sha256sum" in b)
        archive = self.dir / "brain-v1.tar.gz"
        shutil.copyfile(SKILL / "assets" / archive.name, archive)
        archive.write_bytes(archive.read_bytes() + b"not-the-release")
        self.assertNotEqual(self.run_cli("bash", "-c", snippet)[0], 0)
        self.assertFalse(list(self.dir.rglob("setup-brain.sh")))
        shutil.copyfile(SKILL / "assets" / archive.name, archive)
        code, out = self.run_cli("bash", "-c", snippet)
        self.assertEqual(code, 0, out)
        installed = self.dir / "personal-ai-setup/scripts/setup-brain.sh"
        self.assertEqual(installed.read_bytes(), (ROOT / "scripts/setup-brain.sh").read_bytes())
        installed.write_text("existing setup")
        self.assertNotEqual(self.run_cli("bash", "-c", snippet)[0], 0)
        self.assertEqual(installed.read_text(), "existing setup")


class Discovery(SkillTest):
    def test_skill_is_discoverable_without_project_checkout(self):
        copy = self.dir / SKILL.name
        shutil.copytree(SKILL, copy)
        entry = copy / "SKILL.md"
        self.assertTrue(entry.is_file(), "No standalone skill entry point")
        _, metadata, guide = entry.read_text().split("---", 2)
        fields = dict(row.split(": ", 1) for row in metadata.strip().splitlines())
        self.assertEqual(fields["name"], copy.name)
        self.assertTrue(1 <= len(fields["description"]) <= 1024)
        for ref in re.findall(r"\]\((?!https:)([^)]+)\)", guide):
            self.assertTrue((copy / ref.partition("#")[0]).is_file(), ref)
        code, out = self.run_cli(sys.executable, copy / "scripts/hetzner.py", "--help")
        self.assertEqual(code, 0, out)

    def test_skill_keeps_desktop_apps_and_profiles_under_owner_control(self):
        scripts = [*(SKILL / "scripts").glob("*.py"), *(ROOT / "scripts").glob("netboot*.py")]
        for path in scripts:
            with self.subTest(script=path.name):
                source = path.read_text()
                for forbidden in ("osascript", "System Events", "/usr/bin/open", "webbrowser.open",
                                  "/Applications/Goose", "Application Support/Goose", "externalGoosed"):
                    self.assertNotIn(forbidden, source)
        guide = (SKILL / "references/netboot.md").read_text()
        self.assertIn("--through-server", guide)
        self.assertIn("--unlock-once", guide)
        self.assertIn("Press Return", guide)
        self.assertNotIn("--through-desktop", guide)

    def test_mac_pairing_uses_a_directory_on_the_remote_server(self):
        service = (ROOT / "scripts/vps/systemd/goose-serve.service").read_text()
        folder, = re.findall(r"^WorkingDirectory=(.+)$", service, re.M)
        entry = (SKILL / "SKILL.md").read_text()
        guide = (SKILL / "references/console.md").read_text()
        self.assertIn("Remote Working Directory", entry)
        self.assertIn(f"| Remote Working Directory (optional) | `{folder}`", guide)
        self.assertIn("Invalid directory path", guide)
        self.assertIn("Disable External Backend & Retry", guide)

    def test_desktop_billing_is_not_assumed_to_be_one_request_per_message(self):
        guide = (SKILL / "SKILL.md").read_text()
        self.assertIn("multiple provider requests", guide)
        self.assertIn("request limit", guide)

    def test_runner_installs_only_an_archive_matching_checksums(self):
        cli = SKILL / "references/cli.md"
        snippet = re.findall(r'```bash\n(.*?)```', cli.read_text(), re.S)[0]
        self.env.update(VERSION="v1.2.3", TMPDIR=str(self.dir))
        binary = self.dir / "fake-cli"
        binary.write_text('#!/bin/sh\necho "cli $*" >> "$HOME/invocations"\n')
        binary.chmod(0o700)
        archive = self.dir / "hcloud-linux-amd64.tar.gz"
        with tarfile.open(archive, "w:gz") as tar:
            tar.add(binary, arcname="hcloud")
        for name, body in dict(uname="echo x86_64", curl='for file do :; done\ncp "$HOME/$file" "$file"').items():
            tool = self.dir / name
            tool.write_text("#!/bin/sh\n" + body + "\n")
            tool.chmod(0o700)
        manifest = self.dir / "checksums.txt"
        manifest.write_text("0" * 64 + "  " + archive.name + "\n")
        self.assertNotEqual(self.run_cli("bash", "-c", snippet)[0], 0)
        self.assertFalse((self.dir / "invocations").exists())
        manifest.write_text(self.run_cli("sha256sum", archive.name)[1])
        code, out = self.run_cli("bash", "-c", snippet)
        self.assertEqual(code, 0, out)
        self.assertEqual((self.dir / "invocations").read_text(), "cli version\ncli api --help\n")

    def test_remote_check_rejects_wrong_fingerprint(self):
        guide = (SKILL / "references/console.md").read_text()
        commands = [b for b in re.findall(r'```bash\n(.*?)```', guide, re.S)
                    if "openssl s_client" in b]
        self.assertEqual(len(commands), 1, "Missing private TLS reachability check")
        # Intercept only s_client. Parse and fingerprint a real ephemeral certificate.
        pem = self.dir / "certificate"
        code, out = self.run_cli("/usr/bin/openssl", "req", "-x509", "-newkey", "ec",
                                  "-pkeyopt", "ec_paramgen_curve:P-256", "-nodes", "-keyout",
                                  self.dir / "key", "-subj", "/CN=brain", "-out", pem)
        self.assertEqual(code, 0, out)
        fake = self.dir / "openssl"
        fake.write_text("""#!/bin/sh
if [ "$1" = s_client ]; then
  [ "$3" = 100.65.0.8:3284 ] || exit 1
  cat "$HOME/certificate"
else
  exec /usr/bin/openssl "$@"
fi
""")
        fake.chmod(0o700)
        self.env.update(BRAIN_IP="100.65.0.8", FINGERPRINT="wrong")
        self.assertNotEqual(self.run_cli("bash", "-c", commands[0])[0], 0)
        self.env["FINGERPRINT"] = self.run_cli("/usr/bin/openssl", "x509", "-in", pem,
                                                "-noout", "-fingerprint", "-sha256")[1].strip().split("=")[1]
        code, out = self.run_cli("bash", "-c", commands[0])
        self.assertEqual(code, 0, out)

    def test_mac_login_pins_console_key_and_refuses_public_addresses(self):
        import base64
        import hashlib
        key = base64.b64encode(b"\0\0\0\x0bssh-ed25519\0\0\0 " + bytes(range(32))).decode()
        pin = "SHA256:" + base64.b64encode(hashlib.sha256(base64.b64decode(key)).digest()).decode().rstrip("=")
        for name, script in {
            "ssh-keyscan": f'echo "$5 ssh-ed25519 {key}"',
            "ssh": 'echo "$*" > login; echo ai-brain',
        }.items():
            tool = self.dir / name
            tool.write_text("#!/bin/sh\n" + script + "\n")
            tool.chmod(0o700)
        command = [sys.executable, "-B", SKILL / "scripts/mac_ssh.py"]
        for host, fingerprint in [("1.1.1.1", pin), ("100.64.1.1", pin + "x")]:
            self.assertNotEqual(self.run_cli(*command, host, fingerprint)[0], 0)
            self.assertFalse((self.dir / "login").exists())
        code, out = self.run_cli(*command, "100.64.1.1", pin)
        self.assertEqual(code, 0, out)
        login = (self.dir / "login").read_text()
        for option in ["StrictHostKeyChecking=yes", "ForwardAgent=no",
                       "PreferredAuthentications=publickey", "brainadmin@100.64.1.1"]:
            self.assertIn(option, login)

        self.assertNotIn("-t", login.split())
        resume = "sudo bash /opt/brain-setup/scripts/first-boot.sh"
        code, out = self.run_cli(*command, "--tty", "100.64.1.1", pin, resume)
        self.assertEqual(code, 0, out)
        tty = (self.dir / "login").read_text()
        self.assertIn("-t", tty.split())
        self.assertIn("StrictHostKeyChecking=yes", tty)
        self.assertIn("ForwardAgent=no", tty)
        self.assertTrue(tty.strip().endswith(resume))

        scanner = self.dir / "ssh-keyscan"
        record = f'echo "$5 ssh-ed25519 {key}"\n'
        for output, allowed in [(record * 2, False), ('echo "# $5:22 SSH-2.0-OpenSSH"\n' + record, True)]:
            (self.dir / "login").unlink(missing_ok=True)
            scanner.write_text("#!/bin/sh\n" + output)
            code, out = self.run_cli(*command, "100.64.1.1", pin)
            self.assertEqual(code == 0, allowed, out)
            self.assertEqual((self.dir / "login").exists(), allowed)

    def test_delivery_stops_on_wrong_host_or_failed_login(self):
        guide = (SKILL / "references/console.md").read_text()
        snippet = next(b for b in re.findall(r'```bash\n(.*?)```', guide, re.S)
                       if "scp " in b)
        self.env.update(BRAIN_IP="100.64.0.2")
        for name, body in dict(ssh='echo "$REMOTE"; exit "$CODE"',
                               scp='echo "$*" > transfer').items():
            tool = self.dir / name
            tool.write_text("#!/bin/sh\n" + body + "\n")
            tool.chmod(0o700)
        for host, code in [("another-machine", "0"), ("ai-brain", "1")]:
            self.env.update(REMOTE=host, CODE=code)
            self.assertNotEqual(self.run_cli("bash", "-c", snippet)[0], 0)
            self.assertFalse((self.dir / "transfer").exists())
        self.env.update(REMOTE="ai-brain", CODE="0")
        code, out = self.run_cli("bash", "-c", snippet)
        self.assertEqual(code, 0, out)
        self.assertIn("brainadmin@100.64.0.2:brain-v1.tar.gz", (self.dir / "transfer").read_text())
