"""Launch the pinned Terraform brain runtime from a checkout or portable skill."""
import argparse
import fcntl
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile

OFFICIAL = "https://github.com/PhillipChaffee/personal-ai-setup.git"
SKILL = Path(__file__).resolve().parents[1]
SLUG = Path("skills/setup-hetzner-brain")


def require(ok: object, message: str) -> None:
    if not ok:
        sys.exit(message)


def git(directory: Path, *args: str, data: bytes = b"") -> str:
    # Public release objects. Disable ambient credentials, URL rewrites, hooks and replacements.
    env = dict(PATH=os.environ["PATH"], HOME=str(directory), GIT_CONFIG_GLOBAL=os.devnull,
               GIT_CONFIG_NOSYSTEM="1", GIT_TERMINAL_PROMPT="0", GIT_NO_REPLACE_OBJECTS="1", GIT_OPTIONAL_LOCKS="0")
    env.update({k: os.environ[k] for k in ("HTTPS_PROXY", "https_proxy", "NO_PROXY", "no_proxy",
                                            "SSL_CERT_FILE", "SSL_CERT_DIR") if k in os.environ})
    cmd = ["git", "-c", "core.hooksPath=/dev/null", "-c", "credential.helper=", "-C", str(directory), *args]
    result = subprocess.run(cmd, env=env, input=data, capture_output=True, timeout=90)
    require(result.returncode == 0, "Pinned runtime unavailable. Select a clean, trusted release checkout.")
    return result.stdout.decode().strip()


def original_revision(run: Path) -> str | None:
    path = run / "ledger.json"
    if not path.exists() and not path.is_symlink():
        return None
    mode = run.lstat()
    require(stat.S_ISDIR(mode.st_mode) and mode.st_uid == os.getuid() and stat.S_IMODE(mode.st_mode) == 0o700,
            "Select the original private run directory.")
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as file:
        mode = os.fstat(file.fileno())
        require(stat.S_ISREG(mode.st_mode) and mode.st_uid == os.getuid() and stat.S_IMODE(mode.st_mode) == 0o600
                and mode.st_size <= 1_000_000, "Select the original private run ledger.")
        ledger = json.load(file)
    require(ledger.get("method") == "terraform-netboot",
            "Use the optical recovery instructions for an optical ledger. Check the original provisioning method.")
    value = ledger.get("runtime_rev")
    require(value is None or isinstance(value, str), "Invalid runtime revision.")
    return value if isinstance(value, str) else None


def clean(checkout: Path, revision: str, cached: bool) -> None:
    require(git(checkout, "rev-parse", "--show-toplevel") == str(checkout)
            and git(checkout, "rev-parse", "HEAD") == revision
            and not git(checkout, "status", "--porcelain", "--untracked-files=all", *(["--ignored"] if cached else [])),
            "The selected runtime checkout changed. Preserve it and use a clean checkout.")


def resolve(revision: str, source: Path | None, cache: Path, local_only: bool) -> Path:
    require(re.fullmatch(r"[0-9a-f]{40}", revision), "Expected a full pinned runtime commit.")
    if source:
        source = source.resolve(strict=True)
        head = git(source, "rev-parse", "HEAD")
        clean(source, head, False)
        kind = git(source, "cat-file", "--batch-check=%(objecttype)", data=(revision + "\n").encode())
        if kind == revision + " missing" and not local_only:
            source = None
        else:
            require(kind == "commit", "Pinned runtime unavailable in the selected checkout.")
    cache.mkdir(mode=0o700, parents=True, exist_ok=True)
    mode = cache.lstat()
    require(stat.S_ISDIR(mode.st_mode) and mode.st_uid == os.getuid() and stat.S_IMODE(mode.st_mode) == 0o700,
            "Select an owner-private runtime cache.")
    checkout = cache.resolve() / revision
    lock = os.open(cache / "resolve.lock", os.O_NOFOLLOW | os.O_CREAT | os.O_RDONLY, 0o600)
    with os.fdopen(lock, "rb") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        if not checkout.exists():
            with tempfile.TemporaryDirectory(dir=cache) as tmp:
                work = Path(tmp).resolve() / "runtime"
                work.mkdir()
                git(work, "init", "--quiet", "--template=")
                git(work, "fetch", "--quiet", "--no-tags", "--depth=1", str(source or OFFICIAL), revision)
                git(work, "checkout", "--quiet", "--detach", revision)
                clean(work, revision, True)
                work.rename(checkout)
        require(not checkout.is_symlink(), "Unexpected runtime cache link.")
        clean(checkout, revision, True)
    return checkout


def main(direct: Path | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checkout", type=Path, help="explicit clean trusted checkout containing the pinned commit")
    parser.add_argument("--cache", type=Path, default=Path.home() / ".cache/hetzner-brain/runtimes")
    parser.add_argument("command", choices=("render", "plan", "apply", "status", "destroy", "resume"))
    parser.add_argument("run", type=Path)
    parser.add_argument("flags", nargs=argparse.REMAINDER)
    if len(sys.argv) >= 2 and sys.argv[-1] in ("-h", "--help") and sys.argv[1] in ("plan", "resume", "destroy", "apply"):
        # Dispatch detailed option help from the pinned runtime without needing a run.
        sys.argv.insert(2, ".")
    args = parser.parse_args()
    source = args.checkout or direct
    if source is None and SKILL.relative_to(SKILL.parents[1]) == SLUG and (SKILL.parents[1] / ".git").exists():
        source = SKILL.parents[1]
    pin = original_revision(args.run)
    if pin is None:
        if (SKILL / "runtime.rev").is_file():
            pin = (SKILL / "runtime.rev").read_text().strip()
        else:
            require(direct is not None, "This portable skill is missing its runtime.rev.")
            pin = git(SKILL.parents[1], "rev-parse", "HEAD")
    checkout = resolve(pin, source, args.cache, local_only=args.checkout is not None)
    if args.command == "render":
        target = checkout / "installer/ubuntu/render.py"
        env = {"PATH": os.environ["PATH"]}
        os.execve(sys.executable, [sys.executable, "-IB", str(target), *args.flags], env)
    script = checkout / "scripts/netboot.py"
    # The checkout was verified before the lifecycle program receives its cloud environment.
    code = ("import sys; from pathlib import Path; "
            "sys.path.insert(0, str(Path(sys.argv.pop(1)).parent)); import netboot; netboot.cli()")
    os.execv(sys.executable, [sys.executable, "-IB", "-c", code, str(script), args.command, str(args.run), *args.flags])


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, TypeError, subprocess.SubprocessError):
        sys.exit("Could not verify the pinned runtime or original run directory.")
