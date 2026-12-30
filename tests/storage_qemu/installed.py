"""Run inside the installed guest, after authenticated sudo, over the private test port."""

import json
import os
from pathlib import Path
import re
import resource
import signal
import stat
import subprocess
import tempfile
import time


def check(ok):
    if not ok:
        raise RuntimeError("Installed guest assertion failed")


def output(*args):
    return subprocess.check_output(args, stderr=subprocess.DEVNULL)


def checked_crypttab(path):
    entries = [
        row.split() for row in path.read_text().splitlines() if row.strip() and not row.startswith("#")
    ]
    check(len(entries) == 1 and entries[0][2] == "none")


def verify_tree(root, finder, initramfs=False):
    def raise_error(error):
        raise error

    count = 0
    for parent, dirs, files in os.walk(root, onerror=raise_error):
        for name in dirs + files:
            path = Path(parent, name)
            finder.check(os.fsencode(path))
            if path.is_symlink():
                finder.check(os.fsencode(os.readlink(path)))
                continue
            if not stat.S_ISREG(path.stat().st_mode):
                continue
            check(
                name not in ("crypto_keyfile.bin", "cryptsetup.key", "luks.key")
                and "/cryptroot/keyfiles/" not in str(path)
                and "/etc/cryptsetup-keys.d/" not in str(path)
            )
            count += 1
            if initramfs and name == "crypttab":
                checked_crypttab(path)
            if path == Path("/etc/shadow"):
                rows = path.read_bytes().splitlines()
                check(sum(row.startswith(b"brainadmin:") for row in rows) == 1)
                for row in rows:
                    fields = row.split(b":")
                    if fields[0] == b"brainadmin":
                        fields[1] = b""
                    finder.check(b":".join(fields))
            elif path.stat().st_size <= 8 * 1024 * 1024 and str(path).startswith(
                ("/var/log/", "/var/lib/cloud/", "/etc/cloud/")
            ):
                finder.structured(path.read_bytes())
            else:
                with path.open("rb") as stream:
                    finder.stream(stream)
            if path.suffix == ".journal":
                verify_command(finder, "journalctl", "--file", path, "--no-pager", "--all", "-o", "export")
            elif str(path).startswith("/var/log/") and path.suffix in (".gz", ".xz", ".bz2", ".zst"):
                decoder = {".gz": "gzip", ".xz": "xz", ".bz2": "bzip2", ".zst": "zstd"}[path.suffix]
                verify_command(finder, decoder, "-dc", "--", path)

    return count


def verify_command(finder, *cmd):
    with subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as process:
        finder.stream(process.stdout)
        check(process.wait() == 0)


def rejected():
    """Read only fixed live evidence from an unswapped guest; no values enter command arguments."""
    from scan import Finder

    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    check(len(Path("/proc/swaps").read_text().splitlines()) == 1)
    check(output("findmnt", "-nro", "FSTYPE", "-T", "/run").strip() == b"tmpfs")
    with open("/dev/virtio-ports/brain.qa", "r+b", buffering=0) as port:
        check(port.readline(16) == b"SCAN\n")
        port.write(b"READY\n")
        signal.alarm(600)
        try:
            values = json.loads(port.readline(2048))
            check(set(values) == {"admin_password", "luks_password", "receipt", "old_receipt"})
            finder = Finder(values)
            check(Path("/var/log/installer").is_dir() and Path("/var/lib/cloud").is_dir())
            count = sum(
                verify_tree(root, finder)
                for root in ("/var/log", "/etc/cloud", "/var/lib/cloud", "/run/cloud-init", "/var/crash")
                if Path(root).is_dir()
            )
            verify_command(finder, "journalctl", "-b", "--no-pager", "--all", "-o", "export")
            for crash in Path("/var/crash").glob("*.crash"):
                with tempfile.TemporaryDirectory(dir="/run") as temp:
                    output("mount", "-t", "tmpfs", "-o", "size=512M,noswap,mode=0700", "tmpfs", temp)
                    try:
                        unpacked = Path(temp, "expanded")
                        output("apport-unpack", crash, unpacked)
                        count += verify_tree(unpacked, finder)
                    finally:
                        output("umount", temp)
            check(count > 0)
            port.write(json.dumps({"files": count, "journal": True}).encode() + b"\n")
        except Exception:
            port.write(b'{"failed":true}\n')
        finally:
            signal.alarm(0)


