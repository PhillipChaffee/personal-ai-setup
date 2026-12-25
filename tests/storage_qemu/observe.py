"""Report a specific production failure without exporting installer or console contents."""

import ast
import json
from pathlib import Path
import re
import subprocess
import sys
import time

REASONS = {
    "extra-disk": "Expected exactly one system disk.",
    "interrupted-install": "Unrecognized Debian bootstrap partitions.",
    "stale-receipt": "Receipt or live disk mismatch. Installation stopped.",
}


def failures(journal, logs, source):
    # Export fixed labels, source line numbers and reviewed function names.
    tags = {
        "Failed to fetch",
        "Connection refused",
        "Temporary failure resolving",
        "Could not resolve",
        "Unable to locate package",
        "NO_PUBKEY",
        "Release file is expired",
        "does not have a Release file",
        "unrecognized option",
        "Device or resource busy",
        "unknown column",
        "No space left on device",
        "Read-only file system",
        "FileNotFoundError",
        "CalledProcessError",
        "Hash Sum mismatch",
        "Certificate verification failed",
        "404 Not Found",
        "Network is unreachable",
        "is not signed",
        "Unable to connect to",
    }
    names = set()
    if source.is_file():
        for node in ast.walk(ast.parse(source.read_bytes())):
            if isinstance(node, ast.FunctionDef):
                names.add(node.name)
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id in ("require", "SystemExit")
                and node.args
            ):
                msg = node.args[-1]
                if (
                    isinstance(msg, ast.Constant)
                    and isinstance(msg.value, str)
                    and re.fullmatch("[A-Z][a-zA-Z .:/-]{4,128}", msg.value)
                ):
                    tags.add(msg.value)
    text = (journal + b"\n" + logs).decode(errors="replace")
    frames = [
        (int(line), name)
        for line, name in re.findall(r'File "[^"\n]*/installer\.py", line (\d{1,5}), in ([a-z_]{1,40})', text)
        if name in names
    ]
    return {
        "labels": sorted(tag for tag in tags if tag in text),
        "early": sorted(set(re.findall(r"Early/run/command_(\d{1,3}): (SUCCESS|FAIL)", text))),
        "exit_codes": sorted(set(re.findall(r"(?:non-zero exit status|exit code) (\d{1,3})", text))),
        "frames": sorted(set(frames)),
    }


if __name__ == "__main__":
    reason = REASONS.get(sys.argv[1])
    with open("/dev/ttyS1", "w", buffering=1) as evidence:
        print("QA reached verified live guest", file=evidence)
        if sys.argv[1] == "same-live-restart":
            import restart

            restart.main(evidence)
            sys.exit(0)
        seen = set()
        for _ in range(4000):
            debug = b""
            for name in ("subiquity-server-debug.log", "subiquity-server-info.log"):
                try:
                    debug += (Path("/var/log/installer") / name).read_bytes()
                except FileNotFoundError:
                    continue
            for checkpoint, token in (
                ("early commands passed", b"/Early/run: SUCCESS:"),
                ("curtin started", b"/curtin_install: installing system"),
                ("late commands passed", b"/Late/run: SUCCESS:"),
            ):
                if checkpoint not in seen and token in debug:
                    print("QA " + checkpoint, file=evidence)
                    seen.add(checkpoint)
            early = b"subiquity/Early/run: FAIL:" in debug
            failed = re.search(
                rb"finish: subiquity/(?:core_validation|Late/run|Install/install(?:/curtin_install)?): FAIL:",
                debug,
            )
            if early or failed:
                journal = subprocess.check_output(
                    ["journalctl", "-b", "-n", "4000", "--no-pager", "-o", "cat"]
                )
                print(
                    "QA failure details "
                    + json.dumps(failures(journal, debug, Path("/run/brain-netboot/installer.py"))),
                    file=evidence,
                )
                print("QA early command failed" if early else "QA installation failed", file=evidence)
                if early and reason and reason.encode() in journal.splitlines():
                    print("QA rejected: " + reason, file=evidence)
                    if sys.argv[1] == "stale-receipt":
                        from installed import rejected

                        rejected()
                break
            time.sleep(2)
