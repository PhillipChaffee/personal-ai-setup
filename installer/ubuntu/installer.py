"""Live Ubuntu installer. The recovery gate runs in RAM before any storage action."""
from collections.abc import Callable, Iterator
from contextlib import ExitStack, contextmanager
import fcntl
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import resource
import secrets
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import termios
import time
from types import FrameType
from typing import Any, NamedTuple, NoReturn


ASSETS = Path("/run/brain-netboot")
PRIVATE = Path("/run/brain-install-private")
CONFIG = Path("/autoinstall.yaml")
Inventory = tuple[str, int, str, int]
OFFER = b"BRAIN-NETBOOT/1 "
ACK = b"BRAIN-ACCEPTED/1 "
INTERRUPTS = (signal.SIGHUP, signal.SIGTERM)


def install_recovery_tools() -> None:
    """Use the verified live system's signed Ubuntu archive and package indexes."""
    apt = ["apt-get", "-o", "Acquire::AllowInsecureRepositories=false",
           "-o", "APT::Get::AllowUnauthenticated=false", "-o", "Acquire::Retries=3"]
    for args in (["update", "--error-on=any"],
                 ["install", "--no-install-recommends", "-y", "age", "kbd", "python3-qrcode"]):
        subprocess.run([*apt, *args], check=True, stdin=subprocess.DEVNULL)


class Session:
    def __init__(self, run_id: str, server_id: int, disk_serial: str, disk_bytes: int,
                 recipient: str) -> None:
        if not (re.fullmatch("[a-z0-9][a-z0-9-]{0,47}", run_id) and
                type(server_id) is int and server_id > 0 and
                re.fullmatch(r"[0-9A-Za-z_.:-]{1,128}", disk_serial) and
                type(disk_bytes) is int and disk_bytes > 0 and
                re.fullmatch(r"age1[023456789acdefghjklmnpqrstuvwxyz]{58}", recipient)):
            raise SystemExit("Unrecognized guest, disk or recovery recipient.")
        self.inventory = (run_id, server_id, disk_serial, disk_bytes)
        self.passwords = (secrets.token_hex(24), secrets.token_hex(24))
        self.receipt = secrets.token_hex(20)
        public = dict(run_id=run_id, server_id=server_id, disk_serial=disk_serial, disk_bytes=disk_bytes)
        payload = dict(version=1, **public, luks_password=self.passwords[0],
                       admin_password=self.passwords[1], receipt=self.receipt)
        sealed = subprocess.run(["age", "-r", recipient], input=json.dumps(payload, separators=(",", ":")).encode(),
                                capture_output=True, timeout=30)
        if sealed.returncode or not sealed.stdout.startswith(b"age-encryption.org/v1\n"):
            raise SystemExit("Could not encrypt recovery material.")
        binding = hashlib.sha256(json.dumps([*self.inventory, recipient], separators=(",", ":")).encode()).digest()
        self.offer = OFFER + binding + sealed.stdout
        self.ack = ACK + hashlib.sha256(self.offer).hexdigest().encode()

    def accept(self, response: str, inventory: Inventory) -> tuple[str, str]:
        if (not self.receipt or self.inventory != inventory or
                not hmac.compare_digest(self.receipt, response)):
            raise SystemExit("Receipt or live disk mismatch. Installation stopped.")
        self.receipt = ""
        return self.passwords


def qr_rows(message: bytes, columns: int, lines: int) -> list[str]:
    import qrcode
    qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_L, border=4)
    qr.add_data(message, optimize=0)
    matrix = qr.get_matrix()
    width = len(matrix)
    if width >= columns or (width + 1) // 2 > lines:
        raise SystemExit("Recovery QR exceeds the available console.")
    matrix.append([False] * width)
    return ["".join("█▀▄ "[int(top) * 2 + int(bottom)]
                    for top, bottom in zip(matrix[i], matrix[i + 1], strict=True))
            for i in range(0, width, 2)]


def show(fd: int, message: bytes) -> None:
    size = os.get_terminal_size(fd)
    rows = qr_rows(message, size.columns, size.lines)
    # The Ubuntu console's UTF-8 half-blocks draw two modules per 8x16 cell.
    rendered = "\033%G\033[?25l\033[97;40m\033[2J\033[H" + "\r\n".join(rows)
    data = memoryview(rendered.encode())
    while data:
        data = data[os.write(fd, data):]
    termios.tcdrain(fd)


