"""Route the disposable Ubuntu guest's signed apt archive requests to the public fixture."""

import http.client
from pathlib import Path
import re
import socket
import subprocess
from urllib.parse import urlsplit

GATEWAY = "169.254.169.254"


def official(host):
    return host in ("archive.ubuntu.com", "security.ubuntu.com") or bool(
        re.fullmatch(r"[a-z0-9-]+(?:\.[a-z0-9-]+)*\.archive\.ubuntu\.com", host)
    )


def sources():
    lists = Path("/run/brain-qa/apt-lists")
    (lists / "partial").mkdir(parents=True, exist_ok=True)
    printed = subprocess.run(
        [
            "apt-get",
            "--print-uris",
            "-o",
            "Debug::NoLocking=true",
            "-o",
            "Dir::State::lists=" + str(lists),
            "update",
        ],
        check=True,
        capture_output=True,
        timeout=30,
        text=True,
    )
    suites = set()
    for line in printed.stdout.splitlines():
        if not line.startswith("'"):
            continue
        uri = urlsplit(line.split("'", 2)[1])
        if uri.scheme not in ("http", "https"):
            continue
        if not official(uri.hostname or "") or uri.scheme != "http":
            raise RuntimeError("Active apt URI is outside the offline Ubuntu archive fixture")
        match = re.match(r"^(/ubuntu/dists/(noble(?:-updates|-security|-backports)?))/", uri.path)
        if not match:
            raise RuntimeError("Active apt suite path is outside the signed fixture")
        suites.add((uri.hostname, match[1] + "/InRelease"))
    if not suites:
        raise RuntimeError("No active Ubuntu apt URIs")
    return suites


def configure(evidence):
    suites = sources()
    hosts = sorted({host for host, path in suites})
    for host in hosts:
        result = socket.getaddrinfo(host, 80, socket.AF_INET, socket.SOCK_STREAM)
        if {row[4][0] for row in result} != {GATEWAY}:
            raise RuntimeError("Active apt hostname has no fixture gateway mapping")
    for host, path in sorted(suites):
        conn = http.client.HTTPConnection(host, 80, timeout=8)
        try:
            conn.request("GET", path)
            response = conn.getresponse()
            if response.status != 200 or not response.read(1024 * 1024).startswith(
                b"-----BEGIN PGP SIGNED MESSAGE-----"
            ):
                raise RuntimeError("Missing InRelease at an active Ubuntu apt URI")
        finally:
            conn.close()
    # The fixture serves only signed Ubuntu archive paths. Route apt explicitly inside the isolated guest.
    proxy = f'"http://{GATEWAY}:80/";\n'
    conf = "".join(f"Acquire::http::Proxy::{host} {proxy}" for host in hosts) + "Acquire::http::Proxy " + proxy
    Path("/etc/apt/apt.conf.d/99-brain-offline-origin").write_text(conf)
    print("QA offline apt origins", ",".join(hosts), "signed manifest endpoints", len(suites), file=evidence)


if __name__ == "__main__":
    with open("/dev/ttyS1", "w", buffering=1) as evidence:
        try:
            configure(evidence)
        except (OSError, RuntimeError, subprocess.SubprocessError, ValueError) as err:
            # Fixed errors and exception classes avoid leaking arbitrary URLs from a failed request.
            print(
                "QA offline apt preflight failed",
                str(err) if type(err) is RuntimeError else type(err).__name__,
                file=evidence,
            )
            raise SystemExit(1) from None
