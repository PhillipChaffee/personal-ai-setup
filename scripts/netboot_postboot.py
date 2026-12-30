"""Unlock and verify one Terraform brain through its owner console and pinned SSH."""
import argparse
from collections.abc import Callable
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
import time
from typing import Any

SCRIPTS = Path(__file__).resolve().parents[1] / "skills/setup-hetzner-brain/scripts"
sys.path[:0] = [str(SCRIPTS), str(Path(__file__).resolve().parent)]
import hetzner  # noqa: E402
import installer_console  # noqa: E402
import mac_desktop  # noqa: E402
import mac_prompt  # noqa: E402
import netboot_credentials as credentials  # noqa: E402
import netboot_enrollment as enrollment  # noqa: E402
import netboot_recovery as recovery  # noqa: E402

Json = dict[str, Any]
require = recovery.require
STEPS = ("inspect-console", "inspect-disk", "recover", "power-on", "unlock-console", "unlock", "admin-password",
         "enroll", "verify-guest", "together", "desktop")
VERIFIED = ("installed", "setup-verified", "desktop-verified")
RECHECK_PENDING = "recheck-pending"
BOOTABLE = ("receipt-pending", "disk-approved", "unlock-required", RECHECK_PENDING, *VERIFIED)
SSH_PIN = r"SHA256:[A-Za-z0-9+/]{43}"


def read_copies(run: Path, ledger: Json) -> Json:
    identity = recovery.owner_identity(ledger)
    fingerprint = ledger["recovery_sha256"]
    require(re.fullmatch("[0-9a-f]{64}", fingerprint), "Invalid recorded recovery fingerprint.")
    primary = run / ("recovery-" + fingerprint + ".age")
    backup = Path(ledger["backup_file"])
    require(backup.is_absolute() and not backup.resolve().is_relative_to(run), "Select the recorded separate backup.")
    cipher = recovery.private_read(primary, 4096)
    binding = recovery.inventory_binding(ledger, ledger["disk_serial"], ledger["disk_bytes"])
    require(hashlib.sha256(cipher).hexdigest() == fingerprint and
            hashlib.sha256(recovery.OFFER + binding + cipher).hexdigest() == ledger["offer_sha256"],
            "Recovery ciphertext or offer differs from the original receipt.")
    payload = recovery.checked_payload(primary, identity, ledger, binding)
    recovery.verify_copies(primary, backup, identity, cipher, payload)
    return payload


def awaiting_unlock(ledger: Json) -> bool:
    return (ledger.get("method") == "terraform-netboot" and ledger.get("stage") in ("disk-approved", "unlock-required")
            and type(ledger.get("server_id")) is int and ledger["server_id"] > 0
            and ledger.get("write_pending") is None and ledger.get("boot_id") is None and "pending_ssh_qr" not in ledger)


def require_boot_target(ledger: Json) -> None:
    require(awaiting_unlock(ledger), "Expected the approved disk or a fresh boot of the original server.")
    if ledger["stage"] == "disk-approved":
        enrollment.require_initial(ledger)
    else:
        endpoint(None, None, ledger)


def inspect_console(run: Path, ledger: Json) -> str:
    """Classify a single complete frame. Each active step must verify its own prompt again."""
    require(ledger.get("power") == "running", "Wait for the running server. Check status.")
    stage = ledger["stage"]
    if stage == "created":
        recovery.check_scope(ledger, ledger["server_id"])
    else:
        require_boot_target(ledger)
    with installer_console.connection(hetzner.hcloud("server", "request-console", ledger["server_id"])) as console:
        if console.size in ((720, 400), (1024, 768)):
            return "waiting"
        pixels = console.frame(800, complete=True)
        frame = installer_console.decode_qr(console.size, pixels, allow_blank=True)
        if not frame:
            if (stage != "created" and ledger.get("unlock_console") == "armed"
                    and installer_console.unlock_prompt(console.size, pixels)):
                return "unlock"
            return "waiting"
        if stage == "created":
            recovery.inspect_disk(run, ledger, frame)
            return "offer"
        if stage != "disk-approved" or frame.startswith(b"https://"):
            return "waiting"
        require(frame.isascii(), "Unrecognized first-boot QR. Inspect the private console.")
        if enrollment.join_request(frame, ledger):
            return "join"
        _, _, ip, pin = enrollment.parse_ssh(frame, ledger)
        endpoint(ip, pin, ledger)
        return "ssh"


