"""A single disposable x86 machine with private local QMP, RFB and test ports."""

from contextlib import contextmanager
from functools import lru_cache
import gzip
import json
from pathlib import Path
import re
import socket
import subprocess
import tempfile
import time

from provider import MAC


def wait(read, message, seconds):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        value = read()
        if value:
            return value
        time.sleep(1)
    raise RuntimeError(message)


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


class Machine:
    def __init__(self, run_id, server_id, serial, disk, stage, extra=None):
        self.run_id, self.serial, self.disk = run_id, serial, disk
        self.paths = tempfile.TemporaryDirectory(prefix="brain-qemu-", dir="/dev/shm")
        self.directory = Path(self.paths.name)
        self.observation = disk.parent / (stage + "-observations.txt")
        self.monitor, self.display, self.qa = [self.directory / name for name in ("qmp", "rfb", "qa")]
        guest = [
            "qemu-system-x86_64",
            "-machine",
            "q35,accel=kvm:tcg",
            "-cpu",
            "max",
            "-smp",
            "3",
            "-m",
            "3072" if stage.startswith("cold") else "8704",
            "-name",
            run_id,
            "-drive",
            f"file={disk},if=none,format=qcow2,id=target,discard=unmap",
            "-device",
            f"virtio-blk-pci,id=approved,drive=target,serial={serial},bootindex=1",
            "-smbios",
            f"type=1,manufacturer=Hetzner,product=vServer,serial={server_id}",
            "-netdev",
            "user,id=lan,net=169.254.169.0/24,host=169.254.169.254,dns=169.254.169.3,dhcpstart=169.254.169.15,ipv6=off",
            "-device",
            "virtio-net-pci,netdev=lan,mac=" + MAC,
            "-vga",
            "none",
            "-device",
            "VGA,xres=1280,yres=800",
            "-qmp",
            f"unix:{self.monitor},server=on,wait=off",
            "-vnc",
            f"unix:{self.display}",
            "-monitor",
            "none",
            "-serial",
            "file:" + str(disk.parent / (stage + "-serial.log")),
            "-serial",
            "file:" + str(self.observation),
            "-no-reboot",
        ]
        if extra:
            guest += [
                "-drive",
                f"file={extra},if=none,format=raw,id=extra",
                "-device",
                "virtio-blk-pci,drive=extra,serial=QA-OTHER-DISK",
            ]
        if stage.startswith("cold"):
            guest += [
                "-device",
                "virtio-serial-pci",
                "-chardev",
                f"socket,id=qa,path={self.qa},server=on,wait=off",
                "-device",
                "virtserialport,chardev=qa,name=brain.qa",
            ]
        self.guest = subprocess.Popen(guest, stdin=subprocess.DEVNULL)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        if self.guest.poll() is None:
            self.guest.terminate()
            try:
                self.guest.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.guest.kill()
                self.guest.wait()
        self.paths.cleanup()

    def alive(self):
        require(self.guest.poll() is None, "QEMU stopped before the expected checkpoint")
        return True

    def poweroff(self, seconds):
        wait(lambda: self.guest.poll() is not None, "Guest did not shut down", seconds)
        require(self.guest.returncode == 0, "QEMU exited unsuccessfully")

    def query(self, name, **args):
        with socket.socket(socket.AF_UNIX) as sock:
            sock.settimeout(10)
            sock.connect(str(self.monitor))
            with sock.makefile("rwb", buffering=0) as stream:
                require("QMP" in json.loads(stream.readline()), "Unexpected QMP greeting")
                for cmd, arguments in [("qmp_capabilities", {}), (name, args)]:
                    stream.write(json.dumps(dict(execute=cmd, arguments=arguments)).encode() + b"\n")
                    response = json.loads(stream.readline())
                    while "event" in response:
                        response = json.loads(stream.readline())
                    require("return" in response, "QMP failed: " + cmd)
                return response["return"]

    def verify(self, size):
        disks = [b["inserted"] for b in self.query("query-block") if b.get("inserted")]
        require(
            self.query("query-name")["name"] == self.run_id
            and len(disks) == 1
            and not disks[0]["ro"]
            and disks[0]["image"]["filename"] == str(self.disk)
            and disks[0]["image"]["virtual-size"] == size
            and self.query("qom-get", path="/machine/peripheral/approved", property="serial") == self.serial,
            "Run, serial, writable disk or capacity differs from the owner binding",
        )

    @contextmanager
    def console(self):
        from installer_console import Console

        with socket.socket(socket.AF_UNIX) as sock:
            sock.settimeout(10)
            sock.connect(str(self.display))

            class Stream:
                send = sock.sendall

                def recv(self, *, timeout):
                    sock.settimeout(timeout)
                    result = sock.recv(65536)
                    if not result:
                        raise EOFError("Guest closed its RFB connection")
                    return result

            yield Console(Stream())

    def keys(self, *keys):
        self.query("send-key", keys=[{"type": "qcode", "data": k} for k in keys], **{"hold-time": 20})
        time.sleep(0.04)

    def type(self, text):
        keys = {
            " ": "spc",
            "'": "apostrophe",
            "-": "minus",
            "/": "slash",
            ".": "dot",
            ";": "semicolon",
            "=": "equal",
            ",": "comma",
            "[": "bracket_left",
            "]": "bracket_right",
            "\\": "backslash",
            "\n": "ret",
        }
        shifted = {"_": "minus", "(": "9", ")": "0", ":": "semicolon", '"': "apostrophe", "+": "equal"}
        for char in text:
            if char in shifted or char.isupper():
                self.keys("shift", shifted.get(char, char.lower()))
            else:
                self.keys(keys.get(char, char))

    def last_line(self):
        # Match the stock console-setup 8x16 font bitmaps, including a 9-pixel VGA pitch.
        import numpy as np
        from PIL import Image

        frame = self.directory / "frame.ppm"
        self.query("screendump", filename=str(frame))
        with Image.open(frame) as image:
            pixels = np.asarray(image.convert("L")) > 90
        frame.unlink()
        h, w = pixels.shape
        best_score, last = 0, ""
        for pitch in (8, 9):
            for x in {0, w % pitch // 2}:
                for y in {0, h % 16 // 2}:
                    n, m = (h - y) // 16, (w - x) // pitch
                    cells = (
                        pixels[y : y + n * 16, x : x + m * pitch]
                        .reshape(n, 16, m, pitch)
                        .transpose(0, 2, 1, 3)
                    )
                    raw = np.packbits(cells[:, :, :, :8], axis=3).tobytes()
                    for font in fonts():
                        rows = "".join(font.get(raw[i : i + 16], "�") for i in range(0, len(raw), 16))
                        score = sum(c.isalnum() for c in rows)
                        if score > best_score:
                            lines = [rows[i : i + m].strip(" �_") for i in range(0, len(rows), m)]
                            last = next((line for line in reversed(lines) if line), "")
                            best_score = score
        return last

    def prompt(self, pattern, seconds):
        def found():
            return self.alive() and re.fullmatch(pattern, self.last_line(), re.IGNORECASE)

        return wait(found, "Expected installed console prompt did not appear", seconds)


@lru_cache
def fonts():
    result = []
    for name in ("Fixed", "VGA", "Terminus"):
        path = Path("/usr/share/consolefonts", "Lat15-" + name + "16.psf.gz")
        data = gzip.decompress(path.read_bytes())
        require(data[:2] == b"\x36\x04" and data[3] == 16, "Expected the stock PSF1 8x16 font")
        result.append({data[4 + c * 16 : 4 + (c + 1) * 16]: chr(c) for c in range(32, 127)})
    return result
