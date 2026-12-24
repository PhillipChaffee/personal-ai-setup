"""Offline checks. Use temporary homes and local Git remotes only."""
import json
import re
import subprocess
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
LUKS = "lvm ext4\ncrypt LVM2_member\npart crypto_LUKS\ndisk"


class Sandbox(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.tmp = Path(temp.name)
        self.env = dict(PATH=f"{self.tmp}:/usr/bin:/bin", HOME=temp.name, TMPDIR=temp.name,
                        GIT_CONFIG_NOSYSTEM="1", GIT_ALLOW_PROTOCOL="file", LC_ALL="C")

    def command(self, *args, stdin="", success=True):
        result = subprocess.run(args, cwd=self.tmp, env=self.env, input=stdin,
                                text=True, capture_output=True, timeout=15)
        self.assertEqual(result.returncode == 0, success, result.stdout + result.stderr)
        return result.stdout + result.stderr

    def fake(self, name, body):
        path = self.tmp / name
        path.write_text("#!/bin/bash\nset -eu\n" + body + "\n")
        path.chmod(0o755)


class Storage(Sandbox):
    def setUp(self):
        super().setUp()
        self.env.update(CHAIN=LUKS, MOUNTS="/ ext4 253:1", SWAP="")
        self.fake("lsblk", 'echo "$CHAIN"')
        self.fake("findmnt", 'if [[ $* == *--target* ]]; then echo 253:1; else echo "$MOUNTS"; fi')
        self.fake("swapon", 'echo "$SWAP"')

    def test_guided_lvm_and_encrypted_swap_file(self):
        self.env["SWAP"] = "/swap.img file"
        self.command(SCRIPTS / "check-storage.sh")

    def test_reject_unencrypted_ambiguous_or_unknown_storage(self):
        for chain in ("part ext4\ndisk", "crypt ext4\npart ext4\ndisk", LUKS + "\ndisk", ""):
            with self.subTest(chain=chain):
                self.env["CHAIN"] = chain
                self.command(SCRIPTS / "check-storage.sh", success=False)

    def test_reject_overlaid_mounts(self):
        for mount in ("/data", "/data/goose/config", "/var/log", "/etc/personal-ai"):
            self.env["MOUNTS"] = f"{mount} ext4 8:1"
            self.command(SCRIPTS / "check-storage.sh", success=False)

    def test_service_writable_bind_does_not_hide_a_host_overlay(self):
        self.fake("findmnt", """case "$*" in
          *--target*) echo 253:1 ;;
          *"--task 1 "*) echo "$MOUNTS" ;;
          *) echo "/data/goose ext4 253:1" ;;
        esac""")
        self.command(SCRIPTS / "check-storage.sh")
        self.env["MOUNTS"] = "/data/goose ext4 8:1"
        self.command(SCRIPTS / "check-storage.sh", success=False)

    def test_service_namespace_cannot_introduce_a_plain_data_disk(self):
        self.fake("findmnt", """case "$*" in
          *--target*) echo 253:1 ;;
          *"--task 1 "*) echo "$MOUNTS" ;;
          *) echo "/data/goose ext4 8:1" ;;
        esac""")
        self.command(SCRIPTS / "check-storage.sh", success=False)

    def test_reject_plain_swap_partition(self):
        self.env["SWAP"] = "/dev/vda2 partition"
        self.fake("lsblk", 'if [[ $* == */dev/vda2 ]]; then echo "part swap"; else echo "$CHAIN"; fi')
        self.command(SCRIPTS / "check-storage.sh", success=False)


class Services(Sandbox):
    def test_service_contract(self):
        for name in ("goose-serve", "herdr"):
            unit = (SCRIPTS / "vps/systemd" / f"{name}.service").read_text()
            self.assertIn("ExecStartPre=+/usr/local/libexec/personal-ai-storage", unit)
            self.assertIn("EnvironmentFile=/etc/personal-ai/provider.env", unit)
            self.assertEqual("pairing.env" in unit, name == "goose-serve")
            self.assertNotIn("GITHUB", unit)
            if name == "herdr":
                self.assertIn("ExecStart=/usr/local/bin/herdr server", unit)
                self.assertIn("InaccessiblePaths=/data/goose", unit)
            else:
                self.assertIn("tailscale ip -4", unit)
                self.assertIn("--tls", unit)
                self.assertNotIn("0.0.0.0", unit)
            if sys.platform == "darwin":
                continue
            # Resolve only the unavailable executable paths for the offline parser.
            unit = unit.replace("/usr/local/bin/herdr", "/bin/true").replace(
                "/usr/local/libexec/personal-ai-storage", "/bin/true")
            path = self.tmp / f"{name}.service"
            path.write_text(unit)
            self.env["XDG_RUNTIME_DIR"] = str(self.tmp)
            self.command("systemd-analyze", "--user", "--man=no", "--generators=no", "verify", path)

    def test_model_consistency(self):
        config = ROOT / "config"
        go = json.loads((config / "goose/custom_providers/together.json").read_text())
        op = json.loads((config / "coding/opencode.json").read_text())
        pi = json.loads((config / "coding/models.json").read_text())["providers"]["together"]
        settings = json.loads((config / "coding/settings.json").read_text())
        model = go["models"][0]["name"]
        self.assertIn("GOOSE_MODEL: " + model, (config / "goose/config.yaml").read_text())
        self.assertEqual(op["model"], "togetherai/" + model)
        self.assertEqual(pi["models"][0]["id"], model)
        self.assertEqual(settings["defaultModel"], model)
        self.assertEqual(pi["apiKey"], "$" + go["api_key_env"])


class Transfer(Sandbox):
    def test_mac_transfer_contains_the_files_for_both_installers(self):
        guide = (ROOT / "docs/setup.md").read_text()
        block, = [b for b in re.findall(r"```bash\n(.*?)```", guide, re.S) if "tar -czf" in b]
        self.fake("ssh", '[[ $* == *StrictHostKeyChecking=yes* && $* == *ForwardAgent=no* ]]\nbash -c "${!#}"')
        result = subprocess.run(["bash", "-c", block], cwd=ROOT, env=self.env,
                                capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)
        dest = self.tmp / "personal-ai-setup"
        files = ("scripts/common.sh", "scripts/check-storage.sh", "scripts/check-brain.sh",
                 "scripts/setup-brain.sh", "scripts/setup-coding.sh", "scripts/vps/systemd/goose-serve.service",
                 "scripts/vps/systemd/herdr.service", "config/goose/config.yaml",
                 "config/goose/custom_providers/together.json", "config/coding/opencode.json",
                 "config/coding/models.json", "config/coding/settings.json", "config/herdr/config.toml")
        self.assertEqual({str(f.relative_to(dest)) for f in dest.rglob("*") if f.is_file()}, set(files))
        for name in files:
            self.assertEqual((dest / name).read_bytes(), (ROOT / name).read_bytes())


class Installation(Sandbox):
    """Exercise both scripts in a temporary tree without sudo or live hosts."""

    def setUp(self):
        super().setUp()
        # Keep the orchestration and file writes. Replace privileged helpers,
        # package downloads and systemd. No test switches ship in the installers.
        scripts = self.tmp / "scripts"
        scripts.mkdir()
        (self.tmp / "config").symlink_to(ROOT / "config")
        (self.tmp / "usr/local/bin").mkdir(parents=True)
        (self.tmp / "etc").mkdir()
        self.fake("ssh-keygen", "exit 0")
        self.fake("systemctl", """
echo "$*" >> "$HOME/systemctl.log"
if [[ $1 == daemon-reload ]]; then
  touch "$HOME/reloaded"
elif [[ $1 == show && -e $HOME/reloaded ]]; then
  echo "${DROP_INS:-}"
fi""")
        self.fake("tailscale", "echo 100.64.1.2")
        self.fake("runuser", 'shift 3; exec "$@"')
        self.fake("tar", "exit 0")
        self.fake("sleep", "exit 0")
        self.fake("node", r"""
[[ $USER == herdr && $1 == "${0%/*}/npm" && -f $HOME/.config/opencode/opencode.json ]]
shift
echo "$*" >> "$HOME/npm.log"
[[ ! -e $HOME/npm-fail ]]""")
        with tarfile.open(self.tmp / "node.tar.gz", "w:gz") as archive:
            archive.add(self.tmp / "node", arcname="node/bin/node")
        common = (SCRIPTS / "common.sh").read_text()
        common += r"""
prepare() {
  work=$(mktemp -d)
  trap 'rm -rf -- "$work"' EXIT
  mkdir -p "$work/pi"
  for app in goose herdr opencode pi/pi; do
    printf '#!/bin/sh\necho "status: running"\n' > "$work/$app"
    chmod +x "$work/$app"
  done
}
download() {
  echo "$1" >> "$HOME/downloads"
  if [[ $2 == node.tar.gz ]]; then cp "$HOME/$2" "$work/$2"; fi
}
account() { mkdir -p "$2"; }
start_service() { echo "$1" >> "$HOME/services"; }
"""
        (scripts / "common.sh").write_text(common.replace("/etc/personal-ai", str(self.tmp / "etc/keys")))
        (scripts / "check-brain.sh").symlink_to("/usr/bin/true")
        for name in ("setup-brain.sh", "setup-coding.sh"):
            script = (SCRIPTS / name).read_text()
            script = re.sub(r"(?<![\w.])/(?:data|etc/systemd|usr/local|opt)/?",
                            lambda m: str(self.tmp) + m[0], script)
            (scripts / name).write_text(script)
        self.base = ("bash", scripts / "setup-brain.sh")
        self.coding = ("bash", scripts / "setup-coding.sh", "mac.pub")
        (self.tmp / "mac.pub").write_text("ssh-ed25519 dummy\n")

    def test_base_only_repeat_and_opt_in(self):
        out = self.command(*self.base, stdin="demo-key\n")
        files = self.tmp / "etc/keys"
        pairing = (files / "pairing.env").read_text()
        self.assertNotIn("demo-key", out)
        self.assertNotIn(pairing.split("=")[1].strip(), out)
        self.assertEqual((files / "pairing.env").stat().st_mode & 0o777, 0o600)
        self.assertEqual((self.tmp / "services").read_text(), "goose-serve.service\n")
        self.assertFalse((self.tmp / "data/herdr").exists())
        self.assertNotIn("herdr", (self.tmp / "downloads").read_text())
        self.assertNotIn("nodejs.org", (self.tmp / "downloads").read_text())
        config = self.tmp / "data/goose/config/config.yaml"
        config.write_text("# my edit\n")
        self.command(*self.base)
        self.assertEqual(config.read_text(), "# my edit\n")
        self.command(*self.coding)
        self.assertFalse((self.tmp / "etc/systemd/system/brain-ssh.service.d").exists())
        self.assertTrue((self.tmp / "data/herdr/.pi/agent/models.json").exists())
        self.assertTrue((self.tmp / "data/herdr/.config/opencode/opencode.json").exists())
        self.assertEqual((files / "pairing.env").read_text(), pairing)
        self.assertEqual((self.tmp / "services").read_text().splitlines(),
                         ["goose-serve.service", "goose-serve.service", "herdr.service"])

    def assisted_install(self):
        self.command(*self.base, stdin="demo-key\n")
        unit = self.tmp / "etc/systemd/system/brain-ssh.service"
        unit.parent.mkdir(parents=True)
        original = self.tmp / "opt/brain-setup/brain-ssh.service"
        original.parent.mkdir(parents=True)
        original.write_bytes((ROOT / "skills/setup-hetzner-brain/assets/brain-ssh.service").read_bytes())
        unit.write_bytes(original.read_bytes())
        return unit, unit.parent / "brain-ssh.service.d/coding.conf"

    def test_private_ssh_adds_only_coding_user_after_success(self):
        unit, override = self.assisted_install()
        admin = unit.read_text()
        self.assertFalse(override.exists())
        self.command(*self.coding)
        text = override.read_text()
        start, = [line for line in admin.splitlines() if line.startswith("ExecStart=")]
        expected = start.replace("AllowUsers=brainadmin", '"AllowUsers=brainadmin herdr"')
        self.assertEqual(text.splitlines(), ["[Service]", "ExecStart=", expected])
        self.assertEqual((self.tmp / "systemctl.log").read_text().splitlines()[-1], "daemon-reload")
        if sys.platform != "darwin":
            self.env["XDG_RUNTIME_DIR"] = str(self.tmp)
            self.command("systemd-analyze", "--user", "--man=no", "--generators=no", "verify", unit)
        self.env["DROP_INS"] = str(override)
        self.command(*self.coding)
        self.assertEqual(override.read_text(), text)
        self.assertEqual(unit.read_text(), admin)
        override.write_text("custom policy")
        self.command(*self.coding, success=False)
        self.assertEqual(override.read_text(), "custom policy")

    def test_unloaded_private_ssh_override_blocks_coding(self):
        _, override = self.assisted_install()
        self.env["DROP_INS"] = str(override.parent / "other.conf")
        self.command(*self.coding, success=False)
        self.assertFalse(override.exists())
        self.assertFalse((self.tmp / "data/herdr/.ssh/authorized_keys").exists())

    def test_refuse_to_change_custom_private_ssh(self):
        unit, override = self.assisted_install()
        unit.write_text(unit.read_text().replace("brainadmin", "other"))
        self.command(*self.coding, success=False)
        self.assertFalse(override.exists())
        self.assertFalse((self.tmp / "data/herdr/.ssh/authorized_keys").exists())

    def test_coding_prepares_matching_plugin_with_temporary_node(self):
        self.command(*self.base, stdin="demo-key\n")
        self.command(*self.coding)
        home = self.tmp / "data/herdr"
        config = home / ".config/opencode"
        downloads = (self.tmp / "downloads").read_text()
        version = re.search(r"/opencode/releases/download/v([\d.]+)/", downloads)[1]
        args = (home / "npm.log").read_text().split()
        self.assertEqual(args[:3], ["install", "--prefix", str(config)])
        self.assertIn("--ignore-scripts", args)
        self.assertIn("--save-exact", args)
        self.assertIn("@opencode-ai/plugin@" + version, args)
        (config / "opencode.json").write_text('{"custom": true}\n')
        self.command(*self.coding)
        self.assertEqual((config / "opencode.json").read_text(), '{"custom": true}\n')
        self.assertFalse(list(home.glob(".node-setup.*")))

    def test_plugin_failure_stops_before_starting_herdr_and_allows_retry(self):
        self.command(*self.base, stdin="demo-key\n")
        marker = self.tmp / "data/herdr/npm-fail"
        marker.parent.mkdir()
        marker.touch()
        output = self.command(*self.coding, success=False)
        self.assertIn("OpenCode plugin installation failed", output)
        self.assertEqual((self.tmp / "services").read_text(), "goose-serve.service\n")
        self.assertFalse(list(marker.parent.glob(".node-setup.*")))
        self.assertFalse((marker.parent / ".ssh/authorized_keys").exists())
        marker.unlink()
        self.command(*self.coding)
        self.assertEqual((self.tmp / "services").read_text(), "goose-serve.service\nherdr.service\n")

    def test_missing_pairing_on_existing_hub(self):
        self.command(*self.base, stdin="demo-key\n")
        pairing = self.tmp / "etc/keys/pairing.env"
        pairing.unlink()
        (self.tmp / "data/goose/data").mkdir()
        output = self.command(*self.base, success=False)
        self.assertIn("restore it from backup", output)
        self.assertFalse(pairing.exists())

    def test_no_coding_before_base_or_silent_key_replacement(self):
        self.command(*self.coding, success=False)
        self.command(*self.base, stdin="demo-key\n")
        self.command(*self.coding)
        (self.tmp / "mac.pub").write_text("ssh-ed25519 another\n")
        self.command(*self.coding, success=False)
        self.assertEqual((self.tmp / "data/herdr/.ssh/authorized_keys").read_text(), "ssh-ed25519 dummy\n")


class Publish(Sandbox):
    def setUp(self):
        super().setUp()
        self.fake("gh", r"""
case "$1 $2" in
  "repo view") echo main ;;
  "pr list") if [[ -f $HOME/pr ]]; then cat "$HOME/pr"; fi ;;
  "pr create")
    [[ "$*" == *"--head agent/demo --base main"* ]]
    git --git-dir="$HOME/github.git" rev-parse refs/heads/agent/demo > "$HOME/head"
    printf '%s\t%s\n' "$(cat "$HOME/head")" 'https://example.test/pr/1' >> "$HOME/pr"
    echo https://example.test/pr/1 ;;
  *) exit 2 ;;
esac""")
        self.command("git", "init", "-q", "-b", "main")
        self.command("git", "config", "user.name", "Test")
        self.command("git", "config", "user.email", "test@example.invalid")
        self.command("git", "commit", "--allow-empty", "-qm", "base")
        self.command("git", "clone", "--bare", ".", "github.git")
        self.command("git", "switch", "-c", "agent/demo")
        (self.tmp / "example").write_text("change for review\n")
        self.command("git", "add", "example")
        self.command("git", "commit", "-qm", "change")
        self.command("git", "clone", "--bare", ".", "brain.git")
        for bare, url in (("github", "https://github.com/test/repo.git"),
                          ("brain", "herdr@ai-brain:repos/test/repo.git")):
            self.command("git", "config", "--global", f"url.{self.tmp}/{bare}.git.insteadOf", url)
        self.publish = (SCRIPTS / "publish.sh", "test/repo", "agent/demo")

    def test_decline_then_approve_once(self):
        output = self.command(*self.publish, stdin="no\n", success=False)
        self.assertIn("change for review", output)
        self.assertFalse((self.tmp / "pr").exists())
        self.command("git", "--git-dir=github.git", "rev-parse", "--verify", "agent/demo", success=False)
        self.command(*self.publish, stdin="PUBLISH\n")
        expected = self.command("git", "rev-parse", "HEAD")
        self.assertEqual(expected, (self.tmp / "head").read_text())
        self.assertIn("example.test/pr/1", self.command(*self.publish))
        self.assertEqual(len((self.tmp / "pr").read_text().splitlines()), 1)
        self.assertEqual(self.command("git", "rev-parse", "main"),
                         self.command("git", "--git-dir=github.git", "rev-parse", "main"))

    def test_show_content_removed_in_a_later_commit(self):
        (self.tmp / "example").write_text("final change\n")
        self.command("git", "commit", "-qam", "revise")
        self.command("git", "push", str(self.tmp / "brain.git"), "agent/demo")
        output = self.command(*self.publish, stdin="cancel\n", success=False)
        self.assertIn("+change for review", output)
        self.assertIn("+final change", output)
        self.assertFalse((self.tmp / "pr").exists())

    def test_publish_without_filevault(self):
        self.fake("fdesetup", """touch "$HOME/filevault-queried"
echo 'FileVault is Off.'""")
        self.assertIn("example.test/pr/1", self.command(*self.publish, stdin="PUBLISH\n"))
        self.assertFalse((self.tmp / "filevault-queried").exists())

    def test_prohibit_bad_target(self):
        self.command(SCRIPTS / "publish.sh", "test/repo", "main", stdin="PUBLISH\n", success=False)
        self.assertFalse((self.tmp / "pr").exists())


if __name__ == "__main__":
    unittest.main()
