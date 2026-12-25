"""Pin a console-verified Tailscale host key for this OpenSSH invocation."""
import argparse
import base64
import hashlib
import ipaddress
from pathlib import Path
import subprocess
import sys
import tempfile


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tty", action="store_true", help="Request a terminal for private owner prompts")
    parser.add_argument("--identity-public", type=Path, help="select this public key's signer from the owner's SSH agent")
    parser.add_argument("address", type=ipaddress.IPv4Address)
    parser.add_argument("fingerprint", help="SHA256:... from the private Ubuntu console")
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    identity = []
    if args.identity_public:
        if not args.identity_public.is_absolute() or args.identity_public.suffix != ".pub" or not args.identity_public.is_file():
            sys.exit("Select the absolute path of the approved SSH public key.")
        identity = ["-o", "IdentitiesOnly=yes", "-i", str(args.identity_public)]
    if args.address not in ipaddress.ip_network("100.64.0.0/10"):
        sys.exit("Expected the verified tailnet IPv4 address.")
    ip = str(args.address)
    scan = subprocess.run(["ssh-keyscan", "-T", "8", "-t", "ed25519", ip],
                          capture_output=True, timeout=12, check=True, text=True)
    # Some OpenSSH builds include a server banner comment on stdout.
    record, = (line for line in scan.stdout.splitlines() if line.strip() and not line.startswith("#"))
    host, kind, key = record.split()
    digest = hashlib.sha256(base64.b64decode(key, validate=True)).digest()
    pin = "SHA256:" + base64.b64encode(digest).decode().rstrip("=")
    if (host, kind, pin) != (ip, "ssh-ed25519", args.fingerprint):
        sys.exit("SSH host key mismatch. Stop and check the console.")
    with tempfile.TemporaryDirectory() as work:
        known = Path(work) / "known_hosts"
        known.write_text(f"{ip} ssh-ed25519 {key}\n")
        result = subprocess.run([
            "ssh", "-F", "/dev/null", "-o", "StrictHostKeyChecking=yes",
            "-o", "GlobalKnownHostsFile=/dev/null", "-o", f"UserKnownHostsFile={known}",
            "-o", "HostKeyAlgorithms=ssh-ed25519", "-o", "ForwardAgent=no",
            "-o", "BatchMode=yes", "-o", "PreferredAuthentications=publickey",
            "-o", "ConnectTimeout=10", *identity, *(["-t"] if args.tty else []),
            f"brainadmin@{ip}", *(args.command or ["hostname"]),
        ], check=False)
        sys.exit(result.returncode)


if __name__ == "__main__":
    try:
        main()
    except (OSError, subprocess.SubprocessError, ValueError):
        sys.exit("Unable to verify the SSH endpoint. Check the server and tailnet.")
