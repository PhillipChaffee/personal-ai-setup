"""Exercise the production renderer, signed Debian handoff, storage gate and installed root."""

import hashlib
from importlib import import_module
import json
import os
from pathlib import Path
import re
import resource
import secrets
import select
import socket
import subprocess
import sys
import tempfile
import time

from disk import command, inspect, offline, partial, raw_image, second_disk
from machine import Machine, fonts, require, wait
from provider import provider
from observe import REASONS
from scan import Finder, artifact

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "skills/setup-hetzner-brain/scripts"))
installer_console = import_module("installer_console")
owner = import_module("netboot_recovery")

SIZE = 12 * 1024**3


def prepare(directory):
    env = {"PATH": os.environ["PATH"], "BRAIN_SSH_PUB": str(directory / "synthetic.pub")}
    command("ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", directory / "synthetic", env=env)
    command("age-keygen", "-o", directory / "synthetic.agekey", stderr=subprocess.DEVNULL, env=env)
    recipient = subprocess.check_output(
        ["age-keygen", "-y", directory / "synthetic.agekey"], text=True, env=env
    ).strip()
    run = "qemu-" + secrets.token_hex(8)
    server = secrets.randbelow(1_000_000) + 1
    serial = "QA-" + secrets.token_hex(6)
    identity = directory / "synthetic.agekey"
    owner.preflight(identity, recipient)
    owner_run = directory / "owner"
    owner_run.mkdir(mode=0o700)
    ledger = dict(
        run_id=run,
        server_id=server,
        disk_serial=serial,
        disk_bytes=SIZE,
        stage="created",
        method="terraform-netboot",
        recipient=recipient,
        identity_file=str(identity),
    )
    owner.write_ledger(owner_run, ledger)
    base = directory / "base"
    command(
        sys.executable,
        ROOT / "skills/setup-hetzner-brain/scripts/autoinstall.py",
        "export",
        base,
        env=env,
        stdout=subprocess.DEVNULL,
    )
    command(
        sys.executable,
        ROOT / "installer/ubuntu/render.py",
        "--run-id",
        run,
        "--recipient",
        recipient,
        "--base-profile",
        base / "user-data",
        "--out",
        directory / "seed",
        env=env,
    )
    return ledger, owner_run


def saved_payload(directory, owner_run, ledger):
    primary = owner_run / ("recovery-" + ledger["recovery_sha256"] + ".age")
    backup = directory / "independent.age"
    require(ledger["backup_file"] == str(backup), "Wrong independent backup")
    cipher = owner.private_read(primary, 4096)
    require(hashlib.sha256(cipher).hexdigest() == ledger["recovery_sha256"], "Wrong recovery digest")
    identity = Path(ledger["identity_file"])
    binding = owner.inventory_binding(ledger, ledger["disk_serial"], SIZE)
    payload = owner.checked_payload(backup, identity, ledger, binding)
    owner.verify_copies(primary, backup, identity, cipher, payload)
    return {key: payload[key] for key in ("luks_password", "admin_password", "receipt")}


def previous_receipt(ledger):
    sys.path.insert(0, str(ROOT / "installer/ubuntu"))
    from installer import Session

    previous = Session(
        ledger["run_id"], ledger["server_id"], ledger["disk_serial"], SIZE, ledger["recipient"]
    )
    receipt = previous.receipt
    previous.accept(receipt, previous.inventory)
    return receipt


def recovery(vm, directory, owner_run, ledger, stale):
    def offered():
        vm.alive()
        require(
            not vm.observation.exists()
            or not any(
                token in vm.observation.read_text()
                for token in ("QA early command failed", "QA installation failed")
            ),
            "Production install failed before recovery; see fixed diagnostics in " + str(vm.observation),
        )
        try:
            with vm.console() as console:
                return console.size == (1280, 800) and installer_console.read_qr(console).startswith(
                    owner.OFFER
                )
        except (SystemExit, TimeoutError, ConnectionError, EOFError, FileNotFoundError):
            return False

    wait(offered, "Production installer never displayed its recovery offer", 3600)
    vm.verify(SIZE)
    with vm.console() as console:

        def submit(value):
            if stale:
                require(stale != value, "Sessions unexpectedly share a receipt")
                value = stale
            installer_console.submit_recovery(console, value)

        try:
            owner.recover(
                ledger,
                owner_run,
                ledger["server_id"],
                directory / "independent.age",
                lambda: installer_console.read_qr(console),
                submit,
                lambda serial, size: (serial, size) == (ledger["disk_serial"], SIZE),
                lambda: vm.verify(SIZE),
            )
        except SystemExit:
            if not stale or owner.load_ledger(owner_run)["stage"] != "receipt-pending":
                raise RuntimeError("Owner recovery failed before test submission") from None
    saved = owner.load_ledger(owner_run)
    require(
        saved["stage"] == ("receipt-pending" if stale else "disk-approved"), "Unexpected owner receipt stage"
    )
    return saved_payload(directory, owner_run, saved)


