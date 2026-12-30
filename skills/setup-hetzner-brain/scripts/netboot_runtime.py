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
from typing import Any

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


def original_revision(run: Path, recovery_server: int | None = None) -> str | None:
    path = run / "ledger.json"
    if not path.exists() and not path.is_symlink():
        require(recovery_server is None, "Recovery needs the original run ledger and server ID.")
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
    require(isinstance(ledger, dict), "Invalid private run ledger.")
    return ledger_revision(ledger, recovery_server)


def ledger_revision(ledger: dict[str, Any], recovery_server: int | None) -> str:
    require(ledger.get("method") == "terraform-netboot",
            "Use the optical recovery instructions for an optical ledger. Check the original provisioning method.")
    if recovery_server is not None:
        require(recovery_server > 0 and type(ledger.get("server_id")) is int and ledger["server_id"] == recovery_server,
                "Recovery server ID differs from the original run ledger.")
    value = ledger.get("runtime_rev")
    if not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{40}", value):
        sys.exit("Missing or invalid original runtime revision. Restore the original pinned private ledger.")
    return value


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


def legacy_allowed(command: str, flags: list[str], credentials: bool, enrollment: bool) -> bool:
    """Limit original releases to commands that cannot activate a GUI or read app settings."""
    if command in ("status", "destroy") or flags in (["-h"], ["--help"]):
        return True
    if command == "plan":
        return "--through-desktop" not in flags
    if command == "apply":
        return ((len(flags) == 2 and flags[0] == "--approve")
                or (len(flags) == 1 and flags[0].startswith("--approve=")))
    selector = argparse.ArgumentParser(add_help=False, allow_abbrev=False)
    for flag in ("--step", "--backup", "--approve-disk", "--ip", "--ssh-pin"):
        selector.add_argument(flag, action="append")
    choice, other = selector.parse_known_args(flags)
    if other or len(choice.step or []) != 1:
        return False
    step = choice.step[0]
    if step == "recover":
        return credentials and len(choice.backup or []) == len(choice.approve_disk or []) == 1
    if step == "enroll":
        return credentials and enrollment
    if step == "together":
        return credentials
    return step in ("inspect-console", "inspect-disk", "power-on", "unlock-console", "verify-guest")


def selected_credentials(command: str, flags: list[str]) -> dict[str, str]:
    together = os.environ.pop("TOGETHER_API_KEY", None)
    enrollment = os.environ.pop("TS_AUTHKEY", None)
    selector = argparse.ArgumentParser(add_help=False, allow_abbrev=False)
    if command == "apply":
        selector.add_argument("--backup", type=Path, action="append")
        selector.add_argument("--approve", action="append")
        selector.add_argument("--ask-keys", action="store_true")
        selector.add_argument("--unlock-once", action="count")
        choice, other = selector.parse_known_args(flags)
        if (not other and choice.unlock_once == 1 and len(choice.approve or []) == len(choice.backup or []) == 1
                and choice.backup[0].is_absolute()):
            return {k: v for k, v in (("TS_AUTHKEY", enrollment), ("TOGETHER_API_KEY", together)) if v is not None}
    if command == "resume":
        selector.add_argument("--step", action="append")
        choice, _ = selector.parse_known_args(flags)
        if choice.step == ["together"] and together is not None:
            return {"TOGETHER_API_KEY": together}
        if choice.step == ["enroll"] and enrollment is not None:
            return {"TS_AUTHKEY": enrollment}
    return {}


def main(direct: Path | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checkout", type=Path, help="explicit clean trusted checkout containing the pinned commit")
    parser.add_argument("--cache", type=Path, default=Path.home() / ".cache/hetzner-brain/runtimes")
    parser.add_argument("--recovery-server", type=int, help=argparse.SUPPRESS)
    parser.add_argument("command", choices=("render", "plan", "apply", "status", "destroy", "resume"))
    parser.add_argument("run", type=Path)
    parser.add_argument("flags", nargs=argparse.REMAINDER)
    if len(sys.argv) == 3 and sys.argv[-1] in ("-h", "--help") and sys.argv[1] in ("plan", "resume", "destroy", "apply"):
        # Dispatch detailed option help from the pinned runtime without needing a run.
        sys.argv.insert(2, ".")
    args = parser.parse_args()
    credential = selected_credentials(args.command, args.flags)
    source = args.checkout or direct
    if source is None and SKILL.relative_to(SKILL.parents[1]) == SLUG and (SKILL.parents[1] / ".git").exists():
        source = SKILL.parents[1]
    require(args.recovery_server is None or (args.command == "resume" and args.flags == ["--step", "recover"]),
            "Use the recovery server selector only with the private disk-receipt step.")
    pin = original_revision(args.run, args.recovery_server)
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
    credentials = script.with_name("netboot_credentials.py").is_file()
    server = (checkout / SLUG / "scripts/goose_server.py").is_file()
    enrollment = script.with_name("netboot_enrollment.py").is_file()
    require(server or legacy_allowed(args.command, args.flags, credentials, enrollment),
            "This step could use a GUI on the original pinned release. Preserve the run and check status.")
    # The checkout was verified before the lifecycle program receives its cloud environment.
    code = ("import sys; from pathlib import Path; "
            "sys.path.insert(0, str(Path(sys.argv.pop(1)).parent)); import netboot; netboot.cli()")
    env = os.environ.copy()
    # Older verified runtimes do not remove step credentials before starting children.
    if credentials and (args.command == "resume" or (server and script.with_name("netboot_install.py").is_file())):
        env.update(credential)
    env.pop("BRAIN_RECOVERY_SERVER_ID", None)
    if args.recovery_server is not None:
        # All released runtimes enforce the ledger's immutable ID. Newer ones also
        # recheck the compatibility command's explicit selection under run.lock.
        env["BRAIN_RECOVERY_SERVER_ID"] = str(args.recovery_server)
    os.execve(sys.executable, [sys.executable, "-IB", "-c", code, str(script), args.command, str(args.run), *args.flags], env)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, TypeError, subprocess.SubprocessError):
        sys.exit("Could not verify the pinned runtime or original run directory.")
