"""Public cloud-init interface shared by Debian and the Ubuntu installer."""
import base64
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
RENDER = ROOT / "installer/ubuntu/render.py"
RECIPIENT = "age1" + "q" * 58


def asset(seed, name):
    data = base64.b64decode(seed["write_files"][0]["content"])
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:xz") as bundle:
        return bundle.extractfile(name).read()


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
        return subprocess.run([sys.executable, RENDER, "--base-profile", self.base, "--run-id", run_id,
                               "--recipient", RECIPIENT, "--out", self.directory / "seed"],
                              cwd=self.directory, capture_output=True, text=True)

    def test_seed_selects_only_debian_for_bootstrap(self):
        result = self.render()
        self.assertEqual(result.returncode, 0, result.stderr)
        output = (self.directory / "seed/user-data").read_bytes()
        self.assertLessEqual(len(output), 32768)
        seed = json.loads(output.split(b"\n", 1)[1])
        (self.directory / "assets.tar.xz").write_bytes(base64.b64decode(seed["write_files"][0]["content"]))
        self.assertEqual(asset(seed, "bootstrap.sh"), (RENDER.parent / "bootstrap.sh").read_bytes())
        probe = self.directory / "probe"
        probe.write_text('printf "%s\\n" "$@"')
        release = self.directory / "os-release"
        for stage, distro, codename in [("bootstrap", "debian", "trixie"), ("live", "ubuntu", "noble"),
                                        ("installed", "ubuntu", "noble"), ("obsolete", "debian", "bookworm")]:
            with self.subTest(stage=stage):
                release.write_text(f"ID={distro}\nVERSION_CODENAME={codename}\n")
                runcmd = seed["runcmd"][0].copy()
                runcmd[2] = runcmd[2].replace("/etc/os-release", str(release)).replace(
                    "/run/brain-netboot/bootstrap.sh", str(probe)).replace("/run/brain-netboot", str(self.directory))
                check = subprocess.run(runcmd, capture_output=True, check=True, text=True)
                self.assertEqual(check.stdout.splitlines(), ["stage", "brain-test"] if stage == "bootstrap" else [])
        self.assertEqual(seed["autoinstall"]["ssh"], self.profile["ssh"])
        self.assertEqual(json.loads(asset(seed, "late-commands.json")), self.profile["late-commands"])
        self.assertFalse(seed["autoinstall"]["refresh-installer"]["update"])

    def test_rejects_shell_metacharacters_and_oversize_seed(self):
        self.assertNotEqual(self.render(run_id="x;reboot").returncode, 0)
        self.profile["late-commands"][0][2] = "x" * 32768
        result = self.render()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("32768", result.stderr)

    def test_live_profile_calls_recovery_after_release_before_storage(self):
        result = self.render()
        self.assertEqual(result.returncode, 0, result.stderr)
        data = (self.directory / "seed/user-data").read_bytes()
        live = json.loads(data.split(b"\n", 1)[1])["autoinstall"]
        self.assertEqual(live["early-commands"], [
            ["tar", "-xJf", "/run/brain-netboot/assets.tar.xz", "-C", "/run/brain-netboot"],
            ["bash", "/run/brain-netboot/bootstrap.sh", "source-released", "brain-test"],
            ["/usr/bin/python3", "/run/brain-netboot/installer.py", "prepare", "brain-test"]])
        self.assertEqual(live["interactive-sections"], ["*"])
        self.assertEqual(asset(json.loads(data.split(b"\n", 1)[1]), "installer.py"),
                         (RENDER.parent / "installer.py").read_bytes())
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
                subprocess.run([sys.executable, export, "export", directory], cwd=self.directory,
                               env=env, capture_output=True, check=True)
                self.profile = json.loads((directory / "user-data").read_text().split("\n", 1)[1])["autoinstall"]
                result = self.render("r" * 48)
                self.assertEqual(result.returncode, 0, result.stderr)
                data = (self.directory / "seed/user-data").read_bytes()
                self.assertLessEqual(len(data), 32768)
                seed = json.loads(data.split(b"\n", 1)[1])
                self.assertEqual(json.loads(asset(seed, "late-commands.json")), self.profile["late-commands"])
                self.assertEqual(seed["autoinstall"]["ssh"]["authorized-keys"],
                                 [public_key.read_text()] if keyed else [])
                self.assertEqual(asset(seed, "recipient").decode().strip(), RECIPIENT)
                self.assertEqual(asset(seed, "console.sh"), (RENDER.parent / "console.sh").read_bytes())


