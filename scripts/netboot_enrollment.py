"""Join a new brain and identify its SSH endpoint through the authenticated console."""
from collections.abc import Callable
import hashlib
import json
from pathlib import Path
import re
import time
from typing import Any

import goose_server
import hetzner
import installer_console
import mac_prompt
import netboot_credentials as credentials
import netboot_recovery as recovery

Json = dict[str, Any]
require = recovery.require
RETURN = 65293


def marker(ledger: Json) -> Json:
    return {field: ledger[field] for field in ("run_id", "server_id", "disk_serial", "disk_bytes")}


def binding(ledger: Json) -> str:
    # Match the exact bytes written to /etc/brain-netboot.json by installer.finish.
    return hashlib.sha256(json.dumps(marker(ledger)).encode()).hexdigest()[:32]


def require_initial(ledger: Json) -> None:
    require(ledger["method"] == "terraform-netboot" and ledger["stage"] == "disk-approved"
            and type(ledger["server_id"]) is int and ledger["server_id"] > 0
            and ledger.get("write_pending") is None
            and not any(key in ledger for key in ("tailnet_ip", "tailnet_node_id", "ssh_pin", "tls_pin",
                                                 "pairing_sha256", "pending_ssh_qr")),
            "Expected initial enrollment on a disk-approved server. Preserve any existing console pins.")


def unchanged(console: installer_console.Console, frame: bytes) -> None:
    require(installer_console.read_qr(console) == frame, "The private console prompt changed. No input sent.")


def browser_qr(console: installer_console.Console, previous: bytes) -> bytes:
    console.press(RETURN)
    for _ in range(8):
        time.sleep(.4)
        try:
            current = installer_console.read_qr(console)
        except SystemExit:
            continue  # The console may still be repainting.
        if current != previous:
            return current
    raise SystemExit("Wait for the sign-in QR, then retry --browser.")


def submit(console: installer_console.Console, frame: bytes, recipient: str, key: str,
           begin: Callable[[], None], guard: Callable[[], None] | None) -> None:
    sealed = recovery.age(["-r", recipient], key.encode())
    require(sealed.startswith(recovery.AGE) and len(sealed) < 1024, "Could not seal the enrollment key.")
    unchanged(console, frame)
    begin()
    for char in sealed.hex():
        console.press(ord(char))
    if guard:
        require(installer_console.read_qr(console) == frame, "Enrollment prompt changed. Return withheld.")
        guard()
    console.press(RETURN)
    print("Encrypted enrollment submitted once. Wait for the SSH QR, then use verify-guest.")


def join_request(frame: bytes, ledger: Json) -> re.Match[str] | None:
    return re.fullmatch(rf"BRAIN-JOIN/1 {binding(ledger)} (age1[023456789acdefghjklmnpqrstuvwxyz]{{58}})",
                        frame.decode("ascii"))


def enroll(run: Path, ledger: Json, key: str | None, browser: bool, ask_key: bool = False,
           guard: Callable[[], None] | None = None) -> None:
    require_initial(ledger)
    attempts = ledger.get("enrollment_attempts", [])
    require(isinstance(attempts, list) and all(isinstance(d, str) and re.fullmatch("[0-9a-f]{64}", d)
                                               for d in attempts), "Check the recorded enrollment attempts.")

    def begin() -> None:
        require(recovery.load_ledger(run) == ledger, "The run changed during enrollment.")
        ledger["enrollment_attempts"] = [*attempts, digest]
        recovery.write_ledger(run, ledger)
        if guard:
            guard()

    if browser:
        require(key is None and not ask_key, "Unset TS_AUTHKEY and omit --ask-key before choosing --browser.")
        mac_prompt.require_owner_tty()
    elif key is not None:
        credentials.checked("TS_AUTHKEY", key)
    else:
        require(ask_key, "Supply a one-use TS_AUTHKEY privately, choose --ask-key or choose --browser.")
    with installer_console.connection(hetzner.hcloud("server", "request-console", ledger["server_id"])) as console:
        frame = installer_console.read_qr(console)
        request = join_request(frame, ledger)
        digest = hashlib.sha256(frame).hexdigest()
        if request:
            require(digest not in attempts, "Enrollment was attempted on this prompt. Inspect the guest privately.")
        if browser:
            if request:
                unchanged(console, frame)
                begin()
                frame = browser_qr(console, frame)
            require(frame.startswith(b"https://"), "Expected a private browser sign-in QR.")
            installer_console.show_login([frame.decode("ascii")])
            return
        if not request:
            raise SystemExit("Expected a fresh enrollment QR for this installed server.")
        if key is not None:
            submit(console, frame, request[1], key, begin, guard)
            return
    # The console may time out while the owner enters a key. Match the entire frame on a fresh connection.
    key = credentials.ask("TS_AUTHKEY")
    with installer_console.connection(hetzner.hcloud("server", "request-console", ledger["server_id"])) as console:
        submit(console, frame, request[1], key, begin, guard)


def parse_ssh(frame: bytes, ledger: Json) -> tuple[str, str, str, str]:
    offer = re.fullmatch(rf"BRAIN-SSH/1 {binding(ledger)} "
                         r"([0-9a-f]{16}) ([A-Za-z0-9]{1,32}) ([0-9.]{7,15}) ([A-Za-z0-9+/]{43})",
                         frame.decode("ascii"))
    if not offer:
        raise SystemExit("Expected an SSH QR for this installed server.")
    boot_tag, node, ip, pin = offer.groups()
    return boot_tag, node, ip, "SHA256:" + pin


def require_node(node: str, ip: str) -> None:
    require(isinstance(node, str) and re.fullmatch("[A-Za-z0-9]{1,32}", node), "Invalid Tailscale peer ID.")
    status = json.loads(goose_server.capture("tailscale", "status", "--json"))
    goose_server.require_peer(status, ip)
    matches = [peer for peer in status["Peer"].values()
               if peer.get("ID") == node or peer.get("HostName") == "ai-brain" and peer.get("Online") is True]
    require(len(matches) == 1 and matches[0].get("ID") == node, "Verify the exact peer on the Mac's tailnet.")


def ssh_offer(console: installer_console.Console, ledger: Json) -> tuple[bytes, str, str, str, str]:
    frame = installer_console.read_qr(console)
    boot_tag, node, ip, pin = parse_ssh(frame, ledger)
    require_node(node, ip)
    return frame, ip, pin, boot_tag, node
