"""Test a service restart after the first confirmed write inside the disposable live guest."""

import ctypes
import hashlib
import json
import os
from pathlib import Path
import re
import select
import subprocess
import time

UNIT = "snap.subiquity.subiquity-server.service"
PROFILE = Path("/autoinstall.yaml")
STOP = Path("/run/brain-netboot/restart-stop.yaml")
LOGS = Path("/var/log/installer")
DISK = Path("/dev/vda")


def ensure(ok):
    if not ok:
        raise RuntimeError("Restart fixture checkpoint failed")


def output(*argv):
    return subprocess.check_output(argv, stderr=subprocess.DEVNULL)


def wait_until(predicate, seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        seen = predicate()
        if seen:
            return seen
        time.sleep(0.2)
    raise RuntimeError("Restart fixture checkpoint timed out")


def published():
    # Watch for the production atomic rename. Other events on / never trigger the stop.
    lib = ctypes.CDLL(None, use_errno=True)
    fd = lib.inotify_init1(os.O_CLOEXEC | os.O_NONBLOCK)
    ensure(fd >= 0)
    try:
        ensure(lib.inotify_add_watch(fd, b"/", 0x80) >= 0)
        deadline = time.monotonic() + 3600
        while time.monotonic() < deadline:
            if not select.select([fd], [], [], 2)[0]:
                continue
            data = os.read(fd, 65536)
            if b"autoinstall.yaml\0" not in data:
                continue
            try:
                profile = json.loads(PROFILE.read_bytes())
            except (ValueError, FileNotFoundError):
                continue
            if any(
                action.get("type") == "dm_crypt" for action in profile.get("storage", {}).get("config", [])
            ):
                return
        raise RuntimeError("Approved storage profile was never published")
    finally:
        os.close(fd)


def disk_digest():
    os.sync()
    digest = hashlib.sha256()
    with DISK.open("rb", buffering=0) as stream:
        while chunk := stream.read(4 * 1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def log_files():
    return sorted(LOGS.glob("subiquity-server-debug.log*"))


def additions(previous):
    after = []
    for file in log_files():
        if file.suffix in (".gz", ".xz", ".bz2"):
            continue
        st = file.stat()
        offset = previous.get((st.st_dev, st.st_ino), 0)
        with file.open("rb") as stream:
            if offset <= st.st_size:
                stream.seek(offset)
            after.append(stream.read())
    return b"\n".join(after)


def main(evidence):
    expected = re.search(r"\bbrain.source=([0-9a-f-]{36})\b", Path("/proc/cmdline").read_text())
    ensure(
        expected
        and re.fullmatch(r"QA-[a-f0-9]{12}", output("lsblk", "-dno", "SERIAL", DISK).decode().strip())
    )
    published()
    # Do not exercise a legacy profile lacking the independent production stop source.
    ensure(STOP.is_file() and b"Disk approval already consumed" in STOP.read_bytes())
    first = output("systemctl", "show", "-p", "InvocationID", "--value", UNIT).decode().strip()
    ensure(re.fullmatch("[0-9a-f]{32}", first))
    output("systemctl", "stop", UNIT)
    ensure(subprocess.run(["systemctl", "is-active", "--quiet", UNIT]).returncode != 0)
    # Check the actual persistent loss of the Debian root, independently of cached udev links.
    signature = subprocess.run(["blkid", "-p", "-s", "UUID", "-o", "value", "/dev/vda1"], capture_output=True)
    table = json.loads(output("sfdisk", "--json", DISK))["partitiontable"]["partitions"]
    lost_partition = all(part["node"] != "/dev/vda1" for part in table)
    ensure(lost_partition or signature.returncode != 0 or signature.stdout.strip() != expected[1].encode())
    before = disk_digest()
    previous = {(s.st_dev, s.st_ino): s.st_size for p in log_files() for s in [p.stat()]}
    cursor = (
        output("journalctl", "-b", "-n1", "--show-cursor", "--no-pager", "-o", "cat")
        .split(b"-- cursor: ")[-1]
        .strip()
    )
    ensure(cursor and b"\n" not in cursor)
    subprocess.run(["systemctl", "start", "--no-block", UNIT], check=True)

    def invocation():
        value = output("systemctl", "show", "-p", "InvocationID", "--value", UNIT).decode().strip()
        return value if value != first and re.fullmatch("[0-9a-f]{32}", value) else None

    second = wait_until(invocation, 60)

    def refused():
        latest = additions(previous)
        journal = output(
            "journalctl",
            "-b",
            "--after-cursor",
            cursor,
            "_SYSTEMD_INVOCATION_ID=" + second,
            "--no-pager",
            "-o",
            "cat",
        )
        combined = latest + b"\n" + journal
        ensure(
            not any(
                token in combined
                for token in (b"start: subiquity/Early/run", b"start: subiquity/Install/curtin_install")
            )
        )
        return (
            b"AutoinstallValidationError" in combined or b"core_validation: FAIL" in combined
        ) and PROFILE.read_bytes() == STOP.read_bytes()

    wait_until(refused, 180)
    after = disk_digest()
    ensure(before == after and refused())
    # Record public invocation IDs and checksums of the disposable disk.
    print(
        "QA restart " + json.dumps(dict(first=first, second=second, before=before, after=after)),
        file=evidence,
    )
