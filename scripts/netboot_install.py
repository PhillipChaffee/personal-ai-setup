"""Verify the new private Goose server while the approved Terraform apply is live."""
import argparse
from collections.abc import Callable
from dataclasses import dataclass, field
import hashlib
from pathlib import Path
import sys
import time
from typing import Any

import netboot_credentials as credentials
import netboot_postboot as postboot
import hetzner
import installer_console
import netboot_recovery as recovery

Ledger = dict[str, Any]
Refresh = Callable[[], None]
require = recovery.require


@dataclass(frozen=True)
class Inputs:
    backup: Path
    ts_authkey: str = field(repr=False)
    together_api_key: str = field(repr=False)


def _wait(run: Path, ledger: Ledger, refresh: Refresh, expected: str) -> None:
    deadline = time.monotonic() + recovery.WAIT_SECONDS
    while True:
        refresh()
        recovery.poll_delay(deadline)
        power = ledger["power"]
        if expected == "off":
            require(power in ("running", "stopping", "off"), "Unexpected installer power state.")
            if power == "off":
                return
        elif power == "running":
            label = postboot.inspect_console(run, ledger)
            recovery.poll_delay(deadline)
            if label == expected:
                return
            require(label == "waiting", "Unexpected console prompt. Inspect the original run.")
        else:
            require(expected in ("offer", "unlock") and power in ("starting", "initializing"),
                    "Unexpected power change during installation.")
        time.sleep(recovery.poll_delay(deadline))
        recovery.poll_delay(deadline)


def _recover(run: Path, ledger: Ledger, backup: Path, refresh: Refresh, lock_fd: int,
             check_input: Refresh) -> None:
    server = ledger["server_id"]

    def check_installer() -> None:
        refresh()
        require(ledger["stage"] == "created" and ledger["power"] == "running",
                "The installer changed during disk approval.")

    print(f"Server {server} is running. Waiting for the installer to identify the disk.", flush=True)
    _wait(run, ledger, refresh, "offer")
    check_installer()
    with installer_console.connection(hetzner.hcloud("server", "request-console", server)) as console:
        offer = recovery.inspect_disk(run, ledger, installer_console.read_qr(console))
    digest = offer["offer_sha256"]
    recovery.confirm_disk(offer, check_installer)
    check_installer()
    with installer_console.connection(hetzner.hcloud("server", "request-console", server)) as console:
        def check_receipt() -> None:
            require(hashlib.sha256(installer_console.read_qr(console)).hexdigest() == digest,
                    "The approved disk offer changed. Return withheld.")
            check_input()

        recovery.recover(ledger, run, server, backup, lambda: installer_console.read_qr(console),
                         lambda value: installer_console.submit_recovery(console, value, check_receipt),
                         lambda serial, size: (serial, size) == (offer["disk_serial"], offer["disk_bytes"]),
                         check_installer, expected_offer=digest, lock_fd=lock_fd)
    require(ledger["stage"] == "disk-approved" and ledger["offer_sha256"] == digest
            and recovery.load_ledger(run) == ledger, "Installer acceptance is unconfirmed.")


def complete(run: Path, ledger: Ledger, inputs: Inputs, refresh: Refresh, lock_fd: int, *,
             guard: Refresh | None = None) -> None:
    """Use the caller's run lock and inventory check through the final authenticated server check."""
    server = ledger["server_id"]
    recovery.check_scope(ledger, server)
    require(sys.platform == "darwin" and ledger["stage"] == "created"
            and not any(key in ledger for key in ("offer_sha256", "recovery_sha256", "backup_file",
                        "unlock_console", "boot_id", "pending_ssh_qr", "tailnet_ip", "ssh_pin", "tls_pin",
                        "pairing_sha256", "enrollment_attempts",
                        "tailnet_node_id", "last_verified_boot", "retired_boot_id")),
            "Use a fresh Mac installation. Inspect the original run for recovery.")
    credentials.checked("TS_AUTHKEY", inputs.ts_authkey)
    credentials.checked("TOGETHER_API_KEY", inputs.together_api_key)
    require(inputs.backup.is_absolute() and not inputs.backup.resolve().is_relative_to(run.resolve())
            and not inputs.backup.exists() and not inputs.backup.is_symlink(),
            "Choose a new independent recovery file outside the run.")

    def check_run() -> None:
        recovery.verify_lock(run / "run.lock", lock_fd)
        refresh()

    def check_power(expected: str = "running") -> None:
        check_run()
        require(ledger["power"] == expected, "Server power changed during installation.")

    def check_input() -> None:
        if guard is None:
            check_power()
            return
        recovery.verify_lock(run / "run.lock", lock_fd)
        require(ledger["power"] == "running" and recovery.load_ledger(run) == ledger,
                "The run changed during private input.")
        guard()

    def step(name: str, boot: str | None = None) -> None:
        check_power("off" if name == "power-on" else "running")
        postboot.begin_recheck(run, ledger, name)
        args = argparse.Namespace(step=name, browser=False, ask_key=False, ip=None, ssh_pin=None,
                                  ts_authkey=inputs.ts_authkey if name == "enroll" else None,
                                  together_api_key=inputs.together_api_key if name == "together" else None)

        def recheck() -> None:
            if name in ("unlock-console", "enroll"):
                check_input()
            else:
                check_power("off" if name == "power-on" else "running")

        postboot.postboot(run, ledger, args, expected_boot=boot, refresh=recheck)

    with recovery.exclusive(run / "recovery.lock"):
        _recover(run, ledger, inputs.backup, check_run, lock_fd, check_input)
        print("Both recovery copies verified. Waiting for the installer to power off.", flush=True)
        _wait(run, ledger, check_run, "off")
        print("Installer powered off. Starting the approved boot and one-time unlock.", flush=True)
        step("power-on")
        require(ledger.get("unlock_console") == "armed", "Power-on did not arm a fresh unlock.")
        _wait(run, ledger, check_run, "unlock")
        step("unlock-console")
        require(ledger.get("unlock_console") == "attempted", "Private unlock is unconfirmed.")
        _wait(run, ledger, check_run, "join")
        print("Enrolling the server in Tailscale and verifying its SSH identity.", flush=True)
        step("enroll")
        _wait(run, ledger, check_run, "ssh")
        step("verify-guest")
        boot = ledger.get("boot_id")
        require(ledger["stage"] == "installed" and boot, "First-boot proof is incomplete.")
        print("Verifying the private Goose server. No model request will be sent.", flush=True)
        step("together", boot)
        check_power()
        require(ledger["stage"] == "setup-verified" and ledger["boot_id"] == boot
                and ledger.get("tls_pin") and ledger.get("pairing_sha256")
                and recovery.load_ledger(run) == ledger, "Server verification was not recorded for this boot.")
