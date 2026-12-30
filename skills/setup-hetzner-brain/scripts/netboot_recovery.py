"""Verify encrypted recovery copies on the owner's Mac before sending an erase receipt."""
from collections.abc import Callable, Iterator
from contextlib import contextmanager
import fcntl
import hashlib
import hmac
import ipaddress
import json
import os
from pathlib import Path
import re
import secrets
import select
import socket
import socketserver
import stat
import subprocess
import sys
import tempfile
import termios
import threading
import time
from typing import Any

import hetzner
import installer_console
import mac_prompt


Ledger = dict[str, Any]
WAIT_SECONDS = 20 * 60
OFFER = b"BRAIN-NETBOOT/1 "
ACK = b"BRAIN-ACCEPTED/1 "
AGE = b"age-encryption.org/v1\n"


def require(ok: object, message: str) -> None:
    if not ok:
        raise SystemExit(message)


def age(args: list[str], data: bytes) -> bytes:
    try:
        result = subprocess.run(["age", *args], input=data, capture_output=True, timeout=30,
                                env={"PATH": os.environ["PATH"]})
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
    require(ledger.get("write_pending") is None, "Reconcile the pending cloud write before disk recovery.")
    require(ledger.get("method") == "terraform-netboot" and ledger.get("stage") in ("created", "receipt-pending")
            and type(server) is int and server > 0 and ledger.get("server_id") == server
            and re.fullmatch("[a-z0-9][a-z0-9-]{0,47}", ledger.get("run_id", "")),
            "Expected a created or pending recovery run for this recorded server.")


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


def inventory_binding(ledger: Ledger, serial: str, size: int) -> bytes:
    public = [ledger["run_id"], ledger["server_id"], serial, size, ledger["recipient"]]
    return hashlib.sha256(json.dumps(public, separators=(",", ":")).encode()).digest()


def checked_payload(primary: Path, identity: Path, ledger: Ledger, binding: bytes) -> Ledger:
    payload = decrypt_saved(primary, identity)
    keys = ("run_id", "server_id", "disk_serial", "disk_bytes")
    require(set(payload) == set(keys) | {"version", "luks_password", "admin_password", "receipt"}
            and type(payload["version"]) is int and payload["version"] == 1
            and payload["run_id"] == ledger["run_id"] and type(payload["server_id"]) is int
            and payload["server_id"] == ledger["server_id"]
            and all(isinstance(payload[k], str) and re.fullmatch("[a-f0-9]{48}", payload[k])
                    for k in ("luks_password", "admin_password"))
            and payload["luks_password"] != payload["admin_password"]
            and isinstance(payload["receipt"], str) and re.fullmatch("[a-f0-9]{40}", payload["receipt"]),
            "The saved recovery material differs from the live disk or installer.")
    serial, size = payload["disk_serial"], payload["disk_bytes"]
    require(isinstance(serial, str) and re.fullmatch(r"[0-9A-Za-z_.:-]{1,128}", serial)
            and type(size) is int and size > 0 and inventory_binding(ledger, serial, size) == binding
            and ledger.get("disk_serial", serial) == serial and ledger.get("disk_bytes", size) == size,
            "Live disk or recipient differs from the saved recovery material or recorded disk.")
    return payload


def verify_copies(primary: Path, backup: Path, identity: Path, cipher: bytes,
                  payload: Ledger) -> list[tuple[int, int]]:
    copies = []
    for path in (primary, backup):
        require(private_read(path, 4096) == cipher and decrypt_saved(path, identity) == payload,
                "Recovery copy changed or could not be decrypted.")
        try:
            status = path.lstat()
        except OSError:
            raise SystemExit("Recovery copy is unavailable.") from None
        copies.append((status.st_dev, status.st_ino))
    require(copies[0] != copies[1], "Choose two independent encrypted files.")
    return copies


