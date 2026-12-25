"""Serve the unmodified seed, signed media and apt mirror on a private SLIRP gateway."""

from contextlib import ExitStack, contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import hashlib
import json
from pathlib import Path
import shutil
import ssl
from socket import inet_aton
from socketserver import BaseRequestHandler, UDPServer
import struct
import subprocess
from threading import Lock, Thread
from urllib.parse import unquote, urlsplit

GATEWAY = "169.254.169.254"
MAC = "52:54:00:12:34:56"
HERE = Path(__file__).resolve().parent


class MirrorDNS(BaseRequestHandler):
    """Only the Ubuntu apt hostnames exist in the offline fixture."""

    def handle(self):
        data, client = self.request
        if len(data) < 17 or data[4:6] != b"\0\1":
            return
        pos, labels = 12, []
        while pos < len(data) and 0 < data[pos] < 64:
            size = data[pos]
            labels.append(data[pos + 1 : pos + 1 + size])
            pos += size + 1
        if pos + 5 > len(data) or data[pos] != 0:
            return
        name = b".".join(labels).lower()
        known = name in (b"archive.ubuntu.com", b"security.ubuntu.com") or name.endswith(
            b".archive.ubuntu.com"
        )
        is_a = known and data[pos + 1 : pos + 5] == b"\x00\x01\x00\x01"
        answer = b"\xc0\x0c" + struct.pack("!HHIH", 1, 1, 60, 4) + inet_aton(GATEWAY) if is_a else b""
        header = struct.pack("!HHHHH", 0x8180 if known else 0x8183, 1, int(is_a), 0, 0)
        client.sendto(data[:2] + header + data[12 : pos + 5] + answer, self.client_address)


@contextmanager
def provider(case, run, server, seed, media, archive, directory, release):
    cert = directory / "fixture.crt"
    key = directory / "fixture.key"
    subprocess.run(
        [
            "openssl",
            "req",
            "-x509",
            "-newkey",
            "ec",
            "-pkeyopt",
            "ec_paramgen_curve:P-256",
            "-nodes",
            "-days",
            "2",
            "-subj",
            "/CN=releases.ubuntu.com",
            "-addext",
            "subjectAltName=DNS:releases.ubuntu.com",
            "-keyout",
            key,
            "-out",
            cert,
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    prefix = "/hetzner/v1/"
    network = {
        "version": 1,
        "config": [{"type": "physical", "name": "eth0", "mac_address": MAC, "subnets": [{"type": "dhcp4"}]}],
    }
    metadata = {
        "instance-id": str(server),
        "hostname": run,
        "public-keys": [],
        "public-ipv4": "169.254.169.15",
        "network-config": network,
    }
    # The vendor setup installs the test HTTPS CA in the disposable Debian source and starts a
    # passive observer in the live guest. Cold boots use the original uninstrumented metadata.
    vendor = "#cloud-config\n" + json.dumps(
        {
            "bootcmd": [
                [
                    "sh",
                    "-ec",
                    'd=/run/brain-qa; mkdir -p "$d"; cd "$d"; '
                    f'curl -qfsS --noproxy "*" http://{GATEWAY}/fixture/setup -o setup; sh setup {case} {run}',
                ]
            ]
        }
    )
    installation = dict(metadata, vendor_data=vendor)
    docs = {
        prefix + "metadata": json.dumps(installation).encode(),
        prefix + "userdata": seed,
        prefix + "metadata/private-networks": b"[]",
        "/fixture/ca": cert.read_bytes(),
        "/fixture/setup": (HERE / "setup.sh").read_bytes(),
        "/fixture/observer": (HERE / "observe.py").read_bytes(),
    }
    for module in ("installed.py", "scan.py", "restart.py", "network.py"):
        docs["/fixture/" + module] = (HERE / module).read_bytes()
    for field in ("instance-id", "hostname", "public-ipv4"):
        docs[prefix + "metadata/" + field] = metadata[field].encode()
    (directory / "metadata.json").write_bytes(docs[prefix + "metadata"])
    files = {"/24.04/" + name: media / name for name in ("SHA256SUMS", "SHA256SUMS.gpg", release["filename"])}
    missing = set()
    missing_lock = Lock()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            path = unquote(urlsplit(self.path).path)
            if path in docs:
                data = docs[path]
                stream, size = io.BytesIO(data), len(data)
            else:
                file = files.get(path)
                if path.startswith(("/ubuntu/pool/", "/ubuntu/dists/")):
                    candidate = (archive / path.removeprefix("/ubuntu/")).resolve()
                    if candidate.is_relative_to(archive):
                        file = candidate
                if not file or not file.is_file():
                    if path.startswith(("/ubuntu/dists/", "/ubuntu/pool/")):
                        digest = hashlib.sha256(path.removeprefix("/ubuntu/").encode()).hexdigest()
                        with missing_lock:
                            if digest not in missing:
                                missing.add(digest)
                                with (directory / "mirror-misses.log").open("a") as log:
                                    print(
                                        "package" if path.startswith("/ubuntu/pool/") else "index",
                                        digest,
                                        file=log,
                                    )
                    return self.send_error(404)
                stream, size = file.open("rb"), file.stat().st_size
            with stream:
                self.send_response(200)
                self.send_header("Content-Length", str(size))
                self.end_headers()
                shutil.copyfileobj(stream, self.wfile, 1024 * 1024)

        def log_message(self, *args):
            pass

    with ExitStack() as stack:
        dns = stack.enter_context(UDPServer(("127.0.0.1", 53), MirrorDNS))
        Thread(target=dns.serve_forever, daemon=True).start()
        stack.callback(dns.shutdown)
        for port in (80, 443):
            http = stack.enter_context(ThreadingHTTPServer(("127.0.0.1", port), Handler))
            if port == 443:
                tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
                tls.load_cert_chain(cert, key)
                http.socket = tls.wrap_socket(http.socket, server_side=True)
            thread = Thread(target=http.serve_forever, daemon=True)
            thread.start()
            stack.callback(http.shutdown)
        yield lambda: docs.update({prefix + "metadata": json.dumps(metadata).encode()})
