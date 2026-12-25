"""Read only stopped test images. Mutations are restricted to fresh fixture overlays."""

from contextlib import contextmanager
import hashlib
import json
from pathlib import Path
import re
import secrets
import subprocess
import tempfile

from machine import require

MIB = 1024 * 1024


def command(*args, **kwargs):
    return subprocess.run(args, check=True, **kwargs)


@contextmanager
def raw_image(image):
    with tempfile.TemporaryDirectory(dir=image.parent) as tmp:
        raw = Path(tmp, "target.raw")
        command("qemu-img", "convert", "-f", "qcow2", "-O", "raw", image, raw)
        yield raw


def partitions(raw):
    table = json.loads(subprocess.check_output(["sfdisk", "--json", raw]))["partitiontable"]
    return table, table["sectorsize"]


def extent(raw, start, size, output):
    command(
        "dd",
        "if=" + str(raw),
        "of=" + str(output),
        "bs=4M",
        "iflag=skip_bytes,count_bytes",
        "skip=" + str(start),
        "count=" + str(size),
        "conv=sparse",
        "status=none",
    )
    require(output.stat().st_size == size, "Incomplete partition read")


def inspect(disk, run, one_shot, expected_sentinel=None):
    with raw_image(disk) as raw:
        table, sector = partitions(raw)
        primary = next(p for p in table["partitions"] if p["node"] == str(raw) + "1")
        root = raw.parent / "source.ext4"
        extent(raw, primary["start"] * sector, primary["size"] * sector, root)

        def read(name):
            return subprocess.check_output(["debugfs", "-R", "cat " + name, root], stderr=subprocess.DEVNULL)

        sentinel = read("/brain-lab-sentinel")
        expected = expected_sentinel or ("brain sentinel " + run + "\n").encode()
        require(sentinel == expected, "Debian sentinel lost")
        require(read("/var/lib/brain-netboot/run-id").strip() == run.encode(), "Debian marker lost")
        grubenv = read("/boot/grub/grubenv")
        env = grubenv.splitlines()
        entry = ("next_entry=brain-netboot-" + run).encode()
        require((entry in env) == one_shot, "Unexpected GRUB one-shot state")

        def debug(query):
            return subprocess.check_output(["debugfs", "-R", query, root], stderr=subprocess.DEVNULL)

        stats = debug("stats")
        block_size = int(re.search(rb"^Block size:\s+(\d+)$", stats, re.MULTILINE)[1])
        block = int(debug("bmap /boot/grub/grubenv 0").strip())
        require(block > 0 and len(grubenv) <= block_size, "Unexpected GRUB environment extent")
        offset = primary["start"] * sector + block * block_size
        digest = hashlib.sha256()
        with raw.open("rb") as stream:
            left = offset
            while left:
                data = stream.read(min(left, 4 * MIB))
                require(data, "Unexpected end of image")
                digest.update(data)
                left -= len(data)
            stream.seek(len(grubenv), 1)
            while data := stream.read(4 * MIB):
                digest.update(data)
        return digest.hexdigest()


def partial(checkpoint, target):
    # Persist the first partition-table change of an interrupted repartition. Preserve the
    # ext4 source and its one-shot GRUB entry, so the real live guard sees the changed GPT.
    with raw_image(checkpoint) as raw:
        command(
            "sfdisk",
            "--part-type",
            raw,
            "15",
            "0FC63DAF-8483-4772-8E79-3D69D8477DE4",
            stdout=subprocess.DEVNULL,
        )
        command("qemu-img", "convert", "-f", "raw", "-O", "qcow2", raw, target)


def second_disk(path):
    with path.open("xb") as output:
        output.truncate(16 * MIB)
    command("sfdisk", path, input=b"label: dos\nstart=2048,type=83\n", stdout=subprocess.DEVNULL)
    with path.open("r+b") as stream:
        stream.seek(2 * MIB)
        stream.write(secrets.token_bytes(4096))
    return hashlib.sha256(path.read_bytes()).digest()


def offline(disk, payload, finder):
    with raw_image(disk) as raw, raw.open("rb") as stream:
        table, sector = partitions(raw)
        count = 0
        for p in table["partitions"]:
            stream.seek(p["start"] * sector)
            magic = stream.read(6)
            stream.seek(p["start"] * sector)
            if magic != b"LUKS\xba\xbe":
                finder.stream(stream, length=p["size"] * sector)
                continue
            count += 1
            header = raw.parent / "luks-header"
            header.write_bytes(stream.read(min(32 * MIB, p["size"] * sector)))
            for password, expected in ((payload["luks_password"], 0), (secrets.token_hex(24), 2)):
                code = subprocess.run(
                    ["cryptsetup", "open", "--test-passphrase", "--key-file=-", header],
                    input=password.encode(),
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                ).returncode
                require(code == expected, "Offline LUKS key test returned an unexpected status")
        require(count == 1, "Expected exactly one installed LUKS header")
