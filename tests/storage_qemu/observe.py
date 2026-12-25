"""Report a specific production failure without exporting installer or console contents."""

from pathlib import Path
import subprocess
import sys
import time

REASONS = {
    "extra-disk": "Expected exactly one system disk.",
    "interrupted-install": "Unrecognized Debian bootstrap partitions.",
    "stale-receipt": "Receipt or live disk mismatch. Installation stopped.",
}
if __name__ == "__main__":
    reason = REASONS.get(sys.argv[1])
    with open("/dev/ttyS1", "w", buffering=1) as evidence:
        print("QA reached verified live guest", file=evidence)
        for _ in range(1800):
            logs = Path("/var/log/installer").glob("subiquity-server-*.log")
            failed = any(b"subiquity/Early/run: FAIL:" in path.read_bytes() for path in logs)
            if failed:
                print("QA early command failed", file=evidence)
                if reason:
                    journal = subprocess.check_output(["journalctl", "-b", "--no-pager", "-o", "cat"])
                    if reason.encode() in journal.splitlines():
                        print("QA rejected: " + reason, file=evidence)
                break
            time.sleep(2)