# The stock initramfs prints its local-top progress without a final newline.
UNLOCK_PROMPT = (
    r"(?:Begin: Mounting root file system \.\.\. Begin: Running /scripts/local-top \.\.\. )?"
    r"(?:cryptsetup:\s*)?(?:Please unlock disk |(?:Please )?(?:Enter|Type) passphrase for (?:disk )?)"
    r"(?:/dev/mapper/)?brain-crypt:\s*\**"
)


def cold_boot(vm, payload, binding, public_key):
    wait(lambda: vm.alive() and vm.monitor.exists(), "QMP did not start", 30)
    vm.verify(SIZE)
    vm.prompt(UNLOCK_PROMPT, 600)
    vm.verify(SIZE)
    vm.type(payload["luks_password"] + "\n")

    def login():
        vm.alive()
        vm.keys("ctrl", "alt", "f2")
        time.sleep(0.7)
        return re.fullmatch(r"[\w.-]+ login:", vm.last_line())

    wait(login, "No installed tty2 login after a single unlock", 600)
    vm.type("brainadmin\n")
    vm.prompt("Password:", 20)
    vm.verify(SIZE)
    vm.type(payload["admin_password"] + "\n")
    vm.prompt(r"brainadmin@[\w.-]+:[^\r\n]*\$", 90)
    with socket.socket(socket.AF_UNIX) as sock:
        sock.settimeout(20)
        sock.connect(str(vm.qa))
        loader = """sudo -k -p 'QA-SUDO:' systemd-run --scope --quiet -p MemorySwapMax=0 python3 -c 'p=open("/dev/virtio-ports/brain.qa","r+b",0);p.write(b"READY\\n");exec(p.readline())'"""
        vm.type(loader + "\n")
        vm.prompt("QA-SUDO:", 30)
        vm.verify(SIZE)
        vm.type(payload["admin_password"] + "\n")
        with sock.makefile("rb") as stream:
            require(stream.readline(32) == b"READY\n", "Authenticated guest channel unavailable")
            sock.sendall(
                b'exec(compile(bytes.fromhex("' + (HERE / "installed.py").read_bytes().hex().encode()
                + b'"), "installed.py", "exec"))\n'
            )
            sock.sendall(
                json.dumps(
                    {
                        "scanner": (HERE / "scan.py").read_bytes().hex(),
                        "needles": payload,
                        "binding": binding,
                        "ssh_key": public_key,
                    }
                ).encode()
                + b"\n"
            )
            sock.settimeout(30)
            deadline = time.monotonic() + 2400
            while not select.select([sock], [], [], 2)[0] and time.monotonic() < deadline:
                vm.alive()
            result = json.loads(stream.readline(8192))
    if result.get("failed_file") in ("installed.py", "scan.py") and type(result.get("failed_line")) is int:
        raise RuntimeError(f"Guest check failed at {result['failed_file']} line {result['failed_line']}")
    require(set(result) == {"root", "boot", "verifier"}, "Installed guest assertions or canary scan failed")
    vm.poweroff(120)
    return result


def scan_rejected(vm, sock, values):
    vm.verify(SIZE)
    with sock.makefile("rb") as stream:
        sock.sendall(b"SCAN\n")
        require(stream.readline(16) == b"READY\n", "Live evidence channel unavailable")
        sock.sendall(json.dumps(values).encode() + b"\n")
        deadline = time.monotonic() + 620
        while not select.select([sock], [], [], 2)[0] and time.monotonic() < deadline:
            vm.alive()
        report = json.loads(stream.readline(256))
        require(
            set(report) == {"files", "journal"} and report["files"] > 0 and report["journal"] is True,
            "Rejected guest canary scan did not pass",
        )
        return report