def configure_receipt_input(fd: int) -> None:
    hidden = termios.tcgetattr(fd)
    hidden[3] &= ~(termios.ECHO | termios.ECHONL | termios.ISIG | termios.IEXTEN)
    hidden[3] |= termios.ICANON
    # Reserve a printable, non-hex key for clearing a partially typed receipt.
    hidden[6][termios.VKILL] = b"x"
    termios.tcsetattr(fd, termios.TCSAFLUSH, hidden)


@contextmanager
def defer_interrupts() -> Iterator[None]:
    """Install the cleanup callback before a pending termination can unwind."""
    previous = signal.pthread_sigmask(signal.SIG_BLOCK, INTERRUPTS)
    try:
        yield
    finally:
        signal.pthread_sigmask(signal.SIG_SETMASK, previous)


@contextmanager
def console_font(directory: Path) -> Iterator[None]:
    saved = directory / "original.psf"
    command = ["setfont", "-C", "/dev/tty8"]
    try:
        subprocess.run([*command, "-O", str(saved), "/usr/share/consolefonts/CyrKoi-Fixed16.psf.gz"], check=True)
        yield
    finally:
        if saved.is_file():
            subprocess.run([*command, str(saved)], check=True)


def authorize(run_id: str, server_id: int, disk_serial: str, disk_bytes: int,
              recipient: str, recheck: Callable[[], Inventory]) -> tuple[str, str]:
    """Return the two confidential credentials only to the caller in installer RAM."""
    session = Session(run_id, server_id, disk_serial, disk_bytes, recipient)
    if recheck() != session.inventory:
        raise SystemExit("Disk or instance changed before recovery.")
    active = Path("/sys/class/tty/tty0/active")
    original = active.read_text().strip()
    if not re.fullmatch(r"tty[1-9][0-9]*", original) or original == "tty8":
        raise SystemExit("The dedicated recovery console is unavailable.")
    with ExitStack() as cleanup:
        with defer_interrupts():
            fd = os.open("/dev/tty8", os.O_RDWR | os.O_NOCTTY)
            cleanup.callback(os.close, fd)
        fcntl.ioctl(fd, termios.TIOCEXCL)
        settings = termios.tcgetattr(fd)
        cleanup.callback(termios.tcsetattr, fd, termios.TCSAFLUSH, settings)
        configure_receipt_input(fd)
        with defer_interrupts():
            fcntl.ioctl(fd, 0x5606, 8)  # VT_ACTIVATE
            cleanup.callback(fcntl.ioctl, fd, 0x5606, int(original[3:]))
        fcntl.ioctl(fd, 0x5607, 8)  # VT_WAITACTIVE
        with defer_interrupts():
            fcntl.ioctl(fd, 0x560B)  # VT_LOCKSWITCH
            cleanup.callback(fcntl.ioctl, fd, 0x560C)  # VT_UNLOCKSWITCH
        cleanup.callback(os.write, fd, b"\033[0m\033[2J\033[H\033[?25h")
        if active.read_text().strip() != "tty8":
            raise SystemExit("The recovery console changed.")
        fontdir = cleanup.enter_context(tempfile.TemporaryDirectory(dir="/run"))
        cleanup.enter_context(console_font(Path(fontdir)))
        show(fd, session.offer)
        response = os.read(fd, 128).rstrip(b"\n")
        if not re.fullmatch(b"[0-9a-f]{40}", response):
            raise SystemExit("Unexpected receipt format.")
        os.write(fd, b"\033[2J\033[H")  # Stop advertising readiness while rechecking the disk.
        credentials = session.accept(response.decode("ascii"), recheck())
        show(fd, session.ack)
        time.sleep(12)  # Allow the Mac to observe acceptance before restoring the installer.
        return credentials


def require(condition: object, reason: str) -> None:
    if not condition:
        raise SystemExit(reason)


def output(*args: str) -> str:
    return subprocess.check_output(args, text=True).strip()


