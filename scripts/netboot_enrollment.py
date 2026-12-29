"""Join a new brain and identify its SSH endpoint through the authenticated console."""
import hashlib
import json
import re
import time
from typing import Any

import hetzner
import installer_console
import mac_desktop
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
            and ledger.get("write_pending") is None and not ledger.get("desktop_paired")
            and not any(key in ledger for key in ("tailnet_ip", "ssh_pin", "tls_pin", "pending_ssh_qr")),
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


def enroll(ledger: Json, key: str | None, browser: bool) -> None:
    require_initial(ledger)
    if browser:
        require(key is None, "Unset TS_AUTHKEY before choosing --browser.")
    else:
        require(key and re.fullmatch(r"tskey-auth-[A-Za-z0-9]{8,32}-[A-Za-z0-9_-]{20,128}", key),
                "Set a one-use TS_AUTHKEY privately or explicitly choose --browser.")
    with installer_console.connection(hetzner.hcloud("server", "request-console", ledger["server_id"])) as console:
        frame = installer_console.read_qr(console)
        if browser and frame.startswith(b"https://"):
            installer_console.open_login([frame.decode("ascii")])
        else:
            request = re.fullmatch(rf"BRAIN-JOIN/1 {binding(ledger)} (age1[023456789acdefghjklmnpqrstuvwxyz]{{58}})",
                                   frame.decode("ascii"))
            if not request:
                raise SystemExit("Expected a fresh enrollment QR for this installed server.")
            if key is not None:
                sealed = recovery.age(["-r", request[1]], key.encode())
                require(sealed.startswith(recovery.AGE) and len(sealed) < 1024, "Could not seal the enrollment key.")
                unchanged(console, frame)
                for char in sealed.hex():
                    console.press(ord(char))
                console.press(RETURN)
                print("Encrypted enrollment submitted once. Wait for the SSH QR, then use verify-guest.")
                return
            unchanged(console, frame)
            installer_console.open_login([browser_qr(console, frame).decode("ascii")])
        print("Approve only the expected ai-brain in your Mac browser.")


def ssh_offer(console: installer_console.Console, ledger: Json) -> tuple[bytes, str, str, str]:
    frame = installer_console.read_qr(console)
    offer = re.fullmatch(rf"BRAIN-SSH/1 {binding(ledger)} "
                         r"([0-9a-f]{16}) ([A-Za-z0-9]{1,32}) ([0-9.]{7,15}) ([A-Za-z0-9+/]{43})",
                         frame.decode("ascii"))
    if not offer:
        raise SystemExit("Expected an SSH QR for this installed server.")
    boot_tag, node, ip, pin = offer.groups()
    status = json.loads(mac_desktop.capture("tailscale", "status", "--json"))
    mac_desktop.require_peer(status, ip)
    matches = [peer for peer in status["Peer"].values()
               if peer.get("ID") == node or peer.get("HostName") == "ai-brain" and peer.get("Online") is True]
    require(len(matches) == 1 and matches[0].get("ID") == node and isinstance(matches[0].get("TailscaleIPs"), list)
            and matches[0]["TailscaleIPs"].count(ip) == 1, "Verify the exact peer on the Mac's tailnet.")
    return frame, ip, "SHA256:" + pin, boot_tag
