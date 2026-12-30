"""Complete the fresh Mac installation while the approved Terraform apply is live."""
import argparse
from collections.abc import Callable
from dataclasses import dataclass, field
import json
import os
from pathlib import Path
import select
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
WAIT_SECONDS = 20 * 60


@dataclass(frozen=True)
class Inputs:
    backup: Path
    ts_authkey: str = field(repr=False)
    together_api_key: str = field(repr=False)


def _remaining(deadline: float) -> float:
    remaining = deadline - time.monotonic()
    require(remaining > 0, "Installation wait expired. Inspect the original run before resuming.")
    return min(15.0, remaining)


def _approve(prompt: str, answer: str, refresh: Refresh) -> None:
    fd = sys.stdin.fileno()
    require(not select.select([fd], [], [], 0)[0], "Expected a new approval after the live prompt.")
    print(prompt, f"To authorize, enter {answer}", sep="\n", flush=True)
    deadline = time.monotonic() + WAIT_SECONDS
    expected = (answer + "\n").encode("ascii")
    received = b""
    while received != expected:
        if not select.select([fd], [], [], _remaining(deadline))[0]:
            _remaining(deadline)
            refresh()
            continue
        # Never buffer the next decision or wait indefinitely for the rest of a partial line.
        chunk = os.read(fd, len(expected) + 1 - len(received))
        received += chunk
        require(chunk and expected.startswith(received), "Approval declined or interrupted.")
    _remaining(deadline)


def _wait(run: Path, ledger: Ledger, refresh: Refresh, expected: str) -> None:
    deadline = time.monotonic() + WAIT_SECONDS
    while True:
        refresh()
        _remaining(deadline)
        power = ledger["power"]
        if expected == "off":
            require(power in ("running", "stopping", "off"), "Unexpected installer power state.")
            if power == "off":
                return
        elif power == "running":
            label = postboot.inspect_console(run, ledger)
            _remaining(deadline)
            if label == expected:
                return
            require(label == "waiting", "Unexpected console prompt. Inspect the original run.")
        else:
            require(expected in ("offer", "unlock") and power in ("starting", "initializing"),
                    "Unexpected power change during installation.")
        time.sleep(_remaining(deadline))
        _remaining(deadline)


def _recover(run: Path, ledger: Ledger, backup: Path, refresh: Refresh, lock_fd: int) -> None:
    server = ledger["server_id"]

    def check_installer() -> None:
        refresh()
        require(ledger["stage"] == "created" and ledger["power"] == "running",
                "The installer changed during disk approval.")

    _wait(run, ledger, refresh, "offer")
    check_installer()
    with installer_console.connection(hetzner.hcloud("server", "request-console", server)) as console:
        offer = recovery.inspect_disk(run, ledger, installer_console.read_qr(console))
    digest = offer["offer_sha256"]
    _approve(json.dumps(offer), f"ERASE {digest}", check_installer)
    check_installer()
    with installer_console.connection(hetzner.hcloud("server", "request-console", server)) as console:
        recovery.recover(ledger, run, server, backup, lambda: installer_console.read_qr(console),
                         lambda value: installer_console.submit_recovery(console, value), digest,
                         check_installer, lock_fd=lock_fd)
    require(ledger["stage"] == "disk-approved" and ledger["offer_sha256"] == digest
            and recovery.load_ledger(run) == ledger, "Installer acceptance is unconfirmed.")


def complete(run: Path, ledger: Ledger, inputs: Inputs, refresh: Refresh, lock_fd: int, *,
             guard: Refresh | None = None) -> None:
    """Use the caller's run lock and inventory check through the last live Desktop proof."""
    server = ledger["server_id"]
    recovery.check_scope(ledger, server)
    require(sys.platform == "darwin" and ledger["stage"] == "created"
            and not any(key in ledger for key in ("offer_sha256", "recovery_sha256", "backup_file",
                        "unlock_console", "boot_id", "pending_ssh_qr", "tailnet_ip", "ssh_pin", "tls_pin",
                        "desktop_paired", "desktop_pairing_sha256", "enrollment_attempts",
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
        postboot.postboot(run, ledger, args, expected_boot=boot,
                          refresh=check_input if name in ("unlock-console", "enroll") else check_power)

    with recovery.exclusive(run / "recovery.lock"):
        _recover(run, ledger, inputs.backup, check_run, lock_fd)
        _wait(run, ledger, check_run, "off")
        _approve(f"Server {server} is off. Power on and privately unlock this boot?",
                 f"UNLOCK {server}", lambda: check_power("off"))
        step("power-on")
        require(ledger.get("unlock_console") == "armed", "Power-on did not arm a fresh unlock.")
        _wait(run, ledger, check_run, "unlock")
        step("unlock-console")
        require(ledger.get("unlock_console") == "attempted", "Private unlock is unconfirmed.")
        _wait(run, ledger, check_run, "join")
        step("enroll")
        _wait(run, ledger, check_run, "ssh")
        step("verify-guest")
        boot = ledger.get("boot_id")
        require(ledger["stage"] == "installed" and boot, "First-boot proof is incomplete.")
        step("together", boot)
        require(ledger["stage"] == "setup-verified" and ledger["boot_id"] == boot,
                "Setup was not verified on the original boot.")
        step("desktop", boot)
        check_power()
        require(ledger["stage"] == "desktop-verified" and ledger["boot_id"] == boot
                and ledger.get("desktop_paired") is True and ledger.get("desktop_pairing_sha256")
                and recovery.load_ledger(run) == ledger, "Live Desktop verification was not recorded.")
