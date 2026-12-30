"""Run one private owner prompt in the existing foreground terminal."""
import argparse
from collections.abc import Iterator
from contextlib import contextmanager, nullcontext
import getpass
import ipaddress
import os
from pathlib import Path
import re
import subprocess
import sys
import warnings


def require_owner_tty() -> None:
    try:
        streams = (sys.stdin, sys.stdout, sys.stderr)
        if all(stream is not None and stream.isatty() for stream in streams):
            devices = {os.ttyname(stream.fileno()) for stream in streams}
            if len(devices) == 1 and os.tcgetpgrp(sys.stdin.fileno()) == os.getpgrp():
                return
    except (OSError, ValueError):
        pass
    sys.exit("Run this step in the owner's private foreground terminal without redirection.")


@contextmanager
def private_screen() -> Iterator[None]:
    """Keep a one-time display off the owner's main terminal scrollback."""
    require_owner_tty()
    print("\x1b[?1049h", end="", flush=True)
    try:
        yield
    except (EOFError, KeyboardInterrupt):
        raise SystemExit("Private display interrupted.") from None
    finally:
        print("\x1b[2J\x1b[?1049l", end="", flush=True)


def hidden_input(prompt: str) -> str:
    require_owner_tty()
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", getpass.GetPassWarning)
            return getpass.getpass(prompt)
    except (getpass.GetPassWarning, EOFError, KeyboardInterrupt, OSError, UnicodeError):
        raise SystemExit("Private entry cancelled or unavailable.") from None


def launch(command: list[str]) -> None:
    require_owner_tty()
    env = {key: os.environ[key] for key in ("PATH", "HOME", "LANG") if key in os.environ}
    helper = Path(command[2]).name
    if helper == "mac_ssh.py" and os.environ.get("SSH_AUTH_SOCK"):
        env["SSH_AUTH_SOCK"] = os.environ["SSH_AUTH_SOCK"]
    if helper == "hetzner.py":
        env["HCLOUD_CONTEXT"] = os.environ["HCLOUD_CONTEXT"]
    subprocess.run(command, env=env, check=True)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="mode", required=True)
    identity = modes.add_parser("identity")
    identity.add_argument("server", type=int)
    identity.add_argument("iso", type=int)
    identity.add_argument("label")
    recovery = modes.add_parser("recover-netboot")
    recovery.add_argument("run", type=Path)
    recovery.add_argument("server", type=int)
    for mode in ("together", "pair"):
        remote = modes.add_parser(mode)
        remote.add_argument("ip", type=ipaddress.IPv4Address)
        remote.add_argument("pin")
    args = parser.parse_args(argv)
    scripts = Path(__file__).resolve().parent
    if args.mode == "recover-netboot":
        os.execv(sys.executable, [sys.executable, "-IB", str(scripts / "netboot_runtime.py"),
                                 "--recovery-server", str(args.server), "resume", str(args.run), "--step", "recover"])
    elif args.mode == "identity":
        context = os.getenv("HCLOUD_CONTEXT", "")
        if (os.getenv("HCLOUD_TOKEN") or not re.fullmatch("[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}", context)
                or not re.fullmatch("[0-9a-f]{16}", args.label)):
            sys.exit("Use a named hcloud context and the original installation label.")
        launch([sys.executable, "-B", str(scripts / "hetzner.py"), "identity",
                str(args.server), str(args.iso), args.label])
    else:
        if not re.fullmatch(r"SHA256:[A-Za-z0-9+/]{43}", args.pin):
            sys.exit("Expected the console SSH fingerprint.")
        command = "sudo bash /opt/brain-setup/scripts/first-boot.sh"
        if args.mode == "pair":
            command = ("read -rp 'Owner only. Press Return, then enter your Ubuntu password at sudo. ' && "
                       "sudo cut -d= -f2- /etc/personal-ai/pairing.env && "
                       "read -rp 'Save the 64 characters above privately. Press Return to finish. '")
        with private_screen() if args.mode == "pair" else nullcontext():
            launch([sys.executable, "-B", str(scripts / "mac_ssh.py"), "--tty",
                    str(args.ip), args.pin, command])


if __name__ == "__main__":
    if sys.platform != "darwin":
        sys.exit("Use the owner's Mac.")
    try:
        main()
    except (OSError, subprocess.SubprocessError):
        sys.exit("Private prompt failed. Check the current step before retrying.")