def layout_marker(disk: str) -> str:
    table = json.loads(output("sfdisk", "--json", disk))["partitiontable"]
    require(table["label"] == "gpt", "Unrecognized Debian bootstrap partitions.")
    partitions = []
    for part in table["partitions"]:
        slot = re.fullmatch(re.escape(disk) + r"p?([1-9][0-9]*)", part["node"])
        if not slot:
            raise SystemExit("Unrecognized Debian partition node.")
        partitions.append((int(slot[1]), part["start"], part["size"], part["type"].lower(), part["uuid"].lower()))
    return json.dumps([output("lsblk", "-ndo", "SERIAL", disk), int(output("blockdev", "--getsize64", disk)),
                       table["id"].lower(), table["sectorsize"], sorted(partitions)], separators=(",", ":"))


# Debian amd64 genericcloud uses the x86-64 root GUID. Hetzner debian-13
# uses Linux filesystem data for the same ext4 root slot.
DEBIAN: dict[int, set[tuple[str, str | None]]] = {
    1: {("4f68bce3-e8cd-4db1-96e7-fbcaf984b709", "ext4"),
        ("0fc63daf-8483-4772-8e79-3d69d8477de4", "ext4")},
    14: {("21686148-6449-6e6f-744e-656564454649", None)},
    15: {("c12a7328-f81f-11d2-ba4b-00a0c93ec93b", "vfat")},
}


def bootstrap_disk(devices: list[dict[str, Any]], source_uuid: str) -> dict[str, Any]:
    require(len(devices) == 1 and devices[0]["type"] == "disk", "Expected exactly one system disk.")
    disk = devices[0]
    require(re.fullmatch(r"[0-9A-Za-z_.:-]{1,128}", disk["serial"] or "") and disk["size"] > 0,
            "Expected an identifiable system disk.")
    parts = disk.get("children", [])
    require(not any(node["ro"] or any(node["mountpoints"]) for node in [disk, *parts]),
            "System disk is mounted or read-only.")
    require(disk["pttype"] == "gpt" and not disk["fstype"] and len(parts) == len(DEBIAN) and
            {part["partn"] for part in parts} == DEBIAN.keys() and
            all(part["type"] == "part" and not part.get("children") and
                (part["parttype"], part["fstype"]) in DEBIAN[part["partn"]] and
                (part["partn"] != 1 or part["uuid"] == source_uuid) for part in parts),
            "Unrecognized Debian bootstrap partitions.")
    return disk


def live_snap(loop: dict[str, Any]) -> bool:
    path = Path(loop["back-file"])
    match = re.fullmatch(r"/var/lib/snapd/snaps/(snapd|core22|subiquity)_([0-9]+)\.snap", str(path))
    if not match or not loop["ro"] or not loop["back-maj:min"].startswith("0:"):
        return False
    # Overlay file inodes can report an anonymous st_dev distinct from the
    # root mount. Match the kernel's actual backing inode and device.
    entry = path.stat()
    return (stat.S_ISREG(entry.st_mode) and entry.st_ino == int(loop["back-ino"]) and
            f"{os.major(entry.st_dev)}:{os.minor(entry.st_dev)}" == loop["back-maj:min"] and
            output("findmnt", "-nro", "TARGET,FSTYPE", "-T", str(path)).split() == ["/", "overlay"] and
            output("findmnt", "-nro", "SOURCE,FSTYPE", "-M", f"/snap/{match[1]}/{match[2]}").split() ==
            [loop["name"], "squashfs"])


