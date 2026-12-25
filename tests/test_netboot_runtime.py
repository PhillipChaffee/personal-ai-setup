"""Exercise the two installed entry points against only local Git objects."""
import json
import os
from pathlib import Path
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