def installed(port):
    from_scan = json.loads(port.readline())
    scanner = {}
    exec(compile(bytes.fromhex(from_scan["scanner"]), "scan.py", "exec"), scanner)
    check(os.geteuid() == 0 and os.environ.get("SUDO_USER") == "brainadmin")
    cgroup = Path("/proc/self/cgroup").read_text().strip().split("::")[-1].lstrip("/")
    check((Path("/sys/fs/cgroup") / cgroup / "memory.swap.max").read_text().strip() == "0")
    check("boot=casper" not in Path("/proc/cmdline").read_text() and not Path("/cdrom/casper").exists())
    dev = "/dev/block/" + output("findmnt", "-nro", "MAJ:MIN", "/").decode().strip()
    check(output("lsblk", "-snro", "TYPE", dev).split() == [b"lvm", b"crypt", b"part", b"disk"])
    binding = from_scan["binding"]
    check(json.loads(Path("/etc/brain-netboot.json").read_text()) == binding)
    check(Path("/sys/class/dmi/id/product_serial").read_text().strip() == str(binding["server_id"]))
    nodes = json.loads(output("lsblk", "-bsJ", "-o", "NAME,TYPE,SERIAL,SIZE", dev))["blockdevices"]
    for kind in ("lvm", "crypt", "part"):
        check(len(nodes) == 1 and nodes[0]["type"] == kind)
        nodes = nodes[0]["children"]
    check(
        len(nodes) == 1
        and nodes[0]["type"] == "disk"
        and nodes[0]["serial"] == binding["disk_serial"]
        and nodes[0]["size"] == binding["disk_bytes"]
    )
    import yaml

    disk_path = "/dev/" + nodes[0]["name"]
    props = dict(
        row.split("=", 1)
        for row in output("udevadm", "info", "-q", "property", "-n", disk_path).decode().splitlines()
    )
    saved = Path("/var/log/installer/curtin-install/subiquity-partitioning.conf")
    storage = yaml.safe_load(saved.read_bytes())["storage"]
    check(storage["version"] == 2)
    physical = [a for a in storage["config"] if a["type"] in ("disk", "partition")]
    disks = [a for a in physical if a["type"] == "disk"]
    check(len(disks) == 1 and disks[0]["path"] == disk_path and disks[0]["serial"] == props["ID_SERIAL"])
    check(all(a.get("wipe") in (None, False, "", "false", "no", "off", "0") for a in physical))
    release = Path("/etc/os-release").read_text().splitlines()
    check("ID=ubuntu" in release and 'VERSION_ID="24.04"' in release)
    check(b"sudo" in output("id", "-nG", "brainadmin").split())
    expected_key = from_scan["ssh_key"]
    check(len(expected_key) == 2 and expected_key[0] == "ssh-ed25519")
    keys = Path("/home/brainadmin/.ssh/authorized_keys").read_text().splitlines()
    check(
        [line.split()[:2] for line in keys if line.strip() and not line.lstrip().startswith("#")]
        == [expected_key]
    )
    check(output("systemctl", "is-enabled", "brain-setup.service").strip() == b"enabled")
    check(Path("/opt/brain-setup/scripts/first-boot.sh").is_file())
    output("bash", "/opt/brain-setup/scripts/check-storage.sh")
    checked_crypttab(Path("/etc/crypttab"))
    verifier = output("getent", "shadow", "brainadmin").split(b":")[1].decode()
    check(re.fullmatch(r"\$(?:6|y)\$[A-Za-z0-9$./=]+", verifier))
    finder = scanner["Finder"](from_scan["needles"] | {"verifier": verifier})
    for name in (
        "/var/log/installer",
        "/var/lib/cloud",
        "/etc",
        "/var/log",
        "/var/backups",
        "/var/crash",
        "/boot",
        "/opt",
    ):
        if name in ("/var/log/installer", "/var/lib/cloud"):
            check(Path(name).is_dir())
        elif Path(name).is_dir():
            verify_tree(name, finder)
    verify_tree("/var/lib/cloud", finder)
    verify_command(finder, "journalctl", "--no-pager", "--all", "-o", "export")
    kernels = list(Path("/boot").glob("initrd.img-*"))
    check(kernels)
    for kernel in kernels:
        with tempfile.TemporaryDirectory(dir="/run") as tmp:
            output("mount", "-t", "tmpfs", "-o", "size=1G,noswap,mode=0700", "tmpfs", tmp)
            try:
                image = Path(tmp, "image")
                output("unmkinitramfs", kernel, image)
                check(any(image.rglob("crypttab")))
                verify_tree(image, finder, initramfs=True)
            finally:
                output("umount", tmp)
    for _ in range(150):
        if (
            int(
                output(
                    "systemctl",
                    "show",
                    "brain-setup.service",
                    "-p",
                    "ExecMainStartTimestampMonotonic",
                    "--value",
                )
                or "0"
            )
            > 0
        ):
            break
        time.sleep(2)
    else:
        raise RuntimeError("First boot service did not execute")
    report = dict(
        boot=Path("/proc/sys/kernel/random/boot_id").read_text().strip(),
        root=output("findmnt", "-nro", "UUID", "/").decode().strip(),
        verifier=verifier,
    )
    port.write(json.dumps(report).encode() + b"\n")
    subprocess.run(["systemctl", "poweroff", "--no-block"], check=True)


if "p" in globals():
    port = globals()["p"]
    try:
        installed(port)
    except Exception as failure:
        import traceback

        frames = traceback.extract_tb(failure.__traceback__)
        site = next(f for f in reversed(frames)
                    if f.filename in ("installed.py", "scan.py") and f.name not in ("check", "output"))
        port.write(json.dumps({"failed_file": site.filename, "failed_line": site.lineno}).encode() + b"\n")