class StorageTests(unittest.TestCase):
    def setUp(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("guest", RENDER.parent / "installer.py")
        self.guest = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.guest)
        self.uuid = "920b0058-0aa1-4c17-ad2c-81a8dc92c312"
        self.disk = dict(path="/dev/vda", serial="BRAIN-123", size=12884901888, type="disk",
                         pttype="gpt", fstype=None, ro=False, mountpoints=[None],
                         children=[], **{"maj:min": "252:0"})
        partitions = (
            (1, "4f68bce3-e8cd-4db1-96e7-fbcaf984b709", "ext4", self.uuid),
            (14, "21686148-6449-6e6f-744e-656564454649", None, None),
            (15, "c12a7328-f81f-11d2-ba4b-00a0c93ec93b", "vfat", "1234-5678"))
        for number, guid, fstype, uuid in partitions:
            self.disk["children"].append(dict(partn=number, path=f"/dev/vda{number}", type="part",
                                              parttype=guid, fstype=fstype, uuid=uuid, ro=False,
                                              mountpoints=[None], **{"maj:min": f"252:{number}"}))

    def test_only_disposable_debian_partitions_and_one_whole_disk_are_accepted(self):
        import copy
        guest = self.guest
        self.assertEqual(guest.bootstrap_disk([self.disk], self.uuid), self.disk)
        for change in ("extra-disk", "other-root", "mounted", "old-luks", "lvm-holder",
                       "extra-partition", "wrong-guid", "no-serial", "read-only"):
            disk = copy.deepcopy(self.disk)
            devices = [disk]
            root = disk["children"][0]
            if change == "extra-disk":
                devices.append(dict(type="disk", size=1000))
            if change == "other-root":
                root["uuid"] = "another-fs"
            if change == "mounted":
                root["mountpoints"] = ["/somewhere"]
            if change == "old-luks":
                root["fstype"] = "crypto_LUKS"
            if change == "lvm-holder":
                root["children"] = [dict(type="lvm")]
            if change == "extra-partition":
                disk["children"].append(dict(root, partn=2))
            if change == "wrong-guid":
                root["parttype"] = disk["children"][2]["parttype"]
            if change == "no-serial":
                disk["serial"] = None
            if change == "read-only":
                disk["ro"] = True
            with self.subTest(change=change), self.assertRaises(SystemExit):
                guest.bootstrap_disk(devices, self.uuid)

    def test_hetzner_linux_data_guid_is_allowed_only_for_the_debian_ext4_root(self):
        from unittest.mock import patch
        root, bios, efi = self.disk["children"]
        linux_data = "0fc63daf-8483-4772-8e79-3d69d8477de4"
        root["parttype"] = linux_data
        self.assertEqual(self.guest.bootstrap_disk([self.disk], self.uuid), self.disk)
        for part, change in (
            (root, dict(partn=2)),
            (root, dict(fstype="xfs")),
            (root, dict(uuid="another-fs")),
            (bios, dict(parttype=linux_data)),
            (efi, dict(parttype=linux_data)),
            (bios, dict(parttype=linux_data, fstype="ext4")),
            (efi, dict(parttype=linux_data, fstype="ext4")),
            (efi, dict(fstype="ext4")),
        ):
            with self.subTest(slot=part["partn"], change=change), patch.dict(part, change):
                with self.assertRaisesRegex(SystemExit, "Unrecognized Debian bootstrap partitions"):
                    self.guest.bootstrap_disk([self.disk], self.uuid)
        with self.assertRaisesRegex(SystemExit, "Expected exactly one system disk"):
            self.guest.bootstrap_disk([self.disk, dict(type="disk")], self.uuid)

    def test_final_storage_binds_both_selectors_and_prompts_for_cryptroot(self):
        for efi in (True, False):
            with self.subTest(efi=efi):
                storage = self.guest.storage_config("/dev/vda", "virtio-BRAIN-123", efi)
                actions = {a["id"]: a for a in storage["config"]}
                self.assertEqual(actions["disk"]["match"],
                                 {"path": "/dev/vda", "serial": "virtio-BRAIN-123"})
                self.assertEqual(actions["disk"]["ptable"], "gpt")
                self.assertFalse(any(a.get("wipe") for a in actions.values() if a["type"] in ("disk", "partition")))
                boot = (RENDER.parent / "bootstrap.sh").read_text()
                self.assertIn("subiquity-storage-version=2", boot)
                self.assertIn("subiquity.autoinstallpath=$assets/restart-stop.yaml", boot)
                self.assertEqual(actions["firmware"]["flag"], "boot" if efi else "bios_grub")
                self.assertEqual(actions["firmware"].get("grub_device", False), efi)
                self.assertEqual(actions["disk"].get("grub_device", False), not efi)
                self.assertEqual(actions["crypt"]["type"], "dm_crypt")
                self.assertEqual(actions["crypt"]["volume"], "data")
                self.assertTrue(actions["crypt"]["keyfile"].startswith("/run/"))
                self.assertNotIn("key", actions["crypt"])
                self.assertEqual(actions["vg"]["devices"], ["crypt"])
                self.assertEqual(actions["root"]["volgroup"], "vg")
                self.assertEqual(actions["root-fs"]["volume"], "root")
                self.assertEqual(actions["root-mount"]["path"], "/")
                self.assertEqual(actions["boot-mount"]["path"], "/boot")

    def test_qr_font_is_saved_before_drawing_and_restored_after_draw_failure(self):
        from unittest.mock import patch
        events = []
        with tempfile.TemporaryDirectory() as tmp:
            def setfont(cmd, **kwargs):
                events.append(cmd)
                if "-O" in cmd:
                    Path(cmd[-2]).touch()
            with patch("subprocess.run", side_effect=setfont):
                with self.assertRaises(RuntimeError):
                    with self.guest.console_font(Path(tmp)):
                        events.append("draw")
                        raise RuntimeError
        self.assertEqual(events[0][:4], ["setfont", "-C", "/dev/tty8", "-O"])
        self.assertTrue(events[0][-1].endswith("/CyrKoi-Fixed16.psf.gz"))
        self.assertEqual(events[1], "draw")
        self.assertEqual(events[2], ["setfont", "-C", "/dev/tty8", events[0][-2]])

    def test_partial_font_load_restores_the_saved_font_and_unicode_map(self):
        from unittest.mock import patch
        calls = []
        def run(args, **kwargs):
            calls.append(args)
            if "-O" in args:
                Path(args[-2]).touch()
                raise subprocess.CalledProcessError(1, args)
        with tempfile.TemporaryDirectory() as tmp, patch("subprocess.run", side_effect=run):
            with self.assertRaises(subprocess.CalledProcessError):
                with self.guest.console_font(Path(tmp)):
                    self.fail("Drew QR after a failed font load")
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[1][-1], calls[0][-2])

    def test_prepare_withholds_destructive_work_until_the_last_live_recheck(self):
        for refusal in ("stale", "replaced", "terminated", "none"):
            with self.subTest(refusal=refusal):
                self.check_prepare(refusal)

    def check_prepare(self, refusal):
        from contextlib import ExitStack
        import secrets
        import signal
        from unittest.mock import patch
        import yaml

        guest = self.guest
        binding = ("test-run", 123, self.disk["serial"], self.disk["size"])
        initial = guest.Target(binding, self.disk["path"], self.disk["serial"], "252:0", "123")
        luks, admin = (secrets.token_hex(24) for _ in range(2))
        with tempfile.TemporaryDirectory() as tmp, ExitStack() as mocks:
            assets = Path(tmp)
            private = assets / "secrets"
            config = assets / "autoinstall.yaml"
            original = {"interactive-sections": ["*"], "early-commands": [["false"]],
                        "ssh": {"allow-pw": False}, "version": 1}
            config.write_text(json.dumps(original))
            (assets / "recipient").write_text(RECIPIENT)
            (assets / "late-commands.json").write_text('[["checked-optical-stage"]]')
            mocks.enter_context(patch.object(guest, "ASSETS", assets))
            mocks.enter_context(patch.object(guest, "CONFIG", config))
            mocks.enter_context(patch.object(guest, "PRIVATE", private))
            mocks.enter_context(patch.object(guest, "install_recovery_tools"))
            def verifier(cmd, **kw):
                if cmd == ["systemctl", "stop", "brain-install-disk.service"]:
                    events.append("unpin")
                    return subprocess.CompletedProcess(cmd, 0)
                self.assertEqual(cmd, ["openssl", "passwd", "-6", "-stdin"])
                self.assertTrue(kw["input"] == admin.encode() + b"\n")
                return subprocess.CompletedProcess(cmd, 0, b"$6$" + secrets.token_hex(48).encode() + b"\n")
            mocks.enter_context(patch.object(guest.subprocess, "run", side_effect=verifier))
            mocks.enter_context(patch.object(guest, "output", return_value="tmpfs"))
            read_text = Path.read_text
            def read(path, *args, **kwargs):
                if path == Path("/proc/cmdline"):
                    return f"subiquity.autoinstallpath={assets}/restart-stop.yaml subiquity-storage-version=2"
                if path == Path("/proc/swaps"):
                    return "Filename Type Size Used Priority\n"
                return read_text(path, *args, **kwargs)
            mocks.enter_context(patch.object(Path, "read_text", read))
            events = []
            def discover(*_):
                events.append("discover")
                if refusal == "replaced" and "accept" in events:
                    return (*initial[:-1], "different")
                return initial
            mocks.enter_context(patch.object(guest, "discover", side_effect=discover))
            def authorize(*args):
                self.assertEqual(args[-1](), binding)
                if refusal == "stale":
                    raise SystemExit("Receipt or live disk mismatch")
                events.append("accept")
                return luks, admin
            mocks.enter_context(patch.object(guest, "authorize", side_effect=authorize))
            def pin(target):
                self.assertEqual(target, initial)
                self.assertTrue((private / "admin").is_file() and (private / "luks").is_file())
                (private / "disk-pinned").touch()
                if refusal == "terminated":
                    for sig in (signal.SIGTERM, signal.SIGHUP):
                        mocks.callback(signal.signal, sig, signal.getsignal(sig))
                    guest.handle_interrupts()
                    os.kill(os.getpid(), signal.SIGTERM)
                return "/proc/123/fd/0"
            mocks.enter_context(patch.object(guest, "start_disk_pin", side_effect=pin))
            def consume(*args):
                self.assertEqual(args, (initial, "/proc/123/fd/0"))
                self.assertEqual(events[-2:], ["accept", "discover"])
                self.assertEqual(json.loads(config.read_bytes()), original)
                self.assertTrue((private / "luks").read_bytes() == luks.encode())
                stop = json.loads((assets / "restart-stop.yaml").read_bytes())
                self.assertEqual(stop["version"], "Disk approval already consumed")
                events.append("consumed")
            mocks.enter_context(patch.object(guest, "partition_disk", side_effect=consume))
            if refusal != "none":
                with self.assertRaises(SystemExit):
                    guest.prepare(binding[0])
                self.assertFalse(private.exists())
                self.assertEqual(json.loads(config.read_bytes()), original)
                self.assertNotIn("consumed", events)
                self.assertEqual("unpin" in events, refusal in ("replaced", "terminated"))
                self.assertEqual(json.loads((assets / "restart-stop.yaml").read_bytes())["version"],
                                 "Disk approval already consumed")
                return
            guest.prepare(binding[0])
            self.assertEqual(events[-1], "consumed")
            final = config.read_text()
            self.assertTrue(all(secret not in final for secret in
                                (admin, luks, (private / "admin").read_text().strip())))
            profile = yaml.safe_load(final)
            self.assertEqual(profile["identity"]["password"], "!")
            self.assertEqual(profile["late-commands"][0], ["checked-optical-stage"])
            self.assertEqual(profile["late-commands"][1], ["install", "-m", "0600", str(assets / "console.sh"),
                                                          "/target/opt/brain-setup/scripts/console.sh"])
            self.assertEqual(profile["shutdown"], "poweroff")

    def test_live_source_rechecks_original_disk_geometry_and_identity(self):
        import copy
        from unittest.mock import patch
        path = "/dev/vda"
        sample = dict(label="gpt", id="aba0", sectorsize=512, partitions=[
            dict(node="/dev/vda1", start=262144, size=24903647, type="4F68", uuid="1234"),
            dict(node="/dev/vda14", start=2048, size=6144, type="2168", uuid="ABCD")])
        def marker(ptable=sample, serial="drive", size=12884901888):
            with patch.object(self.guest, "output", side_effect=[
                    json.dumps({"partitiontable": ptable}), serial, str(size)]):
                return self.guest.layout_marker(path)
        baseline = marker()
        for field, value in (("node", "/dev/vda2"), ("start", 262143), ("size", 12345),
                             ("type", "C12A"), ("uuid", "ABCDE")):
            changed = copy.deepcopy(sample)
            changed["partitions"][0][field] = value
            self.assertNotEqual(baseline, marker(changed))
        self.assertNotEqual(baseline, marker(serial="replacement"))
        self.assertNotEqual(baseline, marker(size=16384))
        boot = (RENDER.parent / "bootstrap.sh").read_text()
        self.assertLess(boot.index("layout-marker"), boot.index("release_brain_source"))
        self.assertIn('> disk-layout', boot)

    def test_live_snap_loop_requires_the_kernel_backing_file_and_installed_mount(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        import stat
        guest = self.guest
        loop = {"name": "/dev/loop9", "back-file": "/var/lib/snapd/snaps/subiquity_7424.snap",
                "back-maj:min": "0:32", "back-ino": 10570, "ro": True}
        entry = SimpleNamespace(st_mode=stat.S_IFREG, st_dev=os.makedev(0, 32), st_ino=10570)
        for patch_loop, backing_mount in (({}, "/ overlay"), ({"back-ino": 1}, "/ overlay"),
                ({"ro": False}, "/ overlay"), ({}, "/mnt ext4"),
                ({"back-file": "/var/lib/snapd/snaps/other_1.snap"}, "/ overlay")):
            with self.subTest(patch_loop=patch_loop, backing_mount=backing_mount), \
                    patch.object(Path, "stat", return_value=entry), \
                    patch.object(guest, "output", side_effect=[backing_mount, "/dev/loop9 squashfs"]):
                self.assertEqual(guest.live_snap(loop | patch_loop), not patch_loop and backing_mount == "/ overlay")

    def test_only_confirmed_empty_optical_drives_are_excluded(self):
        from unittest.mock import patch
        guest = self.guest
        drive = {"type": "rom", "ro": True, "rm": True, "path": "/dev/sr0"}
        with patch.object(os, "open", return_value=12), patch.object(os, "close"), \
                patch.object(guest.fcntl, "ioctl", side_effect=[1, 4]) as status:
            self.assertTrue(guest.empty_optical(drive))
            self.assertFalse(guest.empty_optical(drive))
            self.assertFalse(guest.empty_optical(drive | {"type": "disk"}))
            self.assertEqual(status.call_count, 2)
            self.assertEqual(status.call_args.args, (12, 0x5326, 0x7fffffff))

    def test_cloud_first_boot_does_not_modify_the_existing_admin_verifier(self):
        import yaml
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as tmp:
            cfg = Path(tmp) / "99-installer.cfg"
            for keys in ([], ["ssh-ed25519 AAAAfake"]):
                user = {"name": "brainadmin", "lock_passwd": False}
                if keys:
                    user["ssh_authorized_keys"] = keys
                userdata = {"ssh_pwauth": False, "users": [user], "growpart": {"mode": "off"}}
                none = {"metadata": {"instance-id": "guest"}, "userdata_raw": "#cloud-config\n" + yaml.safe_dump(userdata)}
                config = {"datasource_list": ["None"], "datasource": {"None": none}}
                cfg.write_text(yaml.safe_dump(config))
                with patch("subprocess.run") as install:
                    self.guest.configure_target_user(cfg)
                saved = yaml.safe_load(cfg.read_bytes())
                self.assertEqual(saved["datasource"]["None"]["metadata"], none["metadata"])
                first_boot = yaml.safe_load(saved["datasource"]["None"]["userdata_raw"])
                self.assertEqual(first_boot, userdata | {"users": []})
                if keys:
                    self.assertEqual(install.call_args.kwargs["input"].decode().splitlines(), keys)
                else:
                    install.assert_not_called()

    def test_replaced_or_regular_device_stops_before_sfdisk(self):
        import stat
        from types import SimpleNamespace
        from unittest.mock import patch
        target = self.guest.Target(("test-run", 123, "disk", 12884901888), "/dev/vda", "disk", "252:0", "67")
        for mode, major, sequence in ((stat.S_IFREG, 252, "67"), (stat.S_IFBLK, 8, "67"),
                                      (stat.S_IFBLK, 252, "68")):
            node = SimpleNamespace(st_mode=mode, st_rdev=os.makedev(major, 0))
            with self.subTest(mode=mode, major=major, sequence=sequence), \
                    patch.object(os, "stat", return_value=node), \
                    patch.object(self.guest, "output", return_value=sequence), \
                    patch("subprocess.run") as writer, self.assertRaises(SystemExit):
                try:
                    self.guest.partition_disk(target, "/proc/123/fd/0")
                finally:
                    writer.assert_not_called()

    def test_ordinary_termination_unwinds_the_real_font_context(self):
        import signal
        child = """
import os, signal, sys
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0, sys.argv[1])
import installer
directory = Path(sys.argv[2])
def setfont(args, **kw):
    if "-O" in args:
        Path(args[-2]).touch()
    else:
        (directory / "restored").touch()
installer.handle_interrupts()
with patch("subprocess.run", side_effect=setfont), installer.console_font(directory):
    os.kill(os.getpid(), int(sys.argv[3]))
"""
        for sig in (signal.SIGTERM, signal.SIGHUP):
            with self.subTest(signal=sig), tempfile.TemporaryDirectory() as tmp:
                result = subprocess.run([sys.executable, "-c", child, RENDER.parent, tmp, str(int(sig))],
                                        capture_output=True, text=True)
                self.assertEqual(result.returncode, 1)
                self.assertTrue((Path(tmp) / "restored").is_file())

    def test_signal_at_each_vt_change_restores_console_and_terminal(self):
        from contextlib import ExitStack
        import errno
        import pty
        import signal
        import termios
        from unittest.mock import patch

        guest = self.guest
        binding = ("test-run", 123, "disk", 12884901888)
        for boundary, sig in ((0x5606, signal.SIGTERM), (0x560B, signal.SIGHUP)):
            with self.subTest(boundary=boundary), ExitStack() as resources:
                master, slave = pty.openpty()
                resources.callback(os.close, master)
                resources.callback(os.close, slave)
                previous = termios.tcgetattr(slave)
                active, locked = 1, False
                descriptor = os.dup(slave)

                def ioctl(fd, operation, argument=None, *, boundary=boundary, sig=sig):
                    nonlocal active, locked
                    if operation == 0x5606 and not locked:
                        active = argument
                    elif operation == 0x560B:
                        locked = True
                    elif operation == 0x560C:
                        locked = False
                    if operation == boundary and active == 8 and argument != 1:
                        os.kill(os.getpid(), sig)

                resources.callback(signal.signal, sig, signal.signal(sig, guest.interrupted))
                resources.enter_context(patch.object(Path, "read_text", return_value="tty1"))
                resources.enter_context(patch.object(guest, "Session")).return_value.inventory = binding
                resources.enter_context(patch.object(os, "open", return_value=descriptor))
                resources.enter_context(patch.object(guest.fcntl, "ioctl", side_effect=ioctl))
                with self.assertRaisesRegex(SystemExit, "Installer interrupted"):
                    guest.authorize(*binding, RECIPIENT, lambda: binding)
                self.assertEqual(termios.tcgetattr(slave), previous)
                with self.assertRaises(OSError) as closed:
                    os.fstat(descriptor)
                self.assertEqual(closed.exception.errno, errno.EBADF)
                self.assertEqual((active, locked), (1, False))
