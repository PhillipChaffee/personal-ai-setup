"""Offline Ubuntu installer and first boot cases. No host configuration or network."""
import base64
import hashlib
import json
import re
import shutil
import sys

from test_brain_skill import SKILL, SkillTest


class AutoInstall(SkillTest):
    def setUp(self):
        super().setUp()
        self.skill = self.dir / "skill"
        shutil.copytree(SKILL, self.skill)
        self.generator = self.skill / "scripts/autoinstall.py"
        self.release = self.dir / "release"

    def generate(self):
        self.assertTrue(self.generator.exists(), "No Ubuntu autoinstall generator")
        code, out = self.run_cli(sys.executable, "-B", self.generator, "export", self.release)
        self.assertEqual(code, 0, out)
        data = (self.release / "user-data").read_bytes()
        self.assertTrue(data.startswith(b"#cloud-config\n"))
        self.assertLessEqual(len(data), 32768)
        self.assertNotIn(self.env["HCLOUD_TOKEN"].encode(), data)
        return json.loads(data.split(b"\n", 1)[1])["autoinstall"]

    def test_release_works_without_a_public_download_or_secrets(self):
        cfg = self.generate()
        self.assertEqual(cfg["version"], 1)
        self.assertEqual(cfg["interactive-sections"], ["storage", "identity"])
        self.assertNotIn("identity", cfg)
        self.assertNotIn("storage", cfg)
        self.assertFalse(cfg["ssh"]["install-server"])
        self.assertTrue((self.release / "meta-data").is_file())
        script = (self.release / "brain-v2.sh").read_bytes()
        self.assertIn(base64.b64encode((SKILL / "assets/brain-v1.tar.gz").read_bytes()), script)
        self.assertEqual(cfg["late-commands"], [["bash", "-c", script.decode(), "brain-v2", "--installer"]])
        for name in ["brain-v2.sh", "user-data", "meta-data"]:
            checksum = hashlib.sha256((self.release / name).read_bytes()).hexdigest()
            self.assertIn(f"{checksum}  {name}\n", (self.release / "SHA256SUMS").read_text())
        code, _ = self.run_cli(sys.executable, "-B", self.generator, "export", self.release)
        self.assertNotEqual(code, 0, "Never overwrite an earlier export")

    def test_installer_skips_optional_translations_during_mirror_sync(self):
        cfg = self.generate()
        conf = cfg.get("apt", {}).get("conf", "")
        self.assertIn('Acquire::Languages "none";', conf)
        self.assertIn('Acquire::Retries "3";', conf)
        self.assertEqual(cfg.get("updates", "security"), "security")
        if shutil.which("apt-config"):
            path = self.dir / "apt.conf"
            path.write_text(conf)
            code, out = self.run_cli("apt-config", "-c", path, "dump")
            self.assertEqual(code, 0, out)
            languages = [line for line in out.splitlines() if line.startswith("Acquire::Languages::")]
            self.assertEqual(languages, ['Acquire::Languages:: "none";'])
            self.assertIn('Acquire::Retries "3";', out.splitlines())

    def test_mac_key_is_public_only_and_disables_password_login(self):
        public = self.dir / "mac.pub"
        self.env["BRAIN_SSH_PUB"] = str(public)
        key = "ssh-ed25519 " + base64.b64encode(b"\0\0\0\x0bssh-ed25519\0\0\0 " + bytes(range(32))).decode()
        public.write_text(key + " personal-comment\n")
        cfg = self.generate()
        self.assertEqual(cfg["ssh"], {"install-server": True, "allow-pw": False,
                                      "authorized-keys": [key]})
        self.assertNotIn("personal-comment", (self.release / "user-data").read_text())

    def test_refuse_malformed_or_multiple_public_keys(self):
        public = self.dir / "bad.pub"
        self.env["BRAIN_SSH_PUB"] = str(public)
        for bad in ["PRIVATE", "ssh-ed25519 Zm9v", "ssh-ed25519 AAAA\nssh-ed25519 AAAA"]:
            public.write_text(bad)
            code, _ = self.run_cli(sys.executable, "-B", self.generator, "export", self.release)
            self.assertNotEqual(code, 0)
            self.assertFalse(self.release.exists())

    def test_broken_archive_blocks_quote_before_hcloud(self):
        asset = self.skill / "assets/brain-v1.tar.gz"
        asset.write_bytes(asset.read_bytes() + b"tampered")
        code, out = self.run_cli(sys.executable, "-B", self.skill / "scripts/hetzner.py",
                                 "quote", "cx33", "fsn1", "45")
        self.assertNotEqual(code, 0)
        self.assertIn("archive", out.lower())
        self.assertFalse(self.release.exists())

    def test_verified_release_only_emits_boot_arguments_for_identical_files(self):
        self.generate()
        curl = self.dir / "curl"
        curl.write_text('#!/bin/bash\nset -eu\nfor arg do :; done\ncat "$HOME/release/${arg##*/}"\n')
        curl.chmod(0o700)
        verify = (sys.executable, "-B", self.generator, "verify")
        url = "https://example.com/releases/v2/"
        for bad in ["http://example.com/", "https://user:secret@example.com/", url + "?token=abc",
                    url + "release;cmd/", "https://example.com/release without slash"]:
            code, out = self.run_cli(*verify, bad)
            self.assertNotEqual(code, 0)
            self.assertNotIn("ds=nocloud", out)
        code, out = self.run_cli(*verify, url)
        self.assertEqual(code, 0, out)
        self.assertIn(url, out)
        self.assertIn("ds=nocloud", out)
        (self.release / "user-data").write_text("a different payload")
        code, out = self.run_cli(*verify, url)
        self.assertNotEqual(code, 0)
        self.assertNotIn("ds=nocloud", out)

    def fake(self, name, body):
        tool = self.dir / name
        tool.write_text("#!/bin/bash\nset -eu\n" + body + "\n")
        tool.chmod(0o700)

    def test_metadata_recovery_verifies_the_original_quote_before_sudo(self):
        self.generate()
        guide = (self.skill / "references/autoinstall.md").read_text()
        blocks = [s for s in re.findall(r'```bash\n(.*?)```', guide, re.S)
                  if "/hetzner/v1/userdata" in s]
        self.assertEqual(len(blocks), 1, "No metadata recovery path")
        self.fake("curl", """[[ $* == *'--noproxy *'* ]]
[[ $* == *'http://169.254.169.254/hetzner/v1/userdata'* ]]
cp "$HOME/release/user-data" profile""")
        self.fake("sudo", """[[ $* == 'bash brain-v2.sh --installed' ]]
cmp "$HOME/release/brain-v2.sh" brain-v2.sh
touch "$HOME/installed" """)
        self.env["TMPDIR"] = str(self.dir)
        self.env["PROFILE_SHA"] = "0" * 64
        self.assertNotEqual(self.run_cli("bash", "-c", blocks[0])[0], 0)
        self.assertFalse((self.dir / "installed").exists())
        self.env["PROFILE_SHA"] = hashlib.sha256((self.release / "user-data").read_bytes()).hexdigest()
        code, out = self.run_cli("bash", "-c", blocks[0])
        self.assertEqual(code, 0, out)
        self.assertTrue((self.dir / "installed").exists())

    def test_release_recovery_download_checks_hash_before_install(self):
        self.generate()
        guide = (self.skill / "references/autoinstall.md").read_text()
        snippet = next(b for b in re.findall(r'```bash\n(.*?)```', guide, re.S) if "--proto-redir" in b)
        self.fake("curl", """[[ $* == *'https://example.com/v2/brain-v2.sh'* ]]
cp "$HOME/release/brain-v2.sh" brain-v2.sh""")
        self.fake("sudo", """[[ $* == 'bash brain-v2.sh --installed' ]]
touch "$HOME/installed" """)
        self.env.update(TMPDIR=str(self.dir), BASE_URL="https://example.com/v2/", EXPECTED="0" * 64)
        self.assertNotEqual(self.run_cli("bash", "-c", snippet)[0], 0)
        self.assertFalse((self.dir / "installed").exists())
        self.env["EXPECTED"] = hashlib.sha256((self.release / "brain-v2.sh").read_bytes()).hexdigest()
        code, out = self.run_cli("bash", "-c", snippet)
        self.assertEqual(code, 0, out)
        self.assertTrue((self.dir / "installed").exists())

    def test_loader_stops_before_restart_on_untrusted_metadata(self):
        sys.path.insert(0, str(self.skill / "scripts"))
        self.addCleanup(sys.path.pop, 0)
        from installer_console import command
        self.generate()
        profile = self.release / "user-data"
        sha = hashlib.sha256(profile.read_bytes()).hexdigest()
        self.fake("curl", 'cp "$HOME/download" "$HOME/profile"')
        self.fake("snap", '[[ $* == "restart subiquity" ]]; touch "$HOME/restarted"')
        snippet = command(sha).replace("/tmp/brain-profile", str(self.dir / "profile"))
        snippet = snippet.replace("/autoinstall.yaml", str(self.dir / "autoinstall.yaml"))
        downloaded = self.dir / "download"
        downloaded.write_bytes(b"fake")
        self.assertNotEqual(self.run_cli("bash", "-c", snippet)[0], 0)
        self.assertFalse((self.dir / "restarted").exists())
        downloaded.write_bytes(profile.read_bytes())
        code, out = self.run_cli("bash", "-c", snippet)
        self.assertEqual(code, 0, out)
        self.assertTrue((self.dir / "restarted").exists())
        self.assertEqual((self.dir / "autoinstall.yaml").read_bytes(), profile.read_bytes())
        self.assertNotEqual(self.run_cli("bash", "-c", snippet)[0], 0)

    def test_console_sends_shift_for_shell_metacharacters(self):
        import struct
        sys.path.insert(0, str(self.skill / "scripts"))
        self.addCleanup(sys.path.pop, 0)
        from installer_console import Console
        events = bytearray()

        class Socket:
            def send(self, data):
                events.extend(data)

            def recv(self, timeout):
                return (b"RFB 003.008\n\x01\x01" + bytes(4) +
                        struct.pack(">HH", 1280, 800) + bytes(20))

        console = Console(Socket())
        events.clear()
        for char in "!&*|S":
            console.press(ord(char))
        actual = list(struct.iter_unpack(">BBxxI", events))
        for i, char in enumerate("!&*|S"):
            self.assertEqual(actual[4*i:4*i+4], [(4, 1, 65505), (4, 1, ord(char)),
                                                (4, 0, ord(char)), (4, 0, 65505)])

    def test_stage_on_verified_target_only(self):
        if sys.platform == "darwin":
            self.skipTest("Requires Ubuntu systemd and GNU coreutils")
        public = self.dir / "mac.pub"
        blob = base64.b64encode(b"\0\0\0\x0bssh-ed25519\0\0\0 " + bytes(range(32)))
        public.write_bytes(b"ssh-ed25519 " + blob)
        self.env["BRAIN_SSH_PUB"] = str(public)
        command = self.generate()["late-commands"][0]
        target = self.dir / "target"
        for path in ("etc/systemd/system", "opt", "usr/lib/systemd/system"):
            (target / path).mkdir(parents=True)
        (target / "etc/os-release").write_text('ID=ubuntu\nVERSION_ID="24.04"\n')
        (target / "usr/lib/systemd/system/multi-user.target").write_text("[Unit]\nDescription=Boot\n")
        # Use a disposable target, real archive and real offline systemctl enable.
        self.fake("uname", "echo x86_64")
        self.fake("findmnt", "echo 253:0")
        self.fake("lsblk", 'echo "$STACK"')
        self.fake("mountpoint", '[[ $2 == "$HOME/target" ]]')
        command[2] = command[2].replace('root=/target', 'root="$HOME/target"').replace('$EUID', '0')
        self.assertIn('root="$HOME/target"', command[2])
        dest = target / "opt/brain-setup"
        self.env["STACK"] = "part ext4\ndisk"
        self.assertNotEqual(self.run_cli(*command)[0], 0)
        self.assertFalse(dest.exists())
        self.env["STACK"] = "lvm ext4\ncrypt LVM2_member\npart crypto_LUKS\ndisk"
        code, out = self.run_cli(*command)
        self.assertEqual(code, 0, out)
        self.assertTrue((dest / "scripts/setup-brain.sh").is_file())
        self.assertEqual((dest / "brain-ssh.service").read_bytes(),
                         (self.skill / "assets/brain-ssh.service").read_bytes())
        for name in ["ssh.socket", "ssh.service"]:
            self.assertEqual(str((target / "etc/systemd/system" / name).readlink()), "/dev/null")
        self.assertEqual((dest / "scripts/first-boot.sh").read_bytes(),
                         (self.skill / "scripts/first-boot.sh").read_bytes())
        unit = target / "etc/systemd/system/brain-setup.service"
        self.assertTrue((unit.parent / "multi-user.target.wants" / unit.name).is_symlink())
        self.assertNotEqual(self.run_cli(*command)[0], 0, "Never overwrite a previous setup")
        self.env["XDG_RUNTIME_DIR"] = str(self.dir)
        code, out = self.run_cli("systemd-analyze", "--user", "--man=no", "--generators=no", "verify", unit)
        self.assertEqual(code, 0, out)


