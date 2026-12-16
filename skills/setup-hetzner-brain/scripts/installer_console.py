"""Load a verified profile only at a recognized fresh Subiquity language screen."""
import hashlib
import re
import struct
import sys
import time


def command(sha):
    if not re.fullmatch("[a-f0-9]{64}", sha):
        raise ValueError("Bad digest")
    return ("test ! -e /autoinstall.yaml && "
            "curl -qfsS --noproxy '*' -m 10 -o /tmp/brain-profile "
            "169.254.169.254/hetzner/v1/userdata && "
            f"echo '{sha}  /tmp/brain-profile' | sha256sum -c - && "
            "cp -i /tmp/brain-profile /autoinstall.yaml && snap restart subiquity")


def require(condition):
    if not condition:
        sys.exit("Unrecognized console or screen. Check the private console before proceeding.")


class Console:
    """Minimal RFB 3.8 client for the authenticated Hetzner WSS console."""

    def __init__(self, ws):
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

    def read(self, n):
        require(n <= 4_000_000)
        while len(self.buffer) < n:
            self.buffer.extend(self.ws.recv(timeout=8))
        result = bytes(self.buffer[:n])
        del self.buffer[:n]
        return result

    def number(self, n):
        return int.from_bytes(self.read(n), "big")

    def header(self, rows=144):
        # Only inspect a fixed crop. Do not save or print console contents.
        require(self.size == (1280, 800))
        self.ws.send(struct.pack(">BBHHHH", 3, 0, 0, 0, 1280, 800))
        require(self.number(1) == 0)
        self.read(1)
        pixels = bytearray(1280 * 160 * 2)
        for _ in range(self.number(2)):
            x, y, w, h = struct.unpack(">HHHH", self.read(8))
            require(self.number(4) == 0 and x + w <= 1280 and y + h <= 800)
            frame = self.read(w * h * 2)
            for row in range(min(h, 160-y)):
                start = ((y + row) * 1280 + x) * 2
                pixels[start:start+w*2] = frame[row*w*2:(row+1)*w*2]
        return hashlib.sha256(pixels[:1280 * 2 * rows]).hexdigest()

    def press(self, key):
        # Hetzner maps keysyms to physical US keys. Send Shift explicitly.
        shifted = chr(key) in "!&*|S"
        if shifted:
            self.ws.send(struct.pack(">BBxxI", 4, 1, 65505))
        self.ws.send(struct.pack(">BBxxIBBxxI", 4, 1, key, 4, 0, key))
        if shifted:
            self.ws.send(struct.pack(">BBxxI", 4, 0, 65505))
        time.sleep(.04)


def load(info, sha):
    try:
        from websockets.sync.client import connect
    except ImportError:
        sys.exit("Install websockets 15–17 in the provisioning Python environment.")
    require(info["wss_url"].startswith("wss://"))
    try:
        with connect(info["wss_url"], subprotocols=["binary"], proxy=None,
                     open_timeout=10, close_timeout=2, max_size=4_000_000) as ws:
            console = Console(ws)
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
    except Exception:
        # Exceptions can include the temporary console URL.
        sys.exit("Console connection failed. Inspect the installer before retrying.")
