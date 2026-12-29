"""Finish setup under sudo and flock on the boot just verified by the owner."""
import json
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path("/opt/brain-setup")
PROVIDER = Path("/etc/personal-ai/provider.env")
BOOT = Path("/proc/sys/kernel/random/boot_id")
MARKER = Path("/etc/brain-netboot.json")
COMPETING = (r"^(([^ ]*/)?(bash|sh) +)?([^ ]*/)?(first-boot|setup-brain)[.]sh( |$)"
             r"|^([^ ]*/)?tailscale +(up|login)( |$)")


def main() -> None:
    # sudo -kS must already have consumed exactly the first line. Reject a
    # leftover password, extra data or truncation before starting any script.
    frame = re.fullmatch(rb"TOGETHER_API_KEY=([A-Za-z0-9._=-]*)\n", sys.stdin.buffer.read())
    if not frame:
        sys.exit(1)
    boot, marker = sys.argv[1:]
    expected = json.loads(marker)
    observed = json.loads(MARKER.read_bytes())
    complete = ROOT / ".complete"
    if (BOOT.read_text().strip() != boot or observed != expected
            or any(type(observed[k]) is not type(v) for k, v in expected.items())
            or complete.exists() or complete.is_symlink() or PROVIDER.is_symlink()
            or PROVIDER.exists() and not PROVIDER.is_file()):
        sys.exit(1)
    state = subprocess.run(["systemctl", "show", "-p", "ActiveState", "--value", "brain-setup.service"],
                           stdout=subprocess.PIPE, text=True)
    if state.returncode or state.stdout.strip() not in ("inactive", "failed"):
        sys.exit(1)
    if subprocess.run(["pgrep", "-f", COMPETING]).returncode != 1:
        sys.exit(1)
    line = b""
    if not PROVIDER.is_file():
        if not frame[1]:
            sys.exit(78)
        line = frame[1] + b"\n"
    scripts = ROOT / "scripts"
    # The shipped script reads a missing key as data and checks authenticated ACP.
    subprocess.run(["bash", scripts / "setup-brain.sh"], input=line, check=True)
    for service in ("brain-ssh.service", "goose-serve.service"):
        subprocess.run(["systemctl", "is-active", "--quiet", service], check=True)
    subprocess.run(["bash", scripts / "check-together.sh", "--check-config"], check=True)
    complete.touch(mode=0o600, exist_ok=False)


if __name__ == "__main__":
    main()
