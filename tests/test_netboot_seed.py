"""Public cloud-init interface shared by Debian and the Ubuntu installer."""
import base64
import gzip
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
RENDER = ROOT / "installer/ubuntu/render.py"
RECIPIENT = "age1" + "q" * 58


class SeedTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name)
        self.profile = {"version": 1, "ssh": {"install-server": True, "allow-pw": False,
                                             "authorized-keys": ["ssh-ed25519 AAAA test"]},
                        "late-commands": [["bash", "-c", "echo public-bundle", "--installer"]]}
        self.base = self.directory / "base"

    def render(self, run_id="brain-test"):
        self.base.write_text("#cloud-config\n" + json.dumps({"autoinstall": self.profile}))
        return subprocess.run(["python3", RENDER, "--base-profile", self.base, "--run-id", run_id,
                               "--recipient", RECIPIENT, "--out", self.directory / "seed"],
                              cwd=self.directory, capture_output=True, text=True)

    def test_seed_selects_only_debian_for_bootstrap(self):
        result = self.render()
        self.assertEqual(result.returncode, 0, result.stderr)
        output = (self.directory / "seed/user-data").read_bytes()
        self.assertLessEqual(len(output), 32768)
        seed = json.loads(output.split(b"\n", 1)[1])
        boot = next(f for f in seed["write_files"] if f["path"].endswith("/bootstrap.sh"))
        self.assertEqual(gzip.decompress(base64.b64decode(boot["content"])),
                         (RENDER.parent / "bootstrap.sh").read_bytes())
        probe = self.directory / "probe"
        probe.write_text('printf "%s\\n" "$@"')
        release = self.directory / "os-release"
        for stage, distro, codename in [("bootstrap", "debian", "trixie"), ("live", "ubuntu", "noble"),
                                        ("installed", "ubuntu", "noble"), ("obsolete", "debian", "bookworm")]:
            with self.subTest(stage=stage):
                release.write_text(f"ID={distro}\nVERSION_CODENAME={codename}\n")
                runcmd = seed["runcmd"][0].copy()
                runcmd[2] = runcmd[2].replace("/etc/os-release", str(release)).replace(boot["path"], str(probe))
                check = subprocess.run(runcmd, capture_output=True, check=True, text=True)
                self.assertEqual(check.stdout.splitlines(), ["stage", "brain-test"] if stage == "bootstrap" else [])
        self.assertEqual(seed["autoinstall"]["ssh"], self.profile["ssh"])
        self.assertEqual(seed["autoinstall"]["late-commands"], self.profile["late-commands"])
        self.assertFalse(seed["autoinstall"]["refresh-installer"]["update"])

    def test_rejects_shell_metacharacters_and_oversize_seed(self):
        self.assertNotEqual(self.render(run_id="x;reboot").returncode, 0)
        self.profile["late-commands"][0][2] = "x" * 32768
        result = self.render()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("32768", result.stderr)

    def test_live_profile_stops_before_storage_even_after_media_release(self):
        result = self.render()
        self.assertEqual(result.returncode, 0, result.stderr)
        data = (self.directory / "seed/user-data").read_bytes()
        live = json.loads(data.split(b"\n", 1)[1])["autoinstall"]
        self.assertEqual(live["early-commands"], [
            ["bash", "/run/brain-netboot/bootstrap.sh", "source-released", "brain-test"], ["false"]])
        self.assertEqual(live["interactive-sections"], ["*"])
        self.assertNotIn("storage", live)
        self.assertNotIn("identity", live)

    def test_casper_mount_failure_cannot_select_another_disk_or_network_iso(self):
        # Exercise the actual code sourced in Casper's parent shell. Mounting
        # the single permitted file fails; alternate paths would succeed.
        policy = '''
        mountpoint=/cdrom
        NETBOOT=url
        TORAM=Yes
        TODISK=/dev/other
        check_dev() {
            if [ "$1" = null ] && [ "$2" = /run/brain-media/ubuntu.iso ] && [ "$3" = skip_uuid_check ]; then
                printf 'attempted' > "$trace"
                return 1
            fi
            echo /cdrom
        }
        find_livefs() { echo /other-disk; }
        do_netmount() { echo other-url; }
        do_interactive_netmount() { echo other-interactive-url; }
        trace=$2
        . "$1"
        if select_brain_media; then exit 4; fi
        test "$(cat "$trace")" = attempted
        test -z "${NETBOOT:-}${TORAM:-}${TODISK:-}"
        if find_livefs 60 || do_netmount || do_interactive_netmount; then exit 5; fi
        '''
        check = subprocess.run(["sh", "-ec", policy, "casper", RENDER.parent / "ram-iso.sh", self.directory / "trace"],
                               text=True, capture_output=True)
        self.assertEqual(check.returncode, 0, check.stderr)
        self.assertEqual(check.stdout, "")

    def test_failed_marker_read_releases_partition_before_restoring_its_original_mode(self):
        trace = self.directory / "events"
        state = self.directory / "ro"
        script = '''
        trace=$2
        state=$3
        blockdev() {
            case "$1" in
                --getro) cat "$state" ;;
                --setro) echo setro >> "$trace"; echo 1 > "$state" ;;
                --setrw) echo setrw >> "$trace"; echo 0 > "$state" ;;
            esac
        }
        mount() { [ "$(cat "$state")" = 1 ] && echo mounted >> "$trace"; }
        umount() { [ "$(cat "$state")" = 1 ] && echo unmounted >> "$trace"; }
        . "$1"
        mount_brain_source /dev/fixture /mnt
        exit 17
        '''
        for initial, expected in (("0", ["setro", "mounted", "unmounted", "setrw"]),
                                  ("1", ["mounted", "unmounted"])):
            with self.subTest(initial=initial):
                state.write_text(initial + "\n")
                trace.write_text("")
                failed = subprocess.run(["sh", "-ec", script, "test", RENDER.parent / "ram-iso.sh", trace, state],
                                        capture_output=True)
                self.assertEqual(failed.returncode, 17, failed.stderr)
                self.assertEqual(trace.read_text().splitlines(), expected)
                self.assertEqual(state.read_text().strip(), initial)

    def test_both_exported_profiles_fit_and_retain_the_staging_payload(self):
        export = ROOT / "skills/setup-hetzner-brain/scripts/autoinstall.py"
        public_key = self.directory / "test.pub"
        ed25519 = b"\0\0\0\x0bssh-ed25519\0\0\0 " + bytes(range(32))
        public_key.write_text("ssh-ed25519 " + base64.b64encode(ed25519).decode())
        for keyed in (False, True):
            with self.subTest(keyed=keyed):
                directory = self.directory / f"export-{keyed}"
                env = {**os.environ, "BRAIN_SSH_PUB": str(public_key) if keyed else ""}
                subprocess.run(["python3", export, "export", directory], cwd=self.directory,
                               env=env, capture_output=True, check=True)
                self.profile = json.loads((directory / "user-data").read_text().split("\n", 1)[1])["autoinstall"]
                result = self.render()
                self.assertEqual(result.returncode, 0, result.stderr)
                data = (self.directory / "seed/user-data").read_bytes()
                self.assertLessEqual(len(data), 32768)
                seed = json.loads(data.split(b"\n", 1)[1])
                self.assertEqual(seed["autoinstall"]["late-commands"], self.profile["late-commands"])
                self.assertEqual(seed["autoinstall"]["ssh"]["authorized-keys"],
                                 [public_key.read_text()] if keyed else [])
                recipient = next(f for f in seed["write_files"] if f["path"].endswith("/recipient"))
                self.assertEqual(gzip.decompress(base64.b64decode(recipient["content"])).decode().strip(), RECIPIENT)
