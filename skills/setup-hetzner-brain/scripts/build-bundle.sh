#!/usr/bin/env bash
# Use Python's ustar writer on macOS and Linux. Refuse to replace an earlier export.
set -euo pipefail
[[ $# == 1 ]] || { echo "Supply a new output .tar.gz path." >&2; exit 2; }
skill=$(cd "$(dirname "$0")/.." && pwd)
python3 - "$skill" "$1" <<'END'
import gzip
from pathlib import Path
import sys
import tarfile

skill = Path(sys.argv[1])
files = [
    "LICENSE", "scripts/common.sh", "scripts/check-storage.sh", "scripts/check-brain.sh",
    "scripts/setup-brain.sh", "scripts/vps/systemd/goose-serve.service",
    "config/goose/config.yaml", "config/goose/custom_providers/together.json",
    "scripts/check-together.sh",
]
with open(sys.argv[2], "xb") as output, gzip.GzipFile(
        filename="", mode="wb", fileobj=output, compresslevel=9, mtime=0) as stream, tarfile.open(
        mode="w", fileobj=stream, format=tarfile.USTAR_FORMAT) as archive:
    for name in files:
        root = skill if name == "scripts/check-together.sh" else skill.parents[1]
        entry = tarfile.TarInfo(name)
        entry.mode = 0o700 if name.endswith(".sh") else 0o600
        entry.size = (root / name).stat().st_size
        with (root / name).open("rb") as src:
            archive.addfile(entry, src)
END
