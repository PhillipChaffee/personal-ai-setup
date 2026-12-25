"""Render one public cloud-init seed for the Debian bootstrap and live installer."""
import argparse
import base64
import gzip
import json
from pathlib import Path
import re
import shlex


ASSETS = Path(__file__).resolve().parent
GUEST = "/run/brain-netboot"


def asset(name: str, data: bytes, permissions: str) -> dict[str, str]:
    return {"path": f"{GUEST}/{name}", "owner": "root:root", "permissions": permissions,
            "encoding": "gz+b64", "content": base64.b64encode(gzip.compress(data, mtime=0)).decode()}


def render(base_profile: Path, run_id: str, recipient: str) -> bytes:
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,47}", run_id):
        raise ValueError("Invalid run ID.")
    if not re.fullmatch(r"age1[023456789acdefghjklmnpqrstuvwxyz]{58}", recipient):
        raise ValueError("Expected a public age recipient.")
    if base_profile.stat().st_size > 32768:
        raise ValueError("Base profile exceeds 32768 bytes.")
    header, raw = base_profile.read_text().split("\n", 1)
    if header != "#cloud-config":
        raise ValueError("Expected the exported public base profile.")
    base = json.loads(raw)["autoinstall"]
    release = json.loads((ASSETS / "release.json").read_text())
    variables = {"base_url": release["base_url"], "filename": release["filename"],
                 "digest": release["iso_sha256"], "bytes": release["iso_bytes"], "signer": release["signer"]}
    release_sh = "".join(f"{key}={shlex.quote(str(value))}\n" for key, value in variables.items())
    files = [asset(name, (ASSETS / name).read_bytes(), mode) for name, mode in
             (("installer.py", "0600"), ("bootstrap.sh", "0700"), ("ram-iso.sh", "0700"), ("ubuntu-cdimage-2012.gpg", "0600"))]
    files.append(asset("late-commands.json", json.dumps(base["late-commands"], separators=(",", ":")).encode(), "0600"))
    files.append(asset("release", release_sh.encode(), "0600"))
    files.append(asset("recipient", (recipient + "\n").encode(), "0600"))
    boot = f"{GUEST}/bootstrap.sh"
    dispatch = ('. /etc/os-release\n'
                'if [ "$ID" = debian ] && [ "$VERSION_CODENAME" = trixie ]; then\n'
                f'    exec bash {boot} stage "$1"\nfi')
    live = {"version": 1, "refresh-installer": {"update": False}, "interactive-sections": ["*"],
            "ssh": base["ssh"],
            "early-commands": [["bash", boot, "source-released", run_id], ["/usr/bin/python3", f"{GUEST}/installer.py", "prepare", run_id]]}
    if "apt" in base:
        live["apt"] = base["apt"]
    seed = {"write_files": files, "runcmd": [["sh", "-ec", dispatch, "brain-netboot", run_id]], "autoinstall": live}
    public = ("#cloud-config\n" + json.dumps(seed, separators=(",", ":")) + "\n").encode()
    if len(public) > 32768:
        raise ValueError(f"Seed exceeds 32768 bytes ({len(public)}).")
    return public


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-profile", required=True, type=Path)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--recipient", required=True)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    try:
        public = render(args.base_profile, args.run_id, args.recipient)
    except (ValueError, KeyError) as exc:
        parser.exit(1, f"{exc}\n")
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "user-data").write_bytes(public)


if __name__ == "__main__":
    main()