def wait_ack(read: Callable[[], bytes], frame: bytes, expected: bytes) -> None:
    deadline = time.monotonic() + 12
    while time.monotonic() < deadline:
        try:
            observed = read()
        except SystemExit:
            observed = b""  # Guest can be repainting while it rechecks the live disk.
        if observed == expected:
            return
        require(observed in (frame, b""), "Another session answered. Inspect the pending run.")
        time.sleep(.2)
    raise SystemExit("Receipt acceptance unconfirmed. Inspect the pending run before retrying.")


def owner_identity(ledger: Ledger) -> Path:
    identity = Path(ledger["identity_file"])
    require(identity.is_absolute() and identity.is_file(), "The owner's recovery identity is unavailable.")
    return identity


def offer_parts(frame: bytes) -> tuple[bytes, bytes]:
    require(len(frame) <= 4096 and frame.startswith(OFFER), "Expected the live installer recovery QR.")
    binding, cipher = frame[len(OFFER):len(OFFER)+32], frame[len(OFFER)+32:]
    require(cipher.startswith(AGE), "Incomplete encrypted recovery frame.")
    return binding, cipher


def poll_delay(deadline: float) -> float:
    remaining = deadline - time.monotonic()
    require(remaining > 0, "Installation wait expired. Inspect the original run before resuming.")
    return min(15.0, remaining)


def confirm_disk(offer: Ledger, refresh: Callable[[], None]) -> bool:
    """Only an empty line from the foreground owner after the disk is displayed permits erasure."""
    mac_prompt.require_owner_tty()
    fd = sys.stdin.fileno()
    print(json.dumps(offer, indent=2), flush=True)
    deadline = time.monotonic() + WAIT_SECONDS
    # Consume only complete blank lines. Flushing here could turn a partial cancellation into approval.
    warned = False
    while select.select([fd], [], [], 0)[0]:
        poll_delay(deadline)
        if os.read(fd, 1) != b"\n":
            termios.tcflush(fd, termios.TCIFLUSH)
            raise SystemExit("Disk erasure cancelled by earlier input. No receipt submitted.")
        if not warned:
            print("Ignored early Return. Review the disk above and wait for the erase prompt.", flush=True)
            warned = True
    print("Press Return to ERASE this disk and install Ubuntu. Type anything else and Return to cancel.", flush=True)
    while not select.select([fd], [], [], poll_delay(deadline))[0]:
        poll_delay(deadline)
        refresh()
    poll_delay(deadline)
    mac_prompt.require_owner_tty()
    if os.read(fd, 2) != b"\n" or select.select([fd], [], [], 0)[0]:
        termios.tcflush(fd, termios.TCIFLUSH)
        raise SystemExit("Disk erasure declined or interrupted. No receipt submitted.")
    print("Disk confirmation received. Rechecking the disk and both recovery copies.", flush=True)
    return True


def inspect_disk(run: Path, ledger: Ledger, frame: bytes) -> Ledger:
    binding, cipher = offer_parts(frame)
    digest = hashlib.sha256(frame).hexdigest()
    require(ledger["stage"] != "receipt-pending" or digest == ledger["offer_sha256"],
            "The current offer differs from the pending receipt.")
    with tempfile.NamedTemporaryFile(dir=run) as tmp:
        tmp.write(cipher)
        tmp.flush()
        payload = checked_payload(Path(tmp.name), owner_identity(ledger), ledger, binding)
    return dict(project=ledger["project"], run_id=ledger["run_id"], server_id=ledger["server_id"],
                disk_serial=payload["disk_serial"], disk_bytes=payload["disk_bytes"], offer_sha256=digest)