def public_artifacts(directory, canaries):
    identity, = (
        line for line in (directory / "synthetic.agekey").read_text().splitlines()
        if line.startswith("AGE-SECRET-KEY-")
    )
    finder = Finder(canaries | {"synthetic owner key": identity})
    paths = [
        directory / "seed/user-data",
        directory / "metadata.json",
        *(directory / "base").glob("*"),
        *directory.glob("*.log"),
        *directory.glob("*-observations.txt"),
    ]
    if location := os.environ.get("NETBOOT_PUBLIC_ARTIFACTS"):
        external = Path(location)
        inputs = external / "inputs.json"
        if inputs.is_file():
            values = json.loads(inputs.read_bytes())
            require(
                values.get("run_id") == owner.load_ledger(directory / "owner")["run_id"]
                and values.get("user_data") == (directory / "seed/user-data").read_text()
                and values.get("owner_ssh_public_key", "").split()[:2]
                == (directory / "synthetic.pub").read_text().split()[:2],
                "Public Terraform inputs belong to a different case",
            )
        supplied = list(external.rglob("*"))
        require(any(p.is_file() for p in supplied), "Supplied public artifact directory was empty")
        paths.extend(p for p in supplied if p.is_file())
    for path in paths:
        artifact(path, finder)
    return len(paths)