def unlock_console(run: Path, ledger: Json, guard: Callable[[], None] | None = None) -> None:
    # Echo is disabled. Pixels alone cannot distinguish an empty input buffer from a partial attempt.
    require(ledger.get("power") == "running" and ledger.get("unlock_console") == "armed",
            "Use --step unlock manually unless this run just powered on the approved disk without an earlier attempt.")
    require_boot_target(ledger)
    password = read_copies(run, ledger)["luks_password"]
    try:
        with installer_console.connection(hetzner.hcloud("server", "request-console", ledger["server_id"])) as console:
            for sample in range(2):
                if sample:
                    time.sleep(.25)
                require(installer_console.unlock_prompt(console.size, console.frame(800, complete=True)),
                        "Expected the Ubuntu brain-crypt unlock prompt. Inspect the console or use --step unlock manually.")
            require(recovery.load_ledger(run) == ledger, "The run changed during console verification.")
            ledger["unlock_console"] = "attempted"
            recovery.write_ledger(run, ledger)
            if guard:
                guard()
            for char in password:
                console.press(ord(char))
            if guard:
                guard()
            console.press(enrollment.RETURN)
    except (OSError, KeyboardInterrupt, SystemExit):
        if ledger.get("unlock_console") == "attempted":
            raise SystemExit("Unlock outcome uncertain. Inspect the private console and use --step unlock manually.") from None
        raise
    print("Unlock submitted once. Confirm the running guest with verify-guest.")


def reveal(run: Path, server: int, field: str) -> None:
    require(sys.stdin.isatty() and sys.stdout.isatty() and os.tcgetpgrp(sys.stdin.fileno()) == os.getpgrp(),
            "Use the owner's foreground private Terminal.")
    ledger = recovery.load_ledger(run)
    require(ledger.get("method") == "terraform-netboot" and ledger.get("server_id") == server
            and ledger.get("stage") in BOOTABLE and ledger.get("write_pending") is None,
            "Select the original active Terraform run.")
    require(field in ("unlock", "admin-password"), "Unknown recovery field.")
    unlocking = field == "unlock"
    description = ("the encrypted-root passphrase prompt" if unlocking else "a brainadmin login or sudo prompt")
    print(f"Open the authenticated console for server {server} in {ledger['project']}.")
    print(f"Check that it displays {description}. Cancel on a shell, installer or unrecognized screen.")
    require(input(f"Type SHOW {server} to read just the {field} value: ") == f"SHOW {server}", "Cancelled.")
    payload = read_copies(run, ledger)
    print("\x1b[?1049h", end="", flush=True)
    try:
        print(payload["luks_password" if unlocking else "admin_password"])
        input("Type it only at the recognized private prompt. Press Return here to finish. ")
    finally:
        print("\x1b[2J\x1b[?1049l", end="", flush=True)


def endpoint(ip: str | None, pin: str | None, ledger: Json) -> tuple[str, str]:
    ip, pin = ip or ledger.get("tailnet_ip"), pin or ledger.get("ssh_pin")
    require(ip and pin and re.fullmatch(SSH_PIN, pin),
            "Supply --ip and --ssh-pin observed on this server's authenticated console.")
    address = ipaddress.IPv4Address(ip)
    require(address in ipaddress.ip_network("100.64.0.0/10") and str(address) == ip
            and ledger.get("tailnet_ip", ip) == ip and ledger.get("ssh_pin", pin) == pin,
            "Tailnet address or SSH fingerprint differs from the console-bound endpoint.")
    return str(address), str(pin)


def pinned_ssh(ip: str, pin: str, public: Path, command: str) -> list[str]:
    return [sys.executable, "-IB", str(SCRIPTS / "mac_ssh.py"), "--identity-public", str(public),
            ip, pin, "sudo -kS -p '' " + command]


def ssh(ip: str, pin: str, public: Path, command: str, password: str) -> str:
    result = subprocess.run(pinned_ssh(ip, pin, public, command), input=password + "\n", capture_output=True,
                            text=True, env=mac_desktop.child_env(), timeout=120)
    require(result.returncode == 0, "Pinned SSH, administrator login or guest check failed. Inspect the private console.")
    return result.stdout


