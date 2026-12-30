"""Render one public cloud-init seed for the Debian bootstrap and live installer."""
import argparse
import base64
import io
import json
from pathlib import Path
import re
import shlex
import tarfile


ASSETS = Path(__file__).resolve().parent
GUEST = "/run/brain-netboot"


def archive(files: dict[str, bytes]) -> bytes:
    stream = io.BytesIO()
    with tarfile.open(fileobj=stream, mode="w:xz", format=tarfile.USTAR_FORMAT) as bundle:
        for name, data in sorted(files.items()):
            entry = tarfile.TarInfo(name)
            entry.mode = 0o700 if name.endswith(".sh") else 0o600
            entry.size = len(data)
            bundle.addfile(entry, io.BytesIO(data))
    return stream.getvalue()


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
    files = {name: (ASSETS / name).read_bytes() for name in
             ("installer.py", "bootstrap.sh", "console.sh", "ram-iso.sh", "ubuntu-cdimage-2012.gpg")}
    files["late-commands.json"] = json.dumps(base["late-commands"], separators=(",", ":")).encode()
    files["release"] = release_sh.encode()
    files["recipient"] = (recipient + "\n").encode()
    bundle = {"path": f"{GUEST}/assets.tar.xz", "permissions": "0600", "encoding": "b64",
              "content": base64.b64encode(archive(files)).decode()}
    unpack = ["tar", "-xJf", bundle["path"], "-C", GUEST]
    boot = f"{GUEST}/bootstrap.sh"
    dispatch = ('. /etc/os-release\n'
                'if [ "$ID" = debian ] && [ "$VERSION_CODENAME" = trixie ]; then\n'
                f'    {shlex.join(unpack)}\n    exec bash {boot} stage "$1"\nfi')
    live = {"version": 1, "refresh-installer": {"update": False}, "interactive-sections": ["*"],
            "ssh": base["ssh"],
            "early-commands": [unpack, ["bash", boot, "source-released", run_id],
                               ["/usr/bin/python3", f"{GUEST}/installer.py", "prepare", run_id]],
            "error-commands": [["/usr/bin/python3", f"{GUEST}/installer.py", "cleanup"]]}
    if "apt" in base:
        live["apt"] = base["apt"]
    seed = {"write_files": [bundle], "runcmd": [["sh", "-ec", dispatch, "brain-netboot", run_id]], "autoinstall": live}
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