def main():
    case, media, results = sys.argv[1:]
    require(case in {"encrypted-root", "same-live-restart", *REASONS}, "Unknown storage case")
    require(
        sys.platform == "linux"
        and {
            name
            for _, name in socket.if_nameindex()
            if int(Path("/sys/class/net", name, "flags").read_text(), 16) & 1
        }
        == {"lo"},
        "Run in a Linux network namespace or container with only loopback enabled",
    )
    require(sys.flags.optimize == 0, "Run Python with assertions enabled")
    media = Path(media).resolve(strict=True)
    archive = Path(os.environ["NETBOOT_APT_MIRROR"]).resolve(strict=True)
    require(
        (archive / "dists/noble/InRelease").is_file() and (archive / "pool").is_dir(),
        "Set NETBOOT_APT_MIRROR to the signed Ubuntu archive root containing dists/ and pool/",
    )
    if case == "encrypted-root":
        fonts()
    release = json.loads((ROOT / "installer/ubuntu/release.json").read_text())
    for name in (release["filename"], "SHA256SUMS", "SHA256SUMS.gpg", "debian-13-genericcloud-amd64.qcow2"):
        require((media / name).is_file(), "Missing public fixture file: " + name)
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    os.umask(0o077)
    directory = Path(tempfile.mkdtemp(prefix=case + "-", dir=results)).resolve()
    require("," not in str(directory), "QEMU fixture path must not contain commas")
    print("Private case evidence at", directory, flush=True)
    ledger, owner_run = prepare(directory)
    run, server, serial = ledger["run_id"], ledger["server_id"], ledger["disk_serial"]
    checkpoint, target = directory / "stage.qcow2", directory / "live.qcow2"
    seed = directory / "seed/user-data"
    with provider(
        case, run, server, seed.read_bytes(), media, archive, directory, release
    ) as remove_observer:
        command(
            "qemu-img",
            "create",
            "-q",
            "-f",
            "qcow2",
            "-F",
            "qcow2",
            "-b",
            media / "debian-13-genericcloud-amd64.qcow2",
            checkpoint,
            str(SIZE),
        )
        with Machine(run, server, serial, checkpoint, "debian") as vm:
            vm.poweroff(3600)
        inspect(checkpoint, run, True)
        extra = None
        if case == "interrupted-install":
            partial(checkpoint, target)
        else:
            command("qemu-img", "create", "-q", "-f", "qcow2", "-F", "qcow2", "-b", checkpoint, target)
        if case == "extra-disk":
            extra = directory / "second.raw"
            extra_hash = second_disk(extra)
        before = inspect(target, run, True)
        old_receipt = previous_receipt(ledger) if case == "stale-receipt" else None
        with Machine(run, server, serial, target, "live", extra) as vm:
            if old_receipt:
                # The guest reads EOF on a disconnected virtio port after rejection.
                evidence_socket = vm.clients.enter_context(socket.socket(socket.AF_UNIX))
                evidence_socket.settimeout(20)
                evidence_socket.connect(str(vm.qa))
            if case in ("encrypted-root", "stale-receipt", "same-live-restart"):
                payload = recovery(vm, directory, owner_run, ledger, old_receipt)
            if case == "same-live-restart":

                def restarted():
                    vm.alive()
                    if vm.observation.exists():
                        return next(
                            (
                                json.loads(line.removeprefix("QA restart "))
                                for line in vm.observation.read_text().splitlines()
                                if line.startswith("QA restart ")
                            ),
                            None,
                        )
                    return None

                restart_report = wait(restarted, "Restart did not reach the production stop guard", 2400)
                require(
                    restart_report["first"] != restart_report["second"]
                    and restart_report["before"] == restart_report["after"],
                    "Fresh process or disk proof missing",
                )
            elif case in REASONS:
                marker = "QA rejected: " + REASONS[case]
                wait(
                    lambda: (
                        vm.alive()
                        and vm.observation.exists()
                        and marker in vm.observation.read_text().splitlines()
                    ),
                    "Missing exact rejection: " + REASONS[case],
                    3600,
                )
                if old_receipt:
                    require(
                        "QA stale failure error commands completed"
                        in vm.observation.read_text().splitlines(),
                        "Stale failure evidence collection started before error-command completion",
                    )
                    live_scan = scan_rejected(vm, evidence_socket, payload | {"old_receipt": old_receipt})
            else:
                vm.poweroff(7200)
                require(
                    "QA approved gendisk pin verified" in vm.observation.read_text().splitlines(),
                    "Missing live proof of the approved systemd disk descriptor",
                )
        if case == "same-live-restart":
            with raw_image(target) as raw, raw.open("rb") as image:
                digest = hashlib.sha256()
                while data := image.read(4 * 1024 * 1024):
                    digest.update(data)
            require(
                digest.hexdigest() == restart_report["after"], "Stopped target differs from rejected restart"
            )
            restart_report["public_artifacts"] = public_artifacts(directory, payload)
            (directory / "case-evidence.json").write_text(json.dumps(restart_report, indent=2) + "\n")
            print(
                case,
                "PASS: fresh Subiquity invocation rejected the consumed approval and the stopped disk matched.",
            )
            return
        if case in REASONS:
            after = inspect(target, run, False)
            require(after == before, "Rejected disk sentinel or partition table changed")
            report = dict(run_id=run, reason=REASONS[case], before=before, after=after)
            canaries = {}
            if old_receipt:
                report["live_scan"] = live_scan
                canaries = payload | {"old_receipt": old_receipt}
            report["public_artifacts"] = public_artifacts(directory, canaries)
            if extra:
                require(hashlib.sha256(extra.read_bytes()).digest() == extra_hash, "Second disk changed")
            if case != "stale-receipt":
                require(
                    owner.load_ledger(owner_run)["stage"] == "created" and not list(owner_run.glob("*.age")),
                    "A rejected candidate reached owner approval",
                )
            (directory / "case-evidence.json").write_text(json.dumps(report, indent=2) + "\n")
            print(case, "PASS:", REASONS[case], "Sentinels and partition tables match.")
            return
        remove_observer()
        boots = []
        for number in (1, 2):
            with Machine(run, server, serial, target, "cold-" + str(number)) as vm:
                binding = {key: ledger[key] for key in ("run_id", "server_id", "disk_serial", "disk_bytes")}
                boots.append(
                    cold_boot(vm, payload, binding, (directory / "synthetic.pub").read_text().split()[:2])
                )
        first, second = boots
        require(
            first["boot"] != second["boot"]
            and first["root"]
            and first["root"] == second["root"]
            and first["verifier"] == second["verifier"],
            "Two independent installed cold boots were not proved",
        )
        canaries = payload | {"verifier": first["verifier"]}
        offline(target, payload, Finder(canaries))
        require(
            saved_payload(directory, owner_run, owner.load_ledger(owner_run)) == payload,
            "Powered-off recovery copies differ",
        )
        count = public_artifacts(directory, canaries)
        report = dict(
            run_id=run,
            boot_ids=[b["boot"] for b in boots],
            root_uuid=first["root"],
            public_artifacts=count,
            offline_luks_verified=True,
            private_copies_verified=2,
        )
        (directory / "case-evidence.json").write_text(json.dumps(report, indent=2) + "\n")
        print(
            "encrypted-root PASS: two cold boots, encrypted root, sudo, staged unit, offline LUKS positive/negative,",
            count,
            "public artifacts checked.",
        )


if __name__ == "__main__":
    main()
