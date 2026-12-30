"""Exercise the two installed entry points against only local Git objects."""
import json
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SKILL = Path("skills/setup-hetzner-brain")
LAUNCHER = Path("scripts/netboot_runtime.py")
PUBLIC = "age1" + "q" * 58


class PinnedRuntime(unittest.TestCase):
    def test_only_the_requested_secret_reaches_a_capable_pinned_runtime(self):
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            skill, source, run = (root / n for n in ("portable", "source", "run"))
            for folder in (skill / "scripts", source / "scripts", run):
                folder.mkdir(mode=0o700, parents=True)
            shutil.copyfile(ROOT / SKILL / LAUNCHER, skill / LAUNCHER)
            env = dict(HOME=name, PATH=os.environ["PATH"], GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)

            def git(*args):
                return subprocess.check_output(["git", "-c", "user.email=test@example.invalid", "-c", "user.name=Test",
                                                "-c", "commit.gpgsign=false", *args], cwd=source, env=env,
                                               stderr=subprocess.PIPE, text=True).strip()

            git("init", "-q")
            (source / "scripts/netboot.py").write_text(
                'import os, sys\n'
                'def cli():\n'
                '    assert not any(os.getenv(k, "absent") in sys.argv for k in ("TOGETHER_API_KEY", "TS_AUTHKEY"))\n'
                '    print(*(k for k in ("TOGETHER_API_KEY", "TS_AUTHKEY") if k in os.environ))\n')
            git("add", ".")
            git("commit", "-qm", "old runtime")
            old = git("rev-parse", "HEAD")
            credentials = Path("scripts/netboot_credentials.py")
            shutil.copyfile(ROOT / credentials, source / credentials)
            git("add", ".")
            git("commit", "-qm", "credential-aware runtime")
            # f6a06f2 can take Together credentials but unconditionally opens a browser on enroll.
            credentials_only = git("rev-parse", "HEAD")
            (source / "scripts/netboot_enrollment.py").touch()
            git("add", ".")
            git("commit", "-qm", "key enrollment runtime")
            current = git("rev-parse", "HEAD")
            (source / "scripts/netboot_install.py").touch()
            git("add", ".")
            git("commit", "-qm", "supervised runtime")
            supervised = git("rev-parse", "HEAD")
            (source / SKILL / "scripts").mkdir(parents=True)
            (source / SKILL / "scripts/goose_server.py").touch()
            git("add", ".")
            git("commit", "-qm", "server runtime")
            server = git("rev-parse", "HEAD")
            (skill / "runtime.rev").write_text(server)
            together, enrollment = secrets.token_hex(), secrets.token_hex()
            ledger = run / "ledger.json"
            apply = ["--approve", "code", "--backup", "/separate.age"]
            receipt = ["--step", "recover", "--approve-disk", "a"*64, "--backup", "/file"]
            keys = "TOGETHER_API_KEY TS_AUTHKEY"
            for revision, command, args, allowed in (
                    (old, "status", [], ""),
                    (old, "destroy", ["--approve", "code"], ""),
                    (old, "plan", [], ""),
                    (old, "apply", ["--approve", "code"], ""),
                    (old, "resume", ["--step", "verify-guest"], ""),
                    (old, "resume", ["--step", "enroll"], None),
                    (old, "resume", ["--step=together"], None),
                    (old, "resume", receipt, None),
                    (credentials_only, "resume", ["--step=enroll"], None),
                    (credentials_only, "resume", ["--step=together"], "TOGETHER_API_KEY"),
                    (current, "resume", receipt, ""),
                    (current, "resume", ["--step=unlock"], None),
                    (current, "resume", ["--step", "admin-password"], None),
                    (current, "resume", ["--step", "enroll"], "TS_AUTHKEY"),
                    (current, "resume", ["--ip", "100.64.0.1", "--step=together"], "TOGETHER_API_KEY"),
                    (current, "resume", ["--step", "enroll", "--browser"], None),
                    (current, "resume", ["--step", "enroll", "--ask-key"], None),
                    (current, "resume", ["--step=together", "--ask-key"], None),
                    (supervised, "status", [], ""),
                    (supervised, "destroy", [], ""),
                    (supervised, "plan", ["--through-desktop"], None),
                    (supervised, "apply", apply, None),
                    (supervised, "apply", [*apply, "--ask-keys"], None),
                    (supervised, "apply", [*apply, "--unlock-once"], None),
                    (supervised, "resume", ["--step", "desktop"], None),
                    (supervised, "resume", ["--step", "verify-guest", "--step", "desktop"], None),
                    (supervised, "resume", ["--step", "recover"], None),
                    (supervised, "resume", ["--step", "inspect-disk"], ""),
                    (supervised, "resume", ["--step", "unlock-console"], ""),
                    (server, "plan", ["--through-server"], ""),
                    (server, "resume", ["--step", "verify-server"], ""),
                    (server, "resume", ["--step=pairing"], ""),
                    (server, "resume", ["--step", "recover"], ""),
                    (server, "apply", apply, ""),
                    (server, "apply", [*apply, "--unlock-once", "--unlock-once"], ""),
                    (server, "apply", [*apply, "--unlock-once"], keys),
                    (server, "apply", [*apply, "--unlock-once", "--ask-keys"], keys),
                    (server, "resume", ["--step", "enroll"], "TS_AUTHKEY"),
                    (server, "resume", ["--step", "enroll", "--browser"], "TS_AUTHKEY"),
                    (server, "resume", ["--step", "enroll", "--ask-key"], "TS_AUTHKEY"),
                    (server, "resume", ["--step=together", "--ask-key"], "TOGETHER_API_KEY")):
                with self.subTest(revision=revision, args=args):
                    before = json.dumps(dict(method="terraform-netboot", runtime_rev=revision, server_id=10))
                    ledger.write_text(before)
                    ledger.chmod(0o600)
                    secrets_env = dict(TOGETHER_API_KEY=together, TS_AUTHKEY=enrollment)
                    if allowed and ("--ask-key" in args or "--browser" in args):
                        secrets_env[allowed] = ""  # An explicit empty key must reach validation.
                    proc = subprocess.run([sys.executable, "-IB", str(skill / LAUNCHER), "--checkout", str(source),
                                           command, str(run), *args], env=env | secrets_env, capture_output=True, text=True)
                    if allowed is None:
                        self.assertNotEqual(proc.returncode, 0)
                        self.assertIn("original", proc.stderr)
                        self.assertEqual(proc.stdout, "")
                    else:
                        self.assertEqual(proc.returncode, 0, proc.stderr)
                        self.assertEqual(proc.stdout.strip(), allowed)
                    self.assertEqual(ledger.read_text(), before)

            # The compatibility command uses the verified cache populated above, never the new pin.
            shutil.copyfile(ROOT / SKILL / "scripts/mac_prompt.py", skill / "scripts/mac_prompt.py")
            ledger.write_text(json.dumps(dict(method="terraform-netboot", runtime_rev=supervised, server_id=10)))
            proc = subprocess.run([sys.executable, "-IB", "-c",
                                   "import sys; sys.path.insert(0,sys.argv.pop(1)); import mac_prompt; mac_prompt.main()",
                                   str(skill / "scripts"), "recover-netboot", str(run), "10"],
                                  env=env, capture_output=True, text=True)
            self.assertNotEqual(proc.returncode, 0)
            self.assertIn("original", proc.stderr)
            self.assertEqual(proc.stdout, "")

    def test_offline_pins_render_the_same_bytes_and_preserve_the_operator_checkout(self):
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            src, skill, stale = (root / n for n in ("release", "portable", "yesterday"))
            for folder in (src, skill / "scripts", stale):
                folder.mkdir(parents=True)
            self.assertTrue((ROOT / SKILL / LAUNCHER).is_file(), "copied skill must supply the standalone runtime launcher")
            shutil.copytree(ROOT / "installer/ubuntu", src / "installer/ubuntu", ignore=shutil.ignore_patterns("__pycache__"))
            (src / "scripts").mkdir()
            shutil.copyfile(ROOT / "scripts/netboot.py", src / "scripts/netboot.py")
            (src / SKILL / "scripts").mkdir(parents=True)
            shutil.copyfile(ROOT / SKILL / LAUNCHER, src / SKILL / LAUNCHER)
            shutil.copyfile(ROOT / SKILL / LAUNCHER, skill / LAUNCHER)
            env = dict(HOME=name, PATH=os.environ["PATH"], GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
            git_env = env.copy()
            def git(*args, cwd=src):
                return subprocess.check_output(["git", "-c", "user.email=test@example.invalid", "-c", "user.name=Test",
                                                "-c", "commit.gpgsign=false", *args], cwd=cwd, env=git_env,
                                               stderr=subprocess.PIPE, text=True).strip()
            git("init", "-q")
            git("add", ".")
            git("commit", "-qm", "first runtime")
            first = git("rev-parse", "HEAD")
            git("clone", "--quiet", str(src), str(stale))
            dirty = stale / "installer/ubuntu/bootstrap.sh"
            dirty.write_text("preserve me")
            (skill / "runtime.rev").write_text(first)
            (src / SKILL / "runtime.rev").write_text(first)
            base = root / "base"
            base.write_text('#cloud-config\n{"autoinstall":{"ssh":{},"late-commands":[]}}')
            run = root / "run"
            run.mkdir(mode=0o700)
            events = root / "fetches"
            # Public transport boundary: rewrite only the hardcoded official URL, and never use the network.
            helper = root / "git"
            real = shutil.which("git")
            helper.write_text("#!" + sys.executable + "\n" + f"""
import os, sys
from pathlib import Path
args = sys.argv[1:]
if 'HCLOUD_TOKEN' in os.environ: sys.exit(91)
for i, value in enumerate(args):
    if value.startswith('https://'):
        assert value == 'https://github.com/PhillipChaffee/personal-ai-setup.git'
        with Path({str(events)!r}).open('a') as out: out.write('fetch\\n')
        args[i] = {str(src)!r}
os.execv({real!r}, [{real!r}, *args])
""")
            helper.chmod(0o700)
            env.update(PATH=f"{name}:{env['PATH']}", HCLOUD_TOKEN="synthetic")
            def render(script, *options, ok=True):
                output = root / "out/user-data"
                output.unlink(missing_ok=True)
                proc = subprocess.run([sys.executable, "-IB", str(script), *options, "render", str(run),
                                       "--base-profile", str(base), "--run-id", "test", "--recipient", PUBLIC,
                                       "--out", str(output.parent)], env=env, cwd=stale, capture_output=True)
                self.assertEqual(proc.returncode == 0, ok, proc.stderr)
                self.assertEqual(output.exists(), ok)
                return output.read_bytes() if ok else None
            one = render(skill / LAUNCHER)
            self.assertEqual(events.read_text(), "fetch\n")
            self.assertEqual(render(skill / LAUNCHER), one)
            git("add", ".")
            git("commit", "-qm", "ship pin")
            # Use a fresh cache: a checkout one commit past its runtime resolves locally.
            self.assertEqual(render(src / "scripts/netboot.py", "--cache", str(root / "offline")), one)
            self.assertEqual(events.read_text(), "fetch\n")
            shallow = root / "shallow"
            git("clone", "-q", "--depth=1", src.as_uri(), str(shallow))
            self.assertEqual(render(shallow / "scripts/netboot.py", "--cache", str(root / "cold")), one)
            self.assertEqual(events.read_text(), "fetch\nfetch\n")
            with (src / "installer/ubuntu/bootstrap.sh").open("a") as out:
                out.write("\n# release two\n")
            git("add", ".")
            git("commit", "-qm", "second runtime")
            second = git("rev-parse", "HEAD")
            (skill / "runtime.rev").write_text(second)
            self.assertNotEqual(render(skill / LAUNCHER), one)
            ledger = run / "ledger.json"
            ledger.write_text(json.dumps(dict(method="terraform-netboot", runtime_rev=first)))
            ledger.chmod(0o600)
            self.assertEqual(render(skill / LAUNCHER), one)
            render(skill / LAUNCHER, "--checkout", str(stale), ok=False)
            self.assertEqual(dirty.read_text(), "preserve me")
            unversioned = json.dumps(dict(method="terraform-netboot", server_id=10))
            ledger.write_text(unversioned)
            prior_fetches = events.read_bytes()
            render(skill / LAUNCHER, ok=False)
            self.assertEqual(ledger.read_text(), unversioned)
            self.assertEqual(events.read_bytes(), prior_fetches)
            help_run = subprocess.run([sys.executable, "-IB", str(skill / LAUNCHER), "resume", str(run), "--help"],
                                      cwd=stale, env=env, capture_output=True)
            self.assertIn(b"original runtime revision", help_run.stderr)
            ledger.unlink()
            (skill / "runtime.rev").write_text("1" * 40)
            render(skill / LAUNCHER, ok=False)