def empty_optical(device: dict[str, Any]) -> bool:
    if device["type"] != "rom" or not (device["ro"] and device["rm"]):
        return False
    fd = os.open(device["path"], os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
    try:
        # CDROM_DRIVE_STATUS(CDSL_CURRENT) must return CDS_NO_DISC, even for
        # virtual empty trays that advertise a nonzero capacity in sysfs.
        return fcntl.ioctl(fd, 0x5326, 0x7fffffff) == 1
    finally:
        os.close(fd)


def physical_devices() -> list[dict[str, Any]]:
    cols = "NAME,PATH,TYPE,SIZE,SERIAL,RO,RM,MOUNTPOINTS,FSTYPE,UUID,PARTTYPE,PTTYPE,MAJ:MIN"
    devices: list[dict[str, Any]] = json.loads(output("lsblk", "-bJo", cols))["blockdevices"]
    loops = {d["path"]: d["maj:min"] for d in devices if d["type"] == "loop"}
    backing = json.loads(output("losetup", "-lJO", "NAME,BACK-MAJ:MIN,BACK-INO,BACK-FILE,RO"))["loopdevices"]
    require(set(loops) == {row["name"] for row in backing} and all(row["ro"] for row in backing),
            "Unknown or writable loop device.")
    ram = {output("findmnt", "-nro", "MAJ:MIN", "-M", "/run/brain-media")}
    pending = [(loops[row["name"]], row["back-maj:min"]) for row in backing if not live_snap(row)]
    while pending:
        ready = {device for device, source in pending if source in ram}
        require(ready, "Installer loop device is not RAM-backed.")
        ram.update(ready)
        pending = [(device, source) for device, source in pending if device not in ready]
    physical = [d for d in devices if d["type"] != "loop" and not empty_optical(d)]
    for disk in physical:
        for part in disk.get("children", []):
            number = Path("/sys/dev/block") / part["maj:min"] / "partition"
            part["partn"] = int(number.read_text()) if number.is_file() else None
    return physical


class Target(NamedTuple):
    inventory: Inventory
    disk: str
    udev_serial: str
    major_minor: str
    diskseq: str


def discover(run_id: str, recipient: str) -> Target:
    source = [arg.removeprefix("brain.source=") for arg in Path("/proc/cmdline").read_text().split() if arg.startswith("brain.source=")]
    require(len(source) == 1 and re.fullmatch("[0-9a-f-]{36}", source[0]), "Missing bootstrap UUID.")
    instance = Path("/var/lib/cloud/data/instance-id").read_text().strip()
    require(re.fullmatch("[1-9][0-9]*", instance) and instance == Path("/sys/class/dmi/id/product_serial").read_text().strip(),
            "Metadata and hardware instance IDs differ.")
    require(recipient == (ASSETS / "recipient").read_text().strip(), "Recovery recipient changed.")
    subprocess.run(["udevadm", "settle"], check=True)
    disk = bootstrap_disk(physical_devices(), source[0])
    root = next(p for p in disk["children"] if p["partn"] == 1)
    require((Path("/dev/disk/by-uuid") / source[0]).resolve(strict=True) == Path(root["path"]),
            "Bootstrap UUID resolved to a different device.")
    for node in [disk, *disk["children"]]:
        actual = set(output("wipefs", "--no-act", "--noheadings", "--output", "TYPE", node["path"]).split())
        expected = {"gpt", "PMBR"} if node is disk else {node["fstype"]} if node["fstype"] else set()
        require(actual == expected, "Unrecognized Debian bootstrap partitions.")
    # Reopen the verified source read-only and check its run/instance/recipient
    # markers, consumed GRUB entry, RAM media and whole-disk exclusive access.
    subprocess.run(["bash", ASSETS / "bootstrap.sh", "source-released", run_id], check=True)
    props = dict(line.split("=", 1) for line in
                 output("udevadm", "info", "-q", "property", "-n", disk["path"]).splitlines())
    serial = props.get("ID_SERIAL", "")
    require(re.fullmatch(r"[0-9A-Za-z_.:-]{1,256}", serial) and
            disk["serial"] in (serial, props.get("ID_SERIAL_SHORT")), "Unrecognized udev disk serial.")
    binding = (run_id, int(instance), disk["serial"], disk["size"])
    return Target(binding, disk["path"], serial, disk["maj:min"], output("blockdev", "--getdiskseq", disk["path"]))


def storage_config(path: str, serial: str, efi: bool) -> dict[str, list[dict[str, Any]]]:
    actions: list[dict[str, Any]] = [
        dict(id="disk", type="disk", match={"path": path, "serial": serial}, ptable="gpt", grub_device=not efi),
        dict(id="firmware", type="partition", device="disk", number=1, size="512M" if efi else "1M",
             flag="boot" if efi else "bios_grub", grub_device=efi),
        dict(id="boot", type="partition", device="disk", number=2, size="1536M"),
        dict(id="data", type="partition", device="disk", number=3, size=-1),
        dict(id="crypt", type="dm_crypt", volume="data", dm_name="brain-crypt", keyfile=str(PRIVATE / "luks")),
        dict(id="vg", type="lvm_volgroup", name="brain-vg", devices=["crypt"]),
        dict(id="root", type="lvm_partition", name="root", volgroup="vg", size=-1),
    ]
    filesystems = [("root", "ext4", "/"), ("boot", "ext4", "/boot")]
    if efi:
        filesystems.append(("firmware", "fat32", "/boot/efi"))
    for volume, fstype, directory in filesystems:
        actions.append(dict(type="format", id=volume + "-fs", volume=volume, fstype=fstype))
        actions.append(dict(type="mount", id=volume + "-mount", device=volume + "-fs", path=directory))
    return {"config": actions}


def cleanup_private() -> None:
    if PRIVATE.exists():
        shutil.rmtree(PRIVATE)


def start_disk_pin(target: Target) -> str:
    # An open gendisk retains the virtio-blk/SCSI disk index even on unplug.
    # Curtin can never reopen a replacement under this hardware device name.
    driver = Path("/sys/dev/block", target.major_minor, "device/driver").resolve(strict=True).name
    require(driver in {"virtio_blk", "sd"} and re.fullmatch(r"/dev/(?:vd|sd)[a-z]+", target.disk),
            "Unqualified system disk driver.")
    (PRIVATE / "disk-pinned").touch(exist_ok=False)
    subprocess.run(["systemd-run", "--unit=brain-install-disk", "--service-type=exec",
                    "--property=StandardInput=file:" + target.disk, "/usr/bin/sleep", "infinity"], check=True)
    pid = output("systemctl", "show", "brain-install-disk.service", "-p", "MainPID", "--value")
    require(re.fullmatch("[1-9][0-9]*", pid), "Could not pin system disk.")
    return f"/proc/{pid}/fd/0"


def partition_disk(target: Target, pinned: str) -> None:
    node = os.stat(pinned)
    require(stat.S_ISBLK(node.st_mode) and
            f"{os.major(node.st_rdev)}:{os.minor(node.st_rdev)}" == target.major_minor and
            output("blockdev", "--getdiskseq", pinned) == target.diskseq, "Approved disk was replaced.")
    subprocess.run(["sfdisk", "--lock=yes", "--delete", pinned], check=True, capture_output=True)
    table = json.loads(output("sfdisk", "--json", pinned))["partitiontable"]
    require(table["label"] == "gpt" and not table.get("partitions"), "Expected an empty approved GPT.")


def prepare(run_id: str) -> None:
    import yaml

    require(output("findmnt", "-nro", "FSTYPE", "-T", "/run") == "tmpfs" and
            len(Path("/proc/swaps").read_text().splitlines()) == 1, "Expected unswapped installer RAM.")
    recipient = (ASSETS / "recipient").read_text().strip()
    stop = ASSETS / "restart-stop.yaml"
    args = Path("/proc/cmdline").read_text().split()
    require([a for a in args if a.startswith("subiquity.autoinstallpath=")] == [f"subiquity.autoinstallpath={stop}"] and
            [a for a in args if a.startswith("subiquity-storage-version=")] == ["subiquity-storage-version=2"],
            "Missing one-shot installer policy.")
    initial = discover(run_id, recipient)

    def recheck() -> Inventory:
        require(discover(run_id, recipient) == initial, "Disk or instance changed.")
        return initial.inventory

    profile = yaml.safe_load(CONFIG.read_text())
    del profile["interactive-sections"], profile["early-commands"]
    profile.update(identity={"username": "brainadmin", "hostname": "ai-brain", "password": "!"},
                   storage=storage_config(initial.disk, initial.udev_serial, Path("/sys/firmware/efi").is_dir()),
                   shutdown="poweroff")
    profile["late-commands"] = json.loads((ASSETS / "late-commands.json").read_bytes())
    profile["late-commands"].append(["install", "-m", "0600", str(ASSETS / "console.sh"),
                                     "/target/opt/brain-setup/scripts/console.sh"])
    profile["late-commands"].append(["/usr/bin/python3", str(ASSETS / "installer.py"), "finish"])
    profile["error-commands"] = [["/usr/bin/python3", str(ASSETS / "installer.py"), "cleanup"]]
    final = CONFIG.with_suffix(".pending")
    with final.open("x") as pending:
        json.dump(profile, pending)
    # A new process selects this higher-priority config before checking its
    # early-command stamp. The running process already selected CONFIG.
    reserved = stop.with_suffix(".pending")
    with reserved.open("x") as blocked:
        json.dump({"version": "Disk approval already consumed", "error-commands": profile["error-commands"]}, blocked)
    os.link(reserved, stop)
    reserved.unlink()
    PRIVATE.mkdir(mode=0o700)
    try:
        install_recovery_tools()
        luks, admin = authorize(*initial.inventory, recipient, recheck)
        verifier = subprocess.run(["openssl", "passwd", "-6", "-stdin"], input=admin.encode() + b"\n",
                                  capture_output=True, check=True).stdout
        require(re.fullmatch(rb"\$6\$[^\s:]+\n", verifier), "Could not prepare administrator.")
        (PRIVATE / "admin").write_bytes(verifier)
        (PRIVATE / "luks").write_bytes(luks.encode())
        (PRIVATE / "binding").write_text(json.dumps(dict(zip(
            ("run_id", "server_id", "disk_serial", "disk_bytes"), initial.inventory, strict=True))))
        pinned = start_disk_pin(initial)
        recheck()
        partition_disk(initial, pinned)
        os.replace(final, CONFIG)
    except BaseException:
        try:
            if (PRIVATE / "disk-pinned").exists():
                subprocess.run(["systemctl", "stop", "brain-install-disk.service"], check=False)
        finally:
            cleanup_private()
        raise


def finish() -> None:
    binding = json.loads((PRIVATE / "binding").read_text())
    device = output("findmnt", "-nro", "MAJ:MIN", "-M", "/target")
    tree = json.loads(output("lsblk", "-bsJo", "NAME,TYPE,SERIAL,SIZE", "/dev/block/" + device))["blockdevices"]
    for kind in ("lvm", "crypt", "part"):
        require(len(tree) == 1 and tree[0]["type"] == kind, "Unexpected installed root ancestry.")
        tree = tree[0]["children"]
    require(len(tree) == 1 and tree[0]["type"] == "disk" and tree[0]["serial"] == binding["disk_serial"] and
            tree[0]["size"] == binding["disk_bytes"], "Installed root is on a different disk.")
    crypttab = [row.split() for row in Path("/target/etc/crypttab").read_text().splitlines()
                if row.strip() and not row.lstrip().startswith("#")]
    require(len(crypttab) == 1 and crypttab[0][2] == "none", "Installed root will not prompt for its key.")
    try:
        configure_target_user(Path("/target/etc/cloud/cloud.cfg.d/99-installer.cfg"))
        subprocess.run(["chroot", "/target", "chpasswd", "--encrypted"],
                       input=b"brainadmin:" + (PRIVATE / "admin").read_bytes(), capture_output=True, check=True)
        with Path("/target/etc/brain-netboot.json").open("x") as marker:
            json.dump(binding, marker)
    finally:
        cleanup_private()


def configure_target_user(path: Path) -> None:
    import yaml

    cfg = yaml.safe_load(path.read_bytes())
    datasource = cfg["datasource"]["None"]
    userdata = yaml.safe_load(datasource["userdata_raw"])
    users = userdata["users"]
    require(len(users) == 1 and users[0]["name"] == "brainadmin" and users[0]["lock_passwd"] is False,
            "Unexpected target cloud-init identity.")
    keys = users[0].get("ssh_authorized_keys", [])
    if keys:
        install_keys = ("import sys; from cloudinit.ssh_util import setup_user_keys; "
                        "setup_user_keys(set(sys.stdin.read().splitlines()), 'brainadmin')")
        subprocess.run(["chroot", "/target", "/usr/bin/python3", "-I", "-c", install_keys],
                       input=("\n".join(keys) + "\n").encode(), check=True)
    userdata["users"] = []  # The account and its authorized keys now exist.
    datasource["userdata_raw"] = "#cloud-config\n" + json.dumps(userdata)
    pending = path.with_suffix(".pending")
    with pending.open("x") as stream:
        json.dump(cfg, stream)
    os.replace(pending, path)


def interrupted(signum: int, frame: FrameType | None) -> NoReturn:
    raise SystemExit("Installer interrupted.")


def handle_interrupts() -> None:
    for sig in INTERRUPTS:
        signal.signal(sig, interrupted)


if __name__ == "__main__":
    handle_interrupts()
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    os.umask(0o077)
    match sys.argv[1:]:
        case ["layout-marker", disk]:
            print(layout_marker(disk))
        case ["prepare", run_id]:
            prepare(run_id)
        case ["finish"]:
            finish()
        case ["cleanup"]:
            cleanup_private()
        case _:
            raise SystemExit("Unknown installer command.")
