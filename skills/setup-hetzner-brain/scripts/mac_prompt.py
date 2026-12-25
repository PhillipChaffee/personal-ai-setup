"""Run one private setup prompt in its own temporary Mac Terminal window."""
import argparse
import ipaddress
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time

OPEN = """
on run argv
    tell application "Terminal"
        set priorIDs to id of every window
        set sessionTab to do script ("exec /bin/bash " & quoted form of (item 1 of argv))
        activate
        set device to tty of sessionTab
        repeat with w in windows
            if (id of w is not in priorIDs) and (tty of selected tab of w is device) then
                set miniaturized of w to false
                set visible of w to true
                set index of w to 1
                return (id of w as text) & " " & device
            end if
        end repeat
    end tell
    return ""
end run
"""

CLOSE = """
on run argv
    set winID to (item 1 of argv) as integer
    set device to item 2 of argv
    tell application "Terminal"
        if not running then return "gone"
        repeat 20 times
            if not (exists window id winID) then return "gone"
            set w to window id winID
            if (count of tabs of w) is not 1 then return "changed"
            set t to selected tab of w
            if tty of t is not device then return "changed"
            if not (busy of t) then
                close w
                return "closed"
            end if
            delay 0.25
        end repeat
    end tell
    return "busy"
end run
"""


def terminal(script: str, *args: str) -> str:
    return subprocess.run(["/usr/bin/osascript", "-", *args], input=script,
                          env={k: v for k, v in os.environ.items() if k not in ("HCLOUD_TOKEN", "HCLOUD_CONTEXT")},
                          capture_output=True, text=True, check=True, timeout=15).stdout.strip()


PRESENT = """
on run argv
    tell application "Terminal"
        if not running then return "gone"
        set winID to (item 1 of argv) as integer
        if not (exists window id winID) then return "gone"
        set w to window id winID
        if (count of tabs of w) is not 1 then return "changed"
        if tty of selected tab of w is not (item 2 of argv) then return "changed"
        return "present"
    end tell
end run
"""


def wait_result(path: Path, window: list[str]) -> str:
    for _ in range(900):
        if path.exists():
            result = path.read_text().strip()
            if result:
                return result
        if terminal(PRESENT, *window) != "present":
            return ""
        time.sleep(1)
    return ""


def launch(command: list[str]) -> None:
    with tempfile.TemporaryDirectory(prefix="brain-prompt-") as folder:
        script = Path(folder) / "prompt"
        status = Path(folder) / "result"
        helper = Path(command[2]).name if len(command) >= 3 and command[0] == sys.executable else ""
        search = "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"
        if helper in ("netboot_recovery.py", "netboot_postboot.py"):
            age = shutil.which("age")
            if not age:
                sys.exit("Install age on the provisioning host before opening recovery.")
            bin_dir = Path(folder) / "bin"
            bin_dir.mkdir(mode=0o700)
            (bin_dir / "age").symlink_to(Path(age).resolve(strict=True))
            search = str(bin_dir) + ":" + search
        if helper in ("mac_ssh.py", "mac_desktop.py") and os.environ.get("SSH_AUTH_SOCK"):
            command = ["env", "SSH_AUTH_SOCK=" + os.environ["SSH_AUTH_SOCK"], *command]
        script.write_text(
            "set +x\nunset HCLOUD_TOKEN HCLOUD_CONTEXT\n"
            f"export PATH={shlex.quote(search)}\n"
            f"if {shlex.join(command)}; then\n"
            f"  echo ok > {shlex.quote(str(status))}\n"
            "else\n"
            f"  echo error > {shlex.quote(str(status))}\n"
            "  read -rp 'Setup stopped. Check the error above, then press Return to finish. ' _\n  exit 1\nfi\n"
        )
        window = terminal(OPEN, str(script)).split()
        if len(window) != 2:
            sys.exit("Check Terminal privately. Unable to identify the new window.")
        print("Private prompt opened in Mac Terminal.", flush=True)
        if wait_result(status, window) != "ok":
            sys.exit("Prompt failed or timed out. Check Terminal before retrying.")
        if terminal(CLOSE, *window) not in ("closed", "gone"):
            print("Prompt succeeded. The window changed or is busy. Close it manually.")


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
    for mode in ("together", "pair", "connect"):
        remote = modes.add_parser(mode)
        remote.add_argument("ip", type=ipaddress.IPv4Address)
        remote.add_argument("pin")
        if mode == "connect":
            remote.add_argument("tls")
            remote.add_argument("--identity-public", type=Path)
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
        launch(["env", "-u", "HCLOUD_TOKEN", "HCLOUD_CONTEXT=" + context,
                sys.executable, "-B", str(scripts / "hetzner.py"), "identity",
                str(args.server), str(args.iso), args.label])
    else:
        if not re.fullmatch(r"SHA256:[A-Za-z0-9+/]{43}", args.pin):
            sys.exit("Expected the console SSH fingerprint.")
        if args.mode == "connect":
            if not re.fullmatch(r"(?:[0-9a-fA-F]{2}:){31}[0-9a-fA-F]{2}", args.tls):
                sys.exit("Expected the Goose TLS fingerprint.")
            selection = ["--identity-public", str(args.identity_public)] if args.identity_public else []
            launch([sys.executable, "-B", str(scripts / "mac_desktop.py"), "pair",
                    str(args.ip), args.tls, args.pin, *selection])
            return
        command = "sudo bash /opt/brain-setup/scripts/first-boot.sh"
        if args.mode == "pair":
            command = ("read -rp 'Owner only. Press Return, then enter your Ubuntu password at sudo. ' && "
                       "sudo cut -d= -f2- /etc/personal-ai/pairing.env && "
                       "read -rp 'Paste the 64 characters above into Goose Desktop > Secret Key. Press Return to close. '")
        launch([sys.executable, "-B", str(scripts / "mac_ssh.py"), "--tty",
                str(args.ip), args.pin, command])


if __name__ == "__main__":
    if sys.platform != "darwin":
        sys.exit("Use the owner's Mac.")
    try:
        main()
    except (OSError, subprocess.SubprocessError):
        sys.exit("Mac Terminal unavailable. Check for an existing prompt before retrying.")
