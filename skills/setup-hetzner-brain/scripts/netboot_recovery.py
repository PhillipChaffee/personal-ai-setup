"""Verify encrypted recovery copies on the owner's Mac before sending an erase receipt."""
from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager, contextmanager, nullcontext
import fcntl
import hashlib
import hmac
import ipaddress
import json
import os
from pathlib import Path
import re
import secrets
import socket
import socketserver
import stat
import subprocess
import sys
import tempfile
import threading
import time
from typing import Any

import hetzner
import installer_console


Ledger = dict[str, Any]
OFFER = b"BRAIN-NETBOOT/1 "
ACK = b"BRAIN-ACCEPTED/1 "
AGE = b"age-encryption.org/v1\n"


def require(ok: object, message: str) -> None:
    if not ok:
        raise SystemExit(message)


def age(args: list[str], data: bytes) -> bytes:
    try:
        result = subprocess.run(["age", *args], input=data, capture_output=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        raise SystemExit("Could not run age to verify recovery.") from None
    require(result.returncode == 0, "Recovery encryption or decryption failed.")
    return result.stdout


def preflight(identity: Path, recipient: str) -> None:
    """Prove local decryption with the intended public recipient before purchase."""
    require(identity.is_absolute() and identity.is_file(), "Choose a readable age identity file.")
    require(re.fullmatch(r"age1[023456789acdefghjklmnpqrstuvwxyz]{58}", recipient),
            "Choose a native age public recipient.")
    challenge = secrets.token_bytes(32)
    sealed = age(["-r", recipient], challenge)
    require(age(["-d", "-i", str(identity)], sealed) == challenge,
            "The recovery identity did not verify.")


def private_read(path: Path, limit: int) -> bytes:
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as source:
            status = os.fstat(fd)
            require(stat.S_ISREG(status.st_mode) and status.st_uid == os.getuid()
                    and stat.S_IMODE(status.st_mode) == 0o600 and status.st_size <= limit,
                    "Expected an owner-only regular recovery or ledger file.")
            return source.read(limit + 1)
    except OSError:
        raise SystemExit("Could not read the private recovery or ledger file.") from None


def sync_directory(directory: Path) -> None:
    fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def save_copy(path: Path, ciphertext: bytes) -> None:
    # Link a complete, synced mode-0600 file exclusively. A retry can reuse its bytes.
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".brain-age-") as tmp:
        tmp.write(ciphertext)
        tmp.flush()
        os.fsync(tmp.fileno())
        try:
            os.link(tmp.name, path)
        except FileExistsError:
            pass
    sync_directory(path.parent)
    require(private_read(path, 4096) == ciphertext,
            "The selected file already holds different data. Choose a new backup path.")


def decrypt_saved(path: Path, identity: Path) -> dict[str, Any]:
    plain = age(["-d", "-i", str(identity)], private_read(path, 4096))
    try:
        fields = json.loads(plain)
    except (ValueError, UnicodeError):
        raise SystemExit("Invalid encrypted recovery payload.") from None
    require(isinstance(fields, dict), "Invalid recovery format.")
    return dict(fields)


def check_scope(ledger: Ledger, server: int) -> None:
    require(ledger.get("method") == "terraform-netboot" and ledger.get("stage") == "created"
            and type(server) is int and server > 0 and ledger.get("server_id") == server
            and re.fullmatch("[a-z0-9][a-z0-9-]{0,47}", ledger.get("run_id", "")),
            "Expected the created stage of the recorded Terraform run and server.")


def check_live(ledger: Ledger, server: int) -> None:
    check_scope(ledger, server)
    require(os.getenv("HCLOUD_TOKEN") and not os.getenv("HCLOUD_CONTEXT"),
            "Use the Terraform run's HCLOUD_TOKEN project.")
    binding = hmac.digest(hetzner.project_key(), ("terraform-netboot:" + ledger["run_id"]).encode(),
                          "sha256").hex()
    require(hmac.compare_digest(binding, ledger["project_binding"]), "The recorded project changed.")
    vm = hetzner.hcloud("api", f"/servers/{server}")["server"]
    net = vm["public_net"]
    firewall = ledger["firewall_id"]
    require(type(firewall) is int and firewall > 0 and vm["id"] == server and vm["status"] == "running"
            and vm["labels"].get("brain-run") == ledger["run_id"] and vm["volumes"] == []
            and vm["server_type"]["name"] == ledger["server_type"] == "cpx42"
            and vm["location"]["name"] == ledger["location"] == "hel1"
            and ipaddress.IPv4Address(net["ipv4"]["ip"]) == ipaddress.IPv4Address(ledger["ipv4"])
            and ipaddress.IPv6Network(net["ipv6"]["ip"]) == ipaddress.IPv6Network(ledger["ipv6_network"])
            and net["firewalls"] == [{"id": firewall, "status": "applied"}],
            "Live server, addresses, volumes or firewall differ from the run.")
    fw = hetzner.hcloud("api", f"/firewalls/{firewall}")["firewall"]
    require(fw["id"] == firewall and fw["labels"].get("brain-run") == ledger["run_id"]
            and fw["rules"] == [], "The recorded firewall no longer denies inbound traffic.")


