"""Run first boot privately with fake system services and real age ciphertext."""
import base64
import hashlib
import json
import os
from pathlib import Path
import select
import shutil
import signal
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "skills/setup-hetzner-brain/scripts"
PYTHON = sys.executable
TOOLS = ("age", "age-keygen", "jq", "sha256sum")


@unittest.skipUnless(all(map(shutil.which, TOOLS)), "age, jq and sha256sum required")
class FirstBoot(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name).resolve()
        scripts = self.root / "scripts"
        scripts.mkdir()
        self.boot = self.root / "boot-id"
        self.boot.write_text("0c17d663-493f-49ce-964d-88f347a69a66\n")
        self.marker = self.root / "marker"
        self.marker.write_text(json.dumps(dict(run_id="test", server_id=42, disk_serial="disk", disk_bytes=999)))
        self.binding = hashlib.sha256(self.marker.read_bytes()).hexdigest()[:32]
        self.auth = "tskey-auth-" + os.urandom(6).hex() + "-" + os.urandom(16).hex()
        (self.root / "digest").write_text(hashlib.sha256(self.auth.encode()).hexdigest() + "\n")
        (self.root / "brain-ssh.service").touch()
        self.status = self.root / "state"
        self.status.write_text("NeedsLogin")
        (scripts / "check-storage.sh").touch()
        (scripts / "setup-brain.sh").write_text("touch provider-prompt\n")
        self.guest = scripts / "first-boot.sh"
        boot = (SKILL / self.guest.name).read_text()
        for real, fixture in (("$EUID == 0 && -t 0", "1 == 1"), ("/etc/brain-netboot.json", str(self.marker)),
                              ("/run/", str(self.root) + "/"), ("/data/secrets.env", str(self.root / "no-secret"))):
            boot = boot.replace(real, fixture)
        self.guest.write_text(boot)
        self.helper = scripts / "console.sh"
        helper = ROOT / "installer/ubuntu/console.sh"
        if helper.exists():
            self.helper.write_text(helper.read_text().replace("/run/", str(self.root) + "/").replace(
                "/etc/brain-netboot.json", str(self.marker)).replace("/proc/sys/kernel/random/boot_id", str(self.boot)))
        boundaries = self.root / "stubs"
        boundaries.write_text(r"""
apt-get() { echo "$*" >>packages; }
systemctl() { :; }
ufw() { :; }
install() { :; }
ssh-keygen() { echo "256 SHA256:AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA root (ED25519)"; }
qrencode() {
  [[ $1 == -t && $2 == ANSI && $3 == -l && $4 == L && $5 == -m && $6 == 2 ]] || exit 1
  echo "$7"
}
tailscale() {
  case $1 in
    status) printf '{"BackendState":"%s","Self":{"ID":"n123CNTRL"}}\n' "$(cat state)" ;;
    ip) echo 100.64.0.8 ;;
    up)
      echo "$*" >>calls
      if [[ $* == *--auth-key=* ]]; then
        [[ $* == *"--hostname=ai-brain --ssh=false --timeout=2m"* ]] || exit 1
        args="$*"
        file=${args##*--auth-key=file:}
        [[ -f $file && $(sha256sum "$file" | cut -d' ' -f1) == "$(cat digest)" ]] || exit 1
        python3 -c 'from pathlib import Path; import sys
path = Path(sys.argv[1])
assert path.is_relative_to(Path.cwd()) and path.parent != Path.cwd()
assert path.stat().st_mode & 0o777 == 0o600 and path.parent.stat().st_mode & 0o777 == 0o700' "$file"
        touch sealed-key-used
        if [[ -e fail-up ]]; then cat "$file" >&2; return 1; fi
      else
        [[ $* == *--qr* ]] || exit 1
        touch browser
      fi
      echo Running >state ;;
    *) exit 1 ;;
  esac
}
""")
        self.env = {"PATH": os.environ["PATH"], "BASH_ENV": str(boundaries)}

    def launch(self, *flags):
        child = subprocess.Popen(["bash", self.guest, *flags], cwd=self.root, env=self.env, start_new_session=True,
                                 stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        self.addCleanup(self.stop, child)
        return child

    @staticmethod
    def stop(child):
        if child.poll() is None or not child.stdout.closed:
            try:
                os.killpg(child.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            child.communicate(timeout=3)

    def read(self, child, kind):
        self.assertTrue(select.select([child.stdout], [], [], 5)[0], "No first-boot QR within five seconds")
        frame = child.stdout.readline()
        prefix = f"\x1b[2J\x1b[HBRAIN-{kind}/1 {self.binding} ".encode()
        self.assertIn(prefix, frame, "Missing cleared-screen inventory-bound " + kind + " QR")
        return frame.partition(prefix)[2].strip()

    def seal(self, child):
        recipient = self.read(child, "JOIN")
        self.assertRegex(recipient, rb"^age1[a-z0-9]{58}$")
        return subprocess.run(["age", "-r", recipient], input=self.auth.encode(), check=True, capture_output=True,
                              env={"PATH": self.env["PATH"]}).stdout.hex().encode()

    def finish(self, child, data, success):
        out, _ = child.communicate(data, timeout=5)
        self.assertNotIn(self.auth.encode(), out)
        self.assertNotIn(b"Traceback", out)
        self.assertNotIn(b"age: error:", out)
        self.assertEqual(child.returncode == 0, success, out)
        self.assertEqual([p.name for p in self.root.iterdir() if p.is_dir()], ["scripts"])
        if (self.root / "calls").exists():
            self.assertNotIn(self.auth, (self.root / "calls").read_text())

    def test_encrypted_login_publishes_ssh_and_dismisses_once(self):
        child = self.launch()
        child.stdin.write(self.seal(child) + b"\n")
        child.stdin.flush()
        tag = hashlib.sha256(self.boot.read_bytes()).hexdigest()[:16].encode()
        self.assertEqual(self.read(child, "SSH"), tag + b" n123CNTRL 100.64.0.8 " + b"A"*43)
        self.finish(child, b"\n", True)
        self.assertTrue((self.root / "sealed-key-used").exists())
        for name in ("browser", "provider-prompt", ".complete"):
            self.assertFalse((self.root / name).exists())

    def test_ssh_qr_changes_with_the_boot_even_when_the_host_key_is_unchanged(self):
        self.status.write_text("Running")
        frames = []
        for digit in ("6", "7"):
            self.boot.write_text("0c17d663-493f-49ce-964d-88f347a69a6" + digit + "\n")
            child = self.launch()
            frames.append(self.read(child, "SSH"))
            self.finish(child, b"\n", True)
        self.assertNotEqual(frames[0].split()[0], frames[1].split()[0])
        self.assertEqual(frames[0].split()[1:], frames[1].split()[1:])

    def test_empty_return_selects_browser_and_joined_guest_never_consumes_a_key(self):
        child = self.launch()
        self.read(child, "JOIN")
        self.finish(child, b"\n\n", True)
        self.assertTrue((self.root / "browser").exists())
        self.assertFalse((self.root / "sealed-key-used").exists())
        child = self.launch()
        self.read(child, "SSH")
        self.finish(child, b"\n", True)
        self.assertEqual(len((self.root / "calls").read_text().splitlines()), 1)

    def test_tampering_truncation_and_auth_failure_never_retry_or_open_browser(self):
        for invalid in (b"xyz\n", b"001\n", b"abab\n", b"00"*2048 + b"\n", b""):
            with self.subTest(length=len(invalid)):
                child = self.launch()
                self.read(child, "JOIN")
                self.finish(child, invalid, False)
                self.assertFalse((self.root / "calls").exists())
        (self.root / "fail-up").touch()
        child = self.launch()
        self.finish(child, self.seal(child) + b"\n", False)
        self.assertTrue((self.root / "sealed-key-used").exists())
        self.assertFalse((self.root / "browser").exists())

    def test_unexpected_tailnet_state_or_missing_helper_cannot_trigger_manual_login(self):
        for state in ("Stopped", "NeedsMachineAuth"):
            self.status.write_text(state)
            self.finish(self.launch(), b"\n", False)
        self.helper.unlink(missing_ok=True)
        self.status.write_text("NeedsLogin")
        self.finish(self.launch(), b"\n", False)
        for name in ("provider-prompt", "browser", ".complete"):
            self.assertFalse((self.root / name).exists())

    def test_empty_helper_on_a_joined_guest_never_starts_provider_setup(self):
        self.helper.write_text("")
        self.status.write_text("Running")
        self.finish(self.launch(), b"\n", False)
        self.assertFalse((self.root / "provider-prompt").exists())

    def test_termination_while_waiting_removes_the_temporary_identity(self):
        child = self.launch()
        self.read(child, "JOIN")
        self.assertTrue(list(self.root.glob("brain-*/id")))
        child.terminate()
        self.assertNotEqual(child.wait(timeout=3), 0)
        self.assertFalse(list(self.root.glob("brain-*/id")))

    def test_join_request_is_no_longer_authorized_after_state_changes(self):
        child = self.launch()
        sealed = self.seal(child)
        self.status.write_text("Running")
        self.finish(child, sealed + b"\n", False)
        self.assertFalse((self.root / "calls").exists())

    def test_optical_and_explicit_manual_setup_still_reach_provider(self):
        for flags in (("--manual",), ()):
            if not flags:
                self.marker.unlink()
            self.finish(self.launch(*flags), b"\n", True)
            for name in ("provider-prompt", ".complete"):
                self.assertTrue((self.root / name).is_file())
                (self.root / name).unlink()


@unittest.skipUnless(shutil.which("age-keygen"), "age-keygen required")
class SeedBudget(unittest.TestCase):
    def test_actual_random_public_keys_and_full_run_id_fit(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            pub = root / "owner.pub"
            for i in range(3):
                blob = b"\0\0\0\x0bssh-ed25519\0\0\0 " + os.urandom(32)
                pub.write_text("ssh-ed25519 " + base64.b64encode(blob).decode())
                env = {"PATH": os.environ["PATH"], "BRAIN_SSH_PUB": str(pub)}
                public = root / str(i)
                subprocess.run([PYTHON, SKILL / "autoinstall.py", "export", public], check=True,
                               env=env, capture_output=True)
                identity = subprocess.run(["age-keygen"], check=True, capture_output=True, env=env).stdout
                recipient = subprocess.check_output(["age-keygen", "-y"], input=identity, env=env).strip()
                result = subprocess.run([PYTHON, ROOT / "installer/ubuntu/render.py", "--base-profile",
                                         public / "user-data", "--run-id", os.urandom(24).hex(),
                                         "--recipient", recipient, "--out", root], capture_output=True, env=env)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertLessEqual((root / "user-data").stat().st_size, 32768)