class FirstBoot(SkillTest):
    def setUp(self):
        super().setUp()
        source = SKILL / "scripts/first-boot.sh"
        self.assertTrue(source.is_file(), "No first-boot automation")
        scripts = self.dir / "scripts"
        scripts.mkdir()
        (self.dir / "etc").mkdir()
        self.boot = scripts / "first-boot.sh"
        script = source.read_text().replace("$EUID", "0").replace("-t 0", "-n fixture")
        for directory in ("/var/", "/etc/", "/data/", "/usr/share/"):
            script = script.replace(directory, str(self.dir) + directory)
        self.boot.write_text(script)
        self.env.update(STORAGE="ok", JOIN="ok", SETUP="ok")
        for name, body in {
            "scripts/check-storage.sh": '[[ $STORAGE == ok ]]',
            "scripts/setup-brain.sh": '[[ -e $HOME/joined && $SETUP == ok ]]',
            "scripts/check-brain.sh": "exit 0",
            "apt-get": "exit 0", "systemctl": "exit 0", "ufw": "exit 0",
            "tailscale": r"""
case "$1" in
  status) if [[ -e $HOME/joined ]]; then
    echo '{"BackendState":"Running","Self":{"Online":true}}'
  else echo '{"BackendState":"NeedsLogin"}'; exit 1; fi ;;
  up) [[ $JOIN == ok ]] || exit 1; touch "$HOME/joined" ;;
  ip) echo "100.64.1.2" ;;
  *) exit 42 ;;
esac""",
        }.items():
            path = self.dir / name
            path.write_text('#!/bin/bash\nset -eu\necho "' + name + ' $*" >> "$HOME/actions"\n' + body)
            path.chmod(0o700)

    def launch(self, expected):
        code, out = self.run_cli("bash", self.boot)
        self.assertEqual(code == 0, expected, out)
        self.assertEqual((self.dir / ".complete").exists(), expected)
        return (self.dir / "actions").read_text().splitlines()

    def test_ssh_enabled_only_after_tailnet_join(self):
        (self.dir / "brain-ssh.service").touch()
        self.env["JOIN"] = "fail"
        self.assertNotIn("brain-ssh.service", "\n".join(self.launch(False)))
        self.env["JOIN"] = "ok"
        self.fake_host_key()
        calls = self.launch(True)
        self.assertIn("ufw allow in on tailscale0 to any port 22 proto tcp", calls)
        self.assertLess(calls.index("tailscale up --hostname=ai-brain --ssh=false --timeout=10m --qr --qr-format=large"),
                        calls.index("systemctl enable --now brain-ssh.service"))

    def fake_host_key(self):
        for binary in ["ssh-keygen", "install"]:
            tool = self.dir / binary
            tool.write_text("#!/bin/bash\nexit 0\n")
            tool.chmod(0o700)

    def test_failed_storage_check_changes_nothing(self):
        self.env["STORAGE"] = "fail"
        self.assertEqual([c.strip() for c in self.launch(False)], ["scripts/check-storage.sh"])

    def test_sign_in_failure_never_starts_goose(self):
        self.env["JOIN"] = "fail"
        calls = "\n".join(self.launch(False))
        self.assertIn("tailscale up", calls)
        self.assertNotIn("setup-brain.sh", calls)

    def test_retry_reuses_joined_tailnet_and_marks_only_after_success(self):
        self.env["SETUP"] = "fail"
        self.launch(False)
        self.env["SETUP"] = "ok"
        calls = "\n".join(self.launch(True))
        self.assertIn("ufw default deny incoming", calls)
        self.assertIn("ufw allow in on tailscale0 to any port 3284 proto tcp", calls)
        self.assertNotIn("port 22", calls)
        self.assertEqual(calls.count("tailscale up"), 1)
        self.assertEqual(calls.count("scripts/setup-brain.sh"), 2)
        self.assertEqual("\n".join(self.launch(True)).count("scripts/setup-brain.sh"), 2)

    def test_automatic_tailscale_install_in_a_fresh_console(self):
        # The fake package manager only exposes tailscale after installing it.
        for item in ("etc/apt/sources.list.d", "usr/share/keyrings"):
            (self.dir / item).mkdir(parents=True)
        (self.dir / "tailscale").rename(self.dir / "staged")
        curl = self.dir / "curl"
        curl.write_text("""#!/bin/bash
set -eu
[[ $* == *https://pkgs.tailscale.com/stable/ubuntu/noble.noarmor.gpg* ]]
echo key > .tailscale-key
""")
        curl.chmod(0o700)
        apt = self.dir / "apt-get"
        apt.write_text("""#!/bin/bash
set -eu
if [[ $* == *'install -y tailscale tailscale-archive-keyring'* ]]; then
    [[ -s "$HOME/usr/share/keyrings/tailscale-archive-keyring.gpg" ]]
    grep -q 'signed-by=.*pkgs.tailscale.com/stable/ubuntu noble main' "$HOME/etc/apt/sources.list.d/tailscale.list"
    mv "$HOME/staged" "$HOME/tailscale"
fi
""")
        # The fake tools must be the only possible external service commands.
        for binary in ("bash", "dirname", "install", "grep", "chmod", "jq", "touch", "mv"):
            (self.dir / binary).symlink_to(shutil.which(binary))
        self.env["PATH"] = str(self.dir)
        calls = self.launch(True)
        self.assertIn("systemctl enable --now tailscaled.service", calls)
        self.assertLess(calls.index("ufw --force enable"), calls.index("systemctl enable --now tailscaled.service"))

    def test_local_recheck_still_rejects_an_unencrypted_disk(self):
        (self.dir / ".complete").touch()
        self.env["STORAGE"] = "fail"
        code, _ = self.run_cli("bash", self.boot)
        self.assertNotEqual(code, 0)
        self.assertFalse((self.dir / "joined").exists())

    def test_goose_inactive_never_reports_completion(self):
        (self.dir / "systemctl").write_text('#!/bin/bash\n[[ $1 != is-active ]]\n')
        self.assertIn("scripts/setup-brain.sh", "\n".join(self.launch(False)))