def recover(ledger: Ledger, run: Path, server: int, backup: Path, read: Callable[[], bytes],
            submit: Callable[[str], None], consent: Callable[[str, int], bool],
            recheck: Callable[[], None], *,
            finalize: Callable[[str, int], AbstractContextManager[None]] = lambda *_: nullcontext()
            ) -> tuple[str, int]:
    check_scope(ledger, server)
    frame = read()
    require(len(frame) <= 4096 and frame.startswith(OFFER), "Expected the live installer recovery QR.")
    # A fixed-width commitment to the live inventory leaves room for the sealed
    # credentials at the maximum supported serial length on the 1280x800 console.
    binding, cipher = frame[len(OFFER):len(OFFER)+32], frame[len(OFFER)+32:]
    require(cipher.startswith(AGE), "Incomplete encrypted recovery frame.")
    require(backup.is_absolute() and not backup.resolve().is_relative_to(run.resolve()),
            "Choose a separate backup file outside the run directory.")
    identity = Path(ledger["identity_file"])
    require(identity.is_absolute() and identity.is_file(), "The owner's recovery identity is unavailable.")
    primary = run / ("recovery-" + hashlib.sha256(cipher).hexdigest() + ".age")
    save_copy(primary, cipher)
    payload = decrypt_saved(primary, identity)
    keys = ("run_id", "server_id", "disk_serial", "disk_bytes")
    require(set(payload) == set(keys) | {"version", "luks_password", "admin_password", "receipt"}
            and type(payload["version"]) is int and payload["version"] == 1
            and payload["run_id"] == ledger["run_id"] and type(payload["server_id"]) is int
            and payload["server_id"] == server
            and all(isinstance(payload[k], str) and re.fullmatch("[a-f0-9]{48}", payload[k])
                    for k in ("luks_password", "admin_password"))
            and payload["luks_password"] != payload["admin_password"]
            and isinstance(payload["receipt"], str) and re.fullmatch("[a-f0-9]{40}", payload["receipt"]),
            "The saved recovery material differs from the live disk or installer.")
    inventory = json.dumps([payload[k] for k in keys], separators=(",", ":")).encode()
    serial, size = payload["disk_serial"], payload["disk_bytes"]
    require(hashlib.sha256(inventory).digest() == binding and isinstance(serial, str)
            and re.fullmatch(r"[0-9A-Za-z_.:-]{1,128}", serial) and type(size) is int and size > 0
            and ledger.get("disk_serial", serial) == serial and ledger.get("disk_bytes", size) == size,
            "Live disk differs from the saved recovery material or recorded disk.")
    save_copy(backup, cipher)
    require(not primary.samefile(backup) and decrypt_saved(backup, identity) == payload,
            "The separate backup failed verification.")
    require(consent(serial, size), "Disk erasure declined. No receipt submitted.")
    with finalize(serial, size):
        recheck()
        require(read() == frame, "The live installer session changed during recovery.")
        submit(payload["receipt"])
        expected = ACK + hashlib.sha256(frame).hexdigest().encode()
        deadline = time.monotonic() + 12
        while time.monotonic() < deadline:
            try:
                observed = read()
            except SystemExit:
                observed = b""  # The guest can be in the middle of repainting its QR.
            if observed == expected:
                return serial, size
            require(observed in (frame, b""), "A different installer session answered.")
            time.sleep(.2)
        raise SystemExit("Receipt acceptance unconfirmed. Inspect this run before retrying.")


def load_ledger(run: Path) -> Ledger:
    status = run.lstat()
    require(stat.S_ISDIR(status.st_mode) and status.st_uid == os.getuid()
            and stat.S_IMODE(status.st_mode) == 0o700, "Choose the private run directory.")
    fields = json.loads(private_read(run / "ledger.json", 1_000_000))
    require(isinstance(fields, dict), "Unrecognized run ledger.")
    return dict(fields)


