"""Run under sudo on the installed guest and emit public observations only."""
import json
from pathlib import Path
import platform
import re
import socket
import subprocess
import sys
from typing import Any


def output(*args: str) -> str:
    return subprocess.check_output(args, text=True, stderr=subprocess.DEVNULL, timeout=90).strip()


def observe() -> dict[str, Any]:
    release = platform.freedesktop_os_release()
    device = output("findmnt", "-nro", "MAJ:MIN", "-M", "/")
    if not re.fullmatch(r"[0-9]+:[0-9]+", device):
        sys.exit(1)
    root = json.loads(output("lsblk", "-bsJo", "NAME,TYPE,SERIAL,SIZE", "/dev/block/" + device))
    output("bash", "/opt/brain-setup/scripts/check-storage.sh")
    output("systemctl", "is-active", "--quiet", "brain-ssh.service")
    listeners = output("ss", "-H", "-ltn", "( sport = :22 )")
    return dict(instance=output("curl", "-q", "-fsS", "--noproxy", "*", "--max-time", "5",
                                "http://169.254.169.254/hetzner/v1/metadata/instance-id"),
                dmi=Path("/sys/class/dmi/id/product_serial").read_text().strip(),
                marker=json.loads(Path("/etc/brain-netboot.json").read_text()), root=root["blockdevices"],
                os=release["ID"], version=release["VERSION_ID"], arch=platform.machine(),
                hostname=socket.gethostname(), ip=output("tailscale", "ip", "-4"), storage=True,
                ssh_listeners=[row.split()[3] for row in listeners.splitlines()],
                boot_id=Path("/proc/sys/kernel/random/boot_id").read_text().strip(),
                complete=Path("/opt/brain-setup/.complete").is_file(),
                setup=output("systemctl", "show", "-p", "ActiveState", "--value", "brain-setup.service"))


if __name__ == "__main__":
    print(json.dumps(observe()))
