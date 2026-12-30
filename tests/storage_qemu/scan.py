"""Canary checks print only fixed labels. Raw evidence stays in process memory."""

import base64
import bz2
import gzip
import io
import json
import lzma
import re
import zipfile


class Finder:
    def __init__(self, secrets):
        self.needles = {}
        for label, value in secrets.items():
            b = value.encode()
            if not b or len(b) < 16:
                raise ValueError("Invalid canary")
            for form in (b, base64.b64encode(b), b.hex().encode()):
                self.needles[form] = label
        self.overlap = max(map(len, self.needles)) - 1

    def check(self, data):
        for needle, label in self.needles.items():
            if needle in data:
                raise ValueError("Canary found (" + label + ")")

    def stream(self, f, *, carry=b"", length=None):
        while length is None or length:
            block = f.read(1024 * 1024 if length is None else min(1024 * 1024, length))
            if not block:
                if length:
                    raise EOFError("Evidence stream truncated")
                break
            buf = carry + block
            self.check(buf)
            carry = buf[-self.overlap :]
            if length is not None:
                length -= len(block)
        return carry

    def structured(self, raw, depth=0):
        self.check(raw)
        if depth >= 12:
            raise ValueError("Nested artifact exceeded depth limit")
        for magic, decompress in (
            (b"\x1f\x8b", gzip.decompress),
            (b"BZh", bz2.decompress),
            (b"\xfd7zXZ\0", lzma.decompress),
        ):
            if raw.startswith(magic):
                return self.structured(decompress(raw), depth + 1)
        if raw.startswith(b"PK\x03\x04"):
            with zipfile.ZipFile(io.BytesIO(raw)) as archive:
                for name in archive.namelist():
                    self.check(name.encode())
                    self.structured(archive.read(name), depth + 1)
            return
        if raw.startswith(b"#cloud-config\n"):
            raw = raw.partition(b"\n")[2]
        if raw.lstrip()[:1] in (b"{", b"["):
            try:
                doc = json.loads(raw)
            except (ValueError, UnicodeError):
                return

            def walk(obj):
                if isinstance(obj, dict):
                    for k, v in obj.items():
                        walk(k)
                        walk(v)
                elif isinstance(obj, list):
                    for v in obj:
                        walk(v)
                elif isinstance(obj, str):
                    value = obj.encode()
                    self.check(value)
                    if value.lstrip()[:1] in (b"{", b"[") or value.startswith(b"#cloud-config\n"):
                        self.structured(value, depth + 1)
                    elif (
                        len(value) >= 20 and len(value) % 4 == 0 and re.fullmatch(rb"[A-Za-z0-9+/]+=*", value)
                    ):
                        self.structured(base64.b64decode(value), depth + 1)

            walk(doc)


def artifact(path, finder):
    if path.is_symlink() or not path.is_file():
        raise ValueError("Expected regular fixture artifact")
    if path.stat().st_size <= 16 * 1024 * 1024:
        finder.structured(path.read_bytes())
    else:
        with path.open("rb") as source:
            finder.stream(source)