@contextmanager
def exclusive(path: Path) -> Iterator[None]:
    fd = os.open(path, os.O_CREAT | os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    try:
        require(stat.S_ISREG(os.fstat(fd).st_mode), "Expected a regular lock file.")
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise SystemExit("Another operation owns this run. Resume after it finishes.") from None
        yield
    finally:
        os.close(fd)


@contextmanager
def approval(run: Path, original: Ledger, serial: str, size: int) -> Iterator[None]:
    with exclusive(run / "run.lock"):
        current = load_ledger(run)
        require(current == original, "The project ledger changed during recovery.")
        check_scope(current, original["server_id"])
        yield
        current.update(stage="disk-approved", disk_serial=serial, disk_bytes=size)
        with tempfile.NamedTemporaryFile(dir=run, prefix=".ledger-", delete=False) as tmp:
            try:
                tmp.write(json.dumps(current, indent=2).encode() + b"\n")
                tmp.flush()
                os.fsync(tmp.fileno())
                os.replace(tmp.name, run / "ledger.json")
                sync_directory(run)
            finally:
                Path(tmp.name).unlink(missing_ok=True)


def request(path: Path, operation: bytes) -> dict[str, str]:
    with socket.socket(socket.AF_UNIX) as client:
        client.settimeout(25)
        client.connect(str(path))
        client.sendall(operation + b"\n")
        with client.makefile("rb") as output:
            answer = json.loads(output.readline(65536))
    require(isinstance(answer, dict) and answer.get("ok") is True, "The live project check failed.")
    return dict(answer["result"])


def launch_recovery(run: Path, server: int, launch: Callable[[list[str]], None]) -> None:
    """Keep the cloud token in the caller. The owner window gets a scoped console grant."""
    run = run.absolute()
    ledger = load_ledger(run)
    check_live(ledger, server)

    class Broker(socketserver.StreamRequestHandler):
        def handle(self) -> None:
            self.connection.settimeout(5)
            try:
                op = self.rfile.readline(16)
                require(op in (b"console\n", b"verify\n"), "Unknown console operation.")
                require(load_ledger(run) == ledger, "The run changed while the prompt was open.")
                check_live(ledger, server)
                result = (hetzner.hcloud("server", "request-console", server) if op == b"console\n"
                          else {})
                answer = dict(ok=True, result=result)
            except (SystemExit, OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
                answer = dict(ok=False, result={})
            self.wfile.write(json.dumps(answer).encode() + b"\n")

    with exclusive(run / "recovery.lock"), tempfile.TemporaryDirectory(prefix="brain-rpc-") as directory:
        sock = Path(directory) / "grant"
        with socketserver.UnixStreamServer(str(sock), Broker) as service:
            sock.chmod(0o600)
            worker = threading.Thread(target=service.serve_forever, daemon=True)
            worker.start()
            try:
                launch([sys.executable, "-B", str(Path(__file__).resolve()), str(run),
                        str(server), str(sock)])
            finally:
                service.shutdown()
                worker.join()
    result = load_ledger(run)
    require(result.get("stage") == "disk-approved" and result["run_id"] == ledger["run_id"]
            and result["server_id"] == server, "Disk approval has not been recorded.")


def owner_prompt(run: Path, server: int, socket_path: Path) -> None:
    require(sys.platform == "darwin" and sys.stdin.isatty() and sys.stdout.isatty()
            and os.tcgetpgrp(sys.stdin.fileno()) == os.getpgrp(),
            "Use the owner's foreground Mac Terminal.")
    ledger = load_ledger(run)
    check_scope(ledger, server)
    destination = input("Full path for the separate encrypted backup (outside this run): ").strip()
    backup = Path(destination).expanduser()

    def consent(serial: str, size: int) -> bool:
        print(f"Run {ledger['run_id']} on server {server}. Disk {serial}, {size} bytes.")
        print(f"Verified both encrypted copies. Separate backup: {backup}")
        return input(f"To erase this disk type ERASE {serial}: ") == f"ERASE {serial}"

    def recheck() -> None:
        request(socket_path, b"verify")

    with installer_console.connection(request(socket_path, b"console")) as console:
        def submit(value: str) -> None:
            for char in value:
                console.press(ord(char))
            console.press(65293)
        recover(ledger, run, server, backup, lambda: installer_console.read_qr(console),
                submit, consent, recheck, finalize=lambda s, n: approval(run, ledger, s, n))
    print("Installer accepted the receipt for the confirmed disk.")


if __name__ == "__main__":
    try:
        require(len(sys.argv) == 4, "Use mac_prompt.py recover-netboot RUN_DIR SERVER_ID.")
        owner_prompt(Path(sys.argv[1]), int(sys.argv[2]), Path(sys.argv[3]))
    except (OSError, ValueError, TypeError, KeyError, EOFError, subprocess.SubprocessError):
        sys.exit("Private recovery interrupted. Inspect the saved copies and run stage.")