def recover(ledger: Ledger, run: Path, server: int, backup: Path, read: Callable[[], bytes],
            submit: Callable[[str], None], consent: Callable[[str, int], bool],
            recheck: Callable[[], None], *, expected_offer: str | None = None,
            lock_fd: int | None = None) -> tuple[str, int]:
    check_scope(ledger, server)
    require(backup.is_absolute() and not backup.resolve().is_relative_to(run.resolve()),
            "Choose a separate backup file outside the run directory.")
    identity = owner_identity(ledger)
    observed = read()
    pending = ledger["stage"] == "receipt-pending"
    if pending:
        require(re.fullmatch("[0-9a-f]{64}", ledger["recovery_sha256"])
                and ledger["backup_file"] == str(backup), "Inspect the recorded pending recovery copies.")
        primary = run / ("recovery-" + ledger["recovery_sha256"] + ".age")
        cipher = private_read(primary, 4096)
        binding = inventory_binding(ledger, ledger["disk_serial"], ledger["disk_bytes"])
        frame = OFFER + binding + cipher
    else:
        frame = observed
        binding, cipher = offer_parts(frame)
        primary = run / ("recovery-" + hashlib.sha256(cipher).hexdigest() + ".age")
    offer_hash = hashlib.sha256(frame).hexdigest()
    if expected_offer is not None:
        require(expected_offer == offer_hash, "The offer differs from the approved disk. Inspect it again before recovery.")
    recovery_hash = hashlib.sha256(cipher).hexdigest()
    ack = ACK + offer_hash.encode()
    if pending:
        require(offer_hash == ledger["offer_sha256"] and recovery_hash == ledger["recovery_sha256"]
                and observed in (frame, ack), "Unrecognized pending outcome. Inspect the installed guest.")
    else:
        save_copy(primary, cipher)
    payload = checked_payload(primary, identity, ledger, binding)
    serial, size = payload["disk_serial"], payload["disk_bytes"]
    if not pending:
        save_copy(backup, cipher)
    copies = verify_copies(primary, backup, identity, cipher, payload)
    if observed == frame:
        require(consent(serial, size), "Disk erasure declined. No receipt submitted.")
    with exclusive(run / "run.lock", lock_fd=lock_fd) as held:
        current = load_ledger(run)
        check_scope(current, server)
        require(current == ledger, "The project ledger changed during recovery.")
        recheck()
        require(verify_copies(primary, backup, identity, cipher, payload) == copies,
                "A saved recovery file was replaced during confirmation.")
        current_screen = observed if observed == ack else read()
        record = dict(ledger, stage="receipt-pending", disk_serial=serial, disk_bytes=size,
                      recovery_sha256=recovery_hash, offer_sha256=offer_hash, backup_file=str(backup))
        if not (pending and current_screen == ack):
            require(observed == current_screen == frame, "The live installer session changed during recovery.")
            if not pending:
                write_ledger(run, record)
                ledger.update(record)
            submit(payload["receipt"])
            wait_ack(read, frame, ack)
        verify_lock(run / "run.lock", held)
        require(load_ledger(run) == ledger, "The run changed while awaiting the receipt acknowledgment.")
        record["stage"] = "disk-approved"
        write_ledger(run, record)
        ledger.update(record)
    return serial, size


def disk_handoff(run: Path, ledger: Ledger, backup: Path | None, approval: str | None) -> None:
    """Take the recovery lock first. recover reacquires run.lock only for the final live checks and receipt."""
    server = ledger["server_id"]
    with exclusive(run / "recovery.lock"):
        require(load_ledger(run) == ledger, "The run changed before disk recovery.")
        check_live(ledger, server)
        with installer_console.connection(hetzner.hcloud("server", "request-console", server)) as console:
            if backup is None:
                with exclusive(run / "run.lock"):
                    require(load_ledger(run) == ledger, "The run changed during disk inspection.")
                    print(json.dumps(inspect_disk(run, ledger, installer_console.read_qr(console))))
                return
            if approval is None:
                raise SystemExit("Disk approval missing.")

            def recheck() -> None:
                check_live(ledger, server)

            def consent(serial: str, size: int) -> bool:
                offer = dict(project=ledger["project"], run_id=ledger["run_id"], server_id=server,
                             disk_serial=serial, disk_bytes=size, offer_sha256=approval)
                return confirm_disk(offer, recheck)

            recover(ledger, run, server, backup, lambda: installer_console.read_qr(console),
                    lambda value: installer_console.submit_recovery(console, value), consent, recheck,
                    expected_offer=approval)
    print("Installer accepted the receipt for the confirmed disk.")


