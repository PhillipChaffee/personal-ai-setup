"""Generate public Ubuntu Autoinstall data for hcloud or an immutable NoCloud release."""
import argparse
import base64
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ARCHIVE_SHA = "7b14bee06385eed5031772131d3c8407f29bc83dea465d43beed980e25b29482"


def digest(data):
    return hashlib.sha256(data).hexdigest()


def release():
    # No template variables from the environment or unreviewed checkout files.
    archive = (HERE.parent / "assets/brain-v1.tar.gz").read_bytes()
    if digest(archive) != ARCHIVE_SHA:
        sys.exit("Brain archive checksum mismatch. Replace the skill with a trusted release.")
    script = (HERE / "stage.sh").read_text().replace("@@SHA@@", ARCHIVE_SHA)
    for key, data in {
        "ARCHIVE": archive,
        "BOOT": (HERE / "first-boot.sh").read_bytes(),
        "UNIT": (HERE.parent / "assets/brain-setup.service").read_bytes(),
    }.items():
        script = script.replace(f"@@{key}@@", base64.b64encode(data).decode("ascii"))

    # JSON is valid YAML. Leave disk selection, LUKS and the administrator
    # interactive. Never provide an automatic disk layout or login secret.
    profile = {
        "version": 1,
        "interactive-sections": ["storage", "identity"],
        "ssh": {"install-server": False, "allow-pw": False},
        "late-commands": [["bash", "-c", script, "brain-v2", "--installer"]],
    }
    config = "#cloud-config\n" + json.dumps({"autoinstall": profile}) + "\n"
    if len(config.encode()) > 32768:
        sys.exit("Ubuntu profile exceeds 32 KiB. Stop before creating the server.")
    files = {
        "user-data": config.encode(),
        "meta-data": b"instance-id: ai-brain-v2\n",
        "brain-v2.sh": script.encode(),
    }
    files["SHA256SUMS"] = "".join(f"{digest(data)}  {name}\n" for name, data in files.items()).encode()
    return files


def verify(url, files):
    # This value goes on a public boot command line. Exclude credentials,
    # query strings, whitespace and GRUB metacharacters.
    if not re.fullmatch(r"https://[a-zA-Z0-9][a-zA-Z0-9.-]*/(?:[a-zA-Z0-9._-]+/)*", url):
        sys.exit("Use an immutable public HTTPS directory ending in a slash.")
    for name in ("user-data", "meta-data", "brain-v2.sh"):
        result = subprocess.run(["curl", "-q", "-fsL", "--proto", "=https", "--proto-redir",
                                 "=https", "--max-time", "30", "--max-filesize", "65536",
                                 url + name], capture_output=True, check=False)
        if result.returncode or result.stdout != files[name]:
            sys.exit(f"Cannot verify {name}. Do not boot this release.")
    print("All three public files matched the installed skill.")
    print(f"GRUB argument for a confirmed fresh installer only: ds=nocloud-net\\;s={url}")
    print(f"Encrypted Ubuntu fallback SHA-256: {digest(files['brain-v2.sh'])}")


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    commands = cli.add_subparsers(dest="action", required=True)
    commands.add_parser("export").add_argument("directory", type=Path)
    commands.add_parser("verify").add_argument("url")
    args = cli.parse_args()
    files = release()
    if args.action == "verify":
        verify(args.url, files)
    else:
        args.directory.mkdir(mode=0o700)
        for name, data in files.items():
            (args.directory / name).write_bytes(data)
        print(files["SHA256SUMS"].decode(), end="")


if __name__ == "__main__":
    try:
        main()
    except OSError as error:
        sys.exit(f"Installer files unavailable: {error.strerror}. Use a new export directory.")
