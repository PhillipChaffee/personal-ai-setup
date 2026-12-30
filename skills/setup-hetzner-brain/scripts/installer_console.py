"""Load a verified profile only at a recognized fresh Subiquity language screen."""
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
import getpass
import hashlib
import os
import re
import struct
import subprocess
import sys
import time
from typing import Protocol
import warnings


def command(sha: str) -> str:
    if not re.fullmatch("[a-f0-9]{64}", sha):
        raise ValueError("Bad digest")
    return ("test ! -e /autoinstall.yaml && "
            "curl -qfsS --noproxy '*' -m 10 -o /tmp/brain-profile "
            "169.254.169.254/hetzner/v1/userdata && "
            f"echo '{sha}  /tmp/brain-profile' | sha256sum -c - && "
            "cp -i /tmp/brain-profile /autoinstall.yaml && snap restart subiquity")


def require(condition: bool) -> None:
    if not condition:
        sys.exit("Unrecognized console or screen. Check the private console before proceeding.")


class ConsoleSocket(Protocol):
    def send(self, data: bytes, /) -> None: ...
    def recv(self, *, timeout: float) -> bytes | str: ...


class Console:
    """Minimal RFB 3.8 client for the authenticated Hetzner WSS console."""

    def __init__(self, ws: ConsoleSocket) -> None:
        self.ws = ws
        self.buffer = bytearray()
        require(self.read(12) == b"RFB 003.008\n")
        ws.send(b"RFB 003.008\n")
        require(1 in self.read(self.number(1)))
        ws.send(b"\x01")
        require(self.number(4) == 0)
        ws.send(b"\x01")
        self.size = (self.number(2), self.number(2))
        self.read(16)
        self.read(self.number(4))
        ws.send(struct.pack(">BxxxBBBBHHHBBBxxx", 0, 16, 16, 0, 1, 31, 63, 31, 11, 5, 0))
        ws.send(struct.pack(">BxHi", 2, 1, 0))

    def read(self, n: int) -> bytes:
        require(n <= 4_000_000)
        while len(self.buffer) < n:
            chunk = self.ws.recv(timeout=8)
            if not isinstance(chunk, bytes):
                sys.exit("Expected a binary console message.")
            self.buffer.extend(chunk)
        result = bytes(self.buffer[:n])
        del self.buffer[:n]
        return result

    def number(self, n: int) -> int:
        return int.from_bytes(self.read(n), "big")

    def frame(self, rows: int, *, complete: bool = False) -> bytes:
        # Keep pixels in memory only. Retain only the requested rows.
        require(self.size == (1280, 800))
        self.ws.send(struct.pack(">BBHHHH", 3, 0, 0, 0, 1280, rows))
        require(self.number(1) == 0)
        self.read(1)
        pixels = bytearray(1280 * rows * 2)
        covered = bytearray(1280 * rows) if complete else None
        for _ in range(self.number(2)):
            x, y, w, h = struct.unpack(">HHHH", self.read(8))
            require(self.number(4) == 0 and x + w <= 1280 and y + h <= 800)
            frame = self.read(w * h * 2)
            for row in range(min(h, rows-y)):
                start = ((y + row) * 1280 + x) * 2
                pixels[start:start+w*2] = frame[row*w*2:(row+1)*w*2]
                if covered is not None:
                    covered[start//2:start//2+w] = b"\x01" * w
        require(covered is None or 0 not in covered)
        return bytes(pixels)

    def header(self, rows: int = 144) -> str:
        return hashlib.sha256(self.frame(rows)).hexdigest()

    def press(self, key: int) -> None:
        # Hetzner maps keysyms to physical US keys. Send Shift explicitly.
        shifted = chr(key).isupper() or chr(key) in '~!@#$%^&*()_+{}|:"<>?'
        if shifted:
            self.ws.send(struct.pack(">BBxxI", 4, 1, 65505))
        self.ws.send(struct.pack(">BBxxIBBxxI", 4, 1, key, 4, 0, key))
        if shifted:
            self.ws.send(struct.pack(">BBxxI", 4, 0, 65505))
        time.sleep(.04)


@contextmanager
def connection(info: Mapping[str, str]) -> Iterator[Console]:
    try:
        from websockets.sync.client import connect
        from websockets.typing import Subprotocol
    except ImportError:
        sys.exit("Install websockets 15–17 in the provisioning Python environment.")
    require(info["wss_url"].startswith("wss://"))
    try:
        with connect(info["wss_url"], subprotocols=[Subprotocol("binary")], proxy=None,
                     open_timeout=10, close_timeout=2, max_size=4_000_000) as ws:
            yield Console(ws)
    except Exception:
        # Exceptions can include the temporary console URL.
        sys.exit("Console connection failed. Inspect the installer before retrying.")


def load(info: Mapping[str, str], sha: str) -> None:
    with connection(info) as console:
        if console.header(80) == "a69c3d2c019f2a370b9d673781c5af134807cbf829218898280abf9be657dcb9":
            print("Guided storage detected. No input sent. Verify the disk privately.")
            return
        require(console.header() == "afde34f609f25e295581e71f77ceeebb33cc691a28831cbdcf23e2bcbaa806d7")
        console.press(65471)  # F2
        time.sleep(1)
        require(console.header() == "1f2b7f2120d6af45bcd1673364142e4a452582e5de4aa124686924b2813fdc0d")
        for char in command(sha):
            console.press(ord(char))
        time.sleep(.6)
        console.press(65293)
        time.sleep(1)
        print("Profile load requested. Verify Guided storage configuration before continuing.")


# Ubuntu 24.04.3, brain / ai-brain / brainadmin, first blank password focused.
IDENTITY_SCREEN = "8a34eb18e8a19479115e3b4c106960ef662ff52f4d8f3f105e2aa838607c32f2"


def require_identity(console: Console) -> None:
    # Sample across the blinking cursor. Never accept a partial match.
    for _ in range(6):
        if console.header(320) == IDENTITY_SCREEN:
            return
        time.sleep(.2)
    sys.exit("Expected the first empty password field. Inspect the private console.")


def identity(console: Console) -> None:
    """Only the owner runs this in an unrecorded, interactive Mac Terminal."""
    require(sys.stdin.isatty())
    require_identity(console)
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        password = getpass.getpass("New Ubuntu password for brainadmin (hidden): ")
        if not re.fullmatch(r"[!-~]{12,64}", password):
            sys.exit("Use 12–64 printable US ASCII characters without spaces for console entry.")
        if getpass.getpass("Repeat password (hidden): ") != password:
            sys.exit("Passwords differed. Nothing sent.")
    require_identity(console)
    for _ in range(2):
        for char in password:
            console.press(ord(char))
        console.press(65289)  # Tab
        time.sleep(.3)
    console.press(65293)
    print("Ubuntu password submitted. Keep it for sudo. You can close this window.")
    print("After installation and Tailscale approval, use the separate Together prompt.")


def open_login(urls: list[str]) -> None:
    if len(urls) != 1 or not re.fullmatch(r"https://login\.tailscale\.com/a/[a-zA-Z0-9_-]{8,128}", urls[0]):
        sys.exit("Expected one Tailscale sign-in code. Check the private console.")
    # Pass a validated URL over stdin. Never put the one-time link in argv.
    subprocess.run(["/usr/bin/osascript", "-"], input=f'open location "{urls[0]}"\n',
                   env={k: v for k, v in os.environ.items() if k not in ("HCLOUD_TOKEN", "HCLOUD_CONTEXT")},
                   text=True, capture_output=True, check=True, timeout=15)


def private(info: Mapping[str, str], mode: str) -> None:
    with connection(info) as console:
        if mode == "identity":
            identity(console)
            return
        require(mode == "enroll")
        open_login([read_qr(console).decode("ascii")])
        print("Approve only the expected ai-brain in your Mac browser.")


# Ubuntu 24.04 Fixed16 and VGA16, "Please unlock disk brain-crypt:" at column zero
# or immediately after "Begin: Running /scripts/local-top ... ", which may itself
# follow "Begin: Mounting root file system ... ".
UNLOCK_LABELS = {
    248: ("dcefbdf8a8f0ae1796b0e5db8a921d180951b8948005080861cf3d59c3cad25f",
          "b7907498e981c8549b04488a192de38334afd1f507d787bd0bbbf7449277e7b2"),
    552: ("08427d724e337923943fa37b6c342004e78cab8bf05a0fe1fedc6a4bc44b51f4",
          "c00bb51e88b091f02130c96665166f94725345224f29aa70f4e171951b26de97"),
    848: ("b9e77ec0aca102f718428d1d001bc6757eb5b3281ab9c6f98c685065539eb6f4",
          "c9ab4d9b913459aa313d7834ef3ab7a6bd699f86427754939c683957a0cfd291"),
}


def unlock_prompt(size: tuple[int, int], pixels: bytes) -> bool:
    """Match the complete final line, including the blank space before the blinking cursor."""
    if size != (1280, 800) or len(pixels) != 1280*800*2:
        return False
    try:
        from PIL import Image
    except ImportError:
        sys.exit("Install Pillow in the console environment.")
    row = Image.frombytes("RGB", (1280, 16), pixels[-1280*16*2:], "raw", "BGR;16")
    mono = row.convert("L").point(lambda value: 255 if value > 70 else 0, "1")
    for width, expected in UNLOCK_LABELS.items():
        glyphs = mono.crop((0, 0, width, 16)).tobytes()
        if hashlib.sha256(glyphs).hexdigest() in expected:
            cursor = mono.crop((width+8, 0, width+16, 16)).tobytes()
            return (mono.crop((width, 0, width+8, 16)).getbbox() is None
                    and mono.crop((width+16, 0, 1280, 16)).getbbox() is None
                    and cursor in (bytes(16), bytes(14) + b"\xff\xff"))
    return False


def decode_qr(size: tuple[int, int], pixels: bytes, *, allow_blank: bool = False) -> bytes:
    try:
        from PIL import Image
        import zxingcpp
    except ImportError:
        sys.exit("Install Pillow and zxing-cpp in the console environment.")
    image = Image.frombytes("RGB", size, pixels, "raw", "BGR;16")
    codes = zxingcpp.read_barcodes(image, formats=zxingcpp.BarcodeFormats(zxingcpp.BarcodeFormat.QRCode))
    if allow_blank and not codes:
        return b""
    require(len(codes) == 1 and codes[0].valid)
    return bytes(codes[0].bytes)


def read_qr(console: Console) -> bytes:
    return decode_qr(console.size, console.frame(800))


def submit_recovery(console: Console, receipt: str) -> None:
    """Clear the canonical input line on the verified installer VT before entry."""
    require(bool(re.fullmatch("[a-f0-9]{40}", receipt)))
    console.press(ord("x"))  # Configured as VKILL on this VT only.
    for char in receipt:
        console.press(ord(char))
    console.press(65293)
