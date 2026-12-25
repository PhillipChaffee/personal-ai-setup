"""Live Ubuntu installer. The recovery gate runs in RAM before any storage action."""
from collections.abc import Callable
from contextlib import ExitStack
import fcntl
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import termios
import time


Inventory = tuple[str, int, str, int]
OFFER = b"BRAIN-NETBOOT/1 "
ACK = b"BRAIN-ACCEPTED/1 "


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
        fd = os.open("/dev/tty8", os.O_RDWR | os.O_NOCTTY)
        cleanup.callback(os.close, fd)
        fcntl.ioctl(fd, termios.TIOCEXCL)
        settings = termios.tcgetattr(fd)
        cleanup.callback(termios.tcsetattr, fd, termios.TCSAFLUSH, settings)
        configure_receipt_input(fd)
        fcntl.ioctl(fd, 0x5606, 8)  # VT_ACTIVATE
        cleanup.callback(fcntl.ioctl, fd, 0x5606, int(original[3:]))
        fcntl.ioctl(fd, 0x5607, 8)  # VT_WAITACTIVE
        fcntl.ioctl(fd, 0x560B)  # VT_LOCKSWITCH
        cleanup.callback(fcntl.ioctl, fd, 0x560C)  # VT_UNLOCKSWITCH
        cleanup.callback(os.write, fd, b"\033[0m\033[2J\033[H\033[?25h")
        if active.read_text().strip() != "tty8":
            raise SystemExit("The recovery console changed.")
        show(fd, session.offer)
        response = os.read(fd, 128).rstrip(b"\n")
        if not re.fullmatch(b"[0-9a-f]{40}", response):
            raise SystemExit("Unexpected receipt format.")
        os.write(fd, b"\033[2J\033[H")  # Stop advertising readiness while rechecking the disk.
        credentials = session.accept(response.decode("ascii"), recheck())
        show(fd, session.ack)
        time.sleep(12)  # Allow the Mac to observe acceptance before restoring the installer.
        return credentials