def prove(ledger: Json, facts: Json, ip: str) -> None:
    marker = enrollment.marker(ledger)
    require(facts["marker"] == marker and all(type(facts["marker"][k]) is type(v) for k, v in marker.items())
            and type(facts["complete"]) is bool
            and facts["instance"] == facts["dmi"] == str(ledger["server_id"])
            and (facts["os"], facts["version"], facts["arch"], facts["hostname"]) ==
                ("ubuntu", "24.04", "x86_64", "ai-brain")
            and facts["ip"] == ip and facts["ssh_listeners"] == [ip + ":22"] and facts["storage"] is True and re.fullmatch(
                r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", facts["boot_id"]),
            "The observed Ubuntu guest, storage check or installed identity differs.")
    tree = facts["root"]
    for kind in ("lvm", "crypt", "part"):
        require(isinstance(tree, list) and len(tree) == 1 and tree[0]["type"] == kind, "Unexpected root ancestry.")
        tree = tree[0].get("children")
    require(isinstance(tree, list) and len(tree) == 1 and tree[0]["type"] == "disk"
            and not tree[0].get("children") and tree[0]["serial"] == marker["disk_serial"]
            and type(tree[0]["size"]) is int and tree[0]["size"] == marker["disk_bytes"],
            "The mounted root is on a different physical disk.")


def begin_recheck(run: Path, ledger: Json, step: str) -> None:
    if (step in ("verify-guest", "together", "desktop") and not ledger.get("write_pending")
            and ledger["stage"] in (*VERIFIED, "unlock-required")):
        if ledger["stage"] == "desktop-verified" and "desktop_pairing_sha256" not in ledger:
            ledger.setdefault("desktop_paired", True)
        # Retain the pinned endpoint and original disk receipt. The next boot ID
        # becomes current only after fresh, successful guest and storage proof.
        if ledger.get("boot_id"):
            ledger["last_verified_boot"] = ledger["boot_id"]
        ledger.update(stage=RECHECK_PENDING, boot_id=None)
        recovery.write_ledger(run, ledger)


def require_console_prompt(facts: Json) -> None:
    require(facts["setup"] in ("activating", "active") and facts["complete"] is False,
            "Expected the original first-boot prompt. Check the private console.")


def record_guest(run: Path, ledger: Json, ip: str, pin: str, public: Path, password: str,
                 pending_qr: tuple[str, str, str] | None = None, *, manual: bool = False,
                 expected_boot: str | None = None) -> Json:
    if "tailnet_node_id" in ledger:
        enrollment.require_node(ledger["tailnet_node_id"], ip)
    collector = Path(__file__).with_name("netboot_guest.py").read_text()
    facts = json.loads(ssh(ip, pin, public, "python3 -I -c " + shlex.quote(collector), password))
    prove(ledger, facts, ip)
    require(facts["boot_id"] != ledger.get("retired_boot_id"),
            "The guest still reports the boot observed before power-off. Verify the current boot.")
    require(expected_boot is None or facts["boot_id"] == expected_boot,
            "The installed guest rebooted. Verify this boot before continuing.")
    if pending_qr:
        require_console_prompt(facts)
        digest, boot_tag, node = pending_qr
        # Match the guest's sha256sum of /proc/sys/kernel/random/boot_id, including its newline.
        require(hashlib.sha256((facts["boot_id"] + "\n").encode()).hexdigest()[:16] == boot_tag,
                "The console and pinned SSH guest report different boots.")
        pending = {"sha256": digest, "boot_id": facts["boot_id"]}
        ledger.update(stage=RECHECK_PENDING, boot_id=None, pending_ssh_qr=pending, tailnet_node_id=node)
    else:
        if "pending_ssh_qr" in ledger and not manual:
            pending = ledger["pending_ssh_qr"]
            require(isinstance(pending, dict) and isinstance(pending.get("sha256"), str)
                    and re.fullmatch("[a-f0-9]{64}", pending["sha256"]),
                    "Check the previously recorded console identity.")
            require(pending.get("boot_id") == facts["boot_id"],
                    "The guest rebooted. Confirm --ip and --ssh-pin independently and use verify-guest.")
            if facts["setup"] != "inactive":
                return dict(facts)
        ledger.pop("pending_ssh_qr", None)
        ledger.pop("unlock_console", None)
        ledger.update(stage="installed", boot_id=facts["boot_id"])
    ledger.update(tailnet_ip=ip, ssh_pin=pin, last_verified_boot=facts["boot_id"])
    recovery.write_ledger(run, ledger)
    return dict(facts)


def verify_console(run: Path, ledger: Json, public: Path, password: str,
                   refresh: Callable[[], None] | None = None) -> Json:
    """Save the proven endpoint before Return. An interrupted run can finish this prompt only."""
    pending = ledger.get("pending_ssh_qr")
    if "pending_ssh_qr" in ledger:
        ip, pin = endpoint(None, None, ledger)
        facts = record_guest(run, ledger, ip, pin, public, password)
        if facts["setup"] == "inactive":
            return facts
        require_console_prompt(facts)
    with installer_console.connection(hetzner.hcloud("server", "request-console", ledger["server_id"])) as console:
        frame, address, fingerprint, boot_tag, node = enrollment.ssh_offer(console, ledger)
        ip, pin = endpoint(address, fingerprint, ledger)
        digest = hashlib.sha256(frame).hexdigest()
        require(not pending or pending["sha256"] == digest, "The pending console SSH identity changed.")
        # Console reconnection can span a reboot. Recheck after reading the offer.
        facts = record_guest(run, ledger, ip, pin, public, password, None if pending else (digest, boot_tag, node))
        if facts["setup"] == "inactive":
            return facts
        require_console_prompt(facts)
        if refresh:
            refresh()
        enrollment.unchanged(console, frame)
        console.press(enrollment.RETURN)
    for delay in (.25, .5, 1):
        time.sleep(delay)
        current = record_guest(run, ledger, ip, pin, public, password)
        if current["setup"] == "inactive":
            return current
    raise SystemExit("First boot has not exited. Check the console and resume verify-guest.")


def finish_setup(ip: str, pin: str, public: Path, password: str, facts: Json, api_key: str | None, ask_key: bool) -> None:
    require(facts["setup"] in ("inactive", "failed"),
            "The original first-boot service is still active. Finish or exit its private prompt.")
    key = "" if api_key is None else credentials.checked("TOGETHER_API_KEY", api_key)
    guard = Path(__file__).with_name("netboot_guest_setup.py").read_text()
    command = shlex.join(["flock", "-n", "/run/brain-netboot-setup.lock", "python3", "-I", "-c",
                          guard, facts["boot_id"], json.dumps(facts["marker"])])

    def attempt(value: str) -> int:
        frame = (password + "\nTOGETHER_API_KEY=" + value + "\n").encode()
        return subprocess.run(pinned_ssh(ip, pin, public, command), input=frame, env=mac_desktop.child_env(),
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=900).returncode

    status = attempt(key)
    if status == 78 and api_key is None and ask_key:
        status = attempt(credentials.ask("TOGETHER_API_KEY"))
    require(status != 78, "Supply TOGETHER_API_KEY privately or use --ask-key for this step.")
    require(status == 0, "Private setup stopped. Check the guest and first-boot service before retrying.")


CHECK_SETUP = """set -eu
test -f /opt/brain-setup/.complete
cd /opt/brain-setup/scripts
systemctl is-active --quiet brain-ssh
systemctl is-active --quiet goose-serve
bash check-together.sh --check-config >&2
bash check-brain.sh >&2
cat /proc/sys/kernel/random/boot_id
ss -H -ltn '( sport = :22 or sport = :3284 )' | awk '{print $4}'
openssl x509 -in /data/goose/config/tls/server.pem -noout -fingerprint -sha256"""


def verify_setup(ip: str, pin: str, public: Path, password: str, boot_id: str) -> str:
    lines = ssh(ip, pin, public, "bash -c " + shlex.quote(CHECK_SETUP), password).splitlines()
    require(lines and lines[0] == boot_id, "Guest boot changed during setup. Verify the current boot.")
    require(len(lines) == 4 and sorted(lines[1:-1]) == [ip + ":22", ip + ":3284"],
            "Check both private listeners before pairing.")
    tls = lines[-1].partition("=")[2].upper()
    require(re.fullmatch(r"(?:[A-F0-9]{2}:){31}[A-F0-9]{2}", tls), "Invalid installed Goose certificate.")
    return tls


def postboot(run: Path, ledger: Json, args: argparse.Namespace, *, expected_boot: str | None = None,
             refresh: Callable[[], None] | None = None) -> None:
    step, server = args.step, ledger["server_id"]
    if step == "inspect-console":
        print(inspect_console(run, ledger))
        return
    if step in ("inspect-disk", "recover"):
        recovery.check_scope(ledger, server)
        require(ledger.get("power") == "running", "Wait for the running installer.")
        return
    require(ledger["stage"] in BOOTABLE, "Confirm the recovery copies and disk before post-install resume.")
    if step == "power-on":
        read_copies(run, ledger)
        if ledger.get("power") == "off":
            hetzner.hcloud("server", "poweron", server, action=True)
            if awaiting_unlock(ledger) and "unlock_console" not in ledger:
                ledger["unlock_console"] = "armed"
                recovery.write_ledger(run, ledger)
            print(f"Power-on requested for server {server}. Recheck status and its private console.")
        else:
            require(ledger.get("power") == "running", "Wait for a settled server power state.")
            print(f"Server {server} is already running. Inspect its private console.")
        return
    require(ledger.get("power") == "running", "Wait for the running server. Inspect status before power-on.")
    if step == "unlock-console":
        unlock_console(run, ledger, refresh)
        return
    if step in ("unlock", "admin-password"):
        read_copies(run, ledger)
        if ledger.get("unlock_console") == "armed":
            ledger.pop("unlock_console")
            recovery.write_ledger(run, ledger)
        if sys.platform == "linux":
            reveal(run, server, step)
        else:
            require(sys.platform == "darwin", "Use the owner's Mac or Linux Terminal.")
            mac_prompt.launch([sys.executable, "-IB", str(Path(__file__).resolve()), str(run), str(server), step])
        return
    if step == "enroll":
        require(sys.platform == "darwin", "Authorize the console's ai-brain enrollment link privately on Linux.")
        read_copies(run, ledger)
        enrollment.enroll(run, ledger, args.ts_authkey, args.browser, args.ask_key, refresh)
        return
    verified_pairing = ledger.get("desktop_pairing_sha256")
    if step == "desktop" and ("desktop_paired" in ledger or "desktop_pairing_sha256" in ledger):
        require(ledger.get("desktop_paired") is True and all(ledger.get(k) for k in ("tailnet_ip", "ssh_pin", "tls_pin")),
                "Restore the verified Desktop pairing and its original endpoint.")
        if "desktop_pairing_sha256" in ledger:
            require(isinstance(verified_pairing, str) and re.fullmatch("[a-f0-9]{64}", verified_pairing),
                    "Invalid recorded Desktop pairing. Check the original run.")
    discover = (step == "verify-guest" and args.ip is None and args.ssh_pin is None
                and ("pending_ssh_qr" in ledger or "tailnet_ip" not in ledger and "ssh_pin" not in ledger))
    if discover:
        require(sys.platform == "darwin", "Use --ip and --ssh-pin from the authenticated console on Linux.")
        if "pending_ssh_qr" not in ledger:
            enrollment.require_initial(ledger)
    else:
        ip, pin = endpoint(args.ip, args.ssh_pin, ledger)
    password = read_copies(run, ledger)["admin_password"]
    public = run / "owner-ssh.pub"
    recovery.save_copy(public, (ledger["owner_ssh_public_key"] + "\n").encode())
    if discover:
        facts = verify_console(run, ledger, public, password, refresh)
    else:
        manual = step == "verify-guest" and bool(args.ip and args.ssh_pin)
        facts = record_guest(run, ledger, ip, pin, public, password, manual=manual, expected_boot=expected_boot)
        require("pending_ssh_qr" not in ledger, "Resume verify-guest to finish the first-boot prompt.")
    if step == "verify-guest":
        print(f"Verified installed Ubuntu and encrypted root on server {server} for boot {facts['boot_id']}.")
        return
    require(sys.platform == "darwin", "Use the Linux/manual setup and pairing instructions.")
    if step == "together" and not facts["complete"]:
        if refresh:
            refresh()
        finish_setup(ip, pin, public, password, facts, args.together_api_key, args.ask_key)
    if step == "desktop":
        require(facts["complete"] is True, "Verify the completed guest setup before pairing Desktop.")
    tls = verify_setup(ip, pin, public, password, facts["boot_id"])
    require(ledger.get("tls_pin", tls) == tls, "The installed TLS fingerprint changed. Preserve the pairing.")
    ledger.update(stage="setup-verified", tls_pin=tls)
    recovery.write_ledger(run, ledger)
    if step == "desktop":
        if refresh:
            refresh()
        profile = mac_desktop.PROFILE
        require(profile.is_file() and not profile.is_symlink(), "Initialize Desktop and inspect its settings.")
        if not any(mac_desktop.profile(profile.read_bytes()).get("externalGoosed", {}).values()):
            require(not ledger.get("desktop_paired"), "Restore the original verified Desktop pairing before retrying.")
            digest = mac_desktop.connect(ip, tls, pin, public, password=password)
        else:
            digest = mac_desktop.connect(ip, tls, verified_pairing=verified_pairing)
        ledger.setdefault("desktop_pairing_sha256", digest)
        ledger.update(stage="desktop-verified", desktop_paired=True)
        recovery.write_ledger(run, ledger)
    print(f"Run {ledger['run_id']}, server {server}, {ledger['stage']}. No model request made.")


if __name__ == "__main__":
    try:
        require(len(sys.argv) == 4, "Use the private unlock or admin-password step.")
        reveal(Path(sys.argv[1]), int(sys.argv[2]), sys.argv[3])
    except (EOFError, OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError):
        sys.exit("Private recovery display interrupted.")