def load_ledger(run: Path) -> Ledger:
    status = run.lstat()
    require(stat.S_ISDIR(status.st_mode) and status.st_uid == os.getuid()
            and stat.S_IMODE(status.st_mode) == 0o700, "Choose the private run directory.")
    fields = json.loads(private_read(run / "ledger.json", 1_000_000))
    require(isinstance(fields, dict), "Unrecognized run ledger.")
    return dict(fields)


def _acquire(fd: int) -> None:
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        raise SystemExit("Another operation owns this run. Resume after it finishes.") from None


def verify_lock(path: Path, lock_fd: int) -> None:
    """Prove the original description still exclusively locks the named regular file."""
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        status = os.fstat(fd)
        require(stat.S_ISREG(status.st_mode) and status.st_nlink == 1
                and os.path.samestat(status, os.fstat(lock_fd)), "The original run lock changed.")
        # A fresh reader must conflict. Only the actual holder may reaffirm its exclusive lock.
        try:
            fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except BlockingIOError:
            _acquire(lock_fd)
        else:
            raise SystemExit("The original run lock is no longer held.")
    finally:
        os.close(fd)


@contextmanager
def exclusive(path: Path, *, lock_fd: int | None = None) -> Iterator[int]:
    if lock_fd is not None:
        verify_lock(path, lock_fd)
        yield lock_fd
        return
    fd = os.open(path, os.O_CREAT | os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    try:
        require(stat.S_ISREG(os.fstat(fd).st_mode), "Expected a regular lock file.")
        _acquire(fd)
        yield fd
    finally:
        os.close(fd)


def write_ledger(run: Path, record: Ledger) -> None:
    with tempfile.NamedTemporaryFile(dir=run, prefix=".ledger-", delete=False) as tmp:
        try:
            tmp.write(json.dumps(record, indent=2).encode() + b"\n")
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
    """Keep the cloud token in the caller. The foreground prompt gets a scoped console grant."""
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
    require(sys.platform == "darwin", "Use the owner's Mac.")
    mac_prompt.require_owner_tty()
    ledger = load_ledger(run)
    check_scope(ledger, server)
    if ledger["stage"] == "receipt-pending":
        backup = Path(ledger["backup_file"])
    else:
        backup = Path(input("Full path for the separate encrypted backup (outside this run): ").strip()).expanduser()

    def consent(serial: str, size: int) -> bool:
        print(f"Verified both encrypted copies. Separate backup: {backup}")
        offer = dict(project=ledger["project"], run_id=ledger["run_id"], server_id=server,
                     server_type=ledger["server_type"], location=ledger["location"],
                     disk_serial=serial, disk_bytes=size, attached_volumes=0)
        return confirm_disk(offer, recheck)

    def recheck() -> None:
        request(socket_path, b"verify")

    with installer_console.connection(request(socket_path, b"console")) as console:
        recover(ledger, run, server, backup, lambda: installer_console.read_qr(console),
                lambda value: installer_console.submit_recovery(console, value), consent, recheck)
    print("Installer accepted the receipt for the confirmed disk.")


if __name__ == "__main__":
    try:
        require(len(sys.argv) == 4, "Use mac_prompt.py recover-netboot RUN_DIR SERVER_ID.")
        owner_prompt(Path(sys.argv[1]), int(sys.argv[2]), Path(sys.argv[3]))
    except (OSError, ValueError, TypeError, KeyError, EOFError, subprocess.SubprocessError):
        sys.exit("Private recovery interrupted. Inspect the saved copies and run stage.")
