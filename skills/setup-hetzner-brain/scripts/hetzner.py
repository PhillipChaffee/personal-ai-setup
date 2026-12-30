"""CLI-only provisioning for a new brain. No delete, rebuild or reboot operations."""
import argparse
from decimal import Decimal, InvalidOperation
from functools import cache
import hmac
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from typing import Any

import autoinstall

NAME = "ai-brain"
FIREWALL = "ai-brain-private"
LABEL = "brain-install"


JsonObject = dict[str, Any]
ServerPlan = tuple[str, int, str, str, str, int | None]


def check(ok: object, reason: str) -> None:
    if not ok:
        raise SystemExit(reason)


def project_key() -> bytes:
    token = os.getenv("HCLOUD_TOKEN")
    context = os.getenv("HCLOUD_CONTEXT", "")
    check(bool(token) != bool(context), "Set exactly one of HCLOUD_TOKEN or HCLOUD_CONTEXT.")
    if token:
        return token.encode()
    check(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", context), "Invalid context.")
    # Let hcloud alone open the credentials. Requote even on unrelated config edits.
    stat = (Path.home() / ".config/hcloud/cli.toml").stat()
    return f"{context}:{stat.st_dev}:{stat.st_ino}:{stat.st_ctime_ns}:{stat.st_size}".encode()


@cache
def initial_project() -> bytes:
    return project_key()


def hcloud(*args: str | int, action: bool = False, data: bytes | None = None) -> Any:
    check(project_key() == initial_project(), "Project changed during this command. Stop and reconcile inventory.")
    # Keep CLI config, debug settings and credentials from other projects out.
    # Both output streams of 'server create' may contain the root password.
    with tempfile.TemporaryDirectory() as home:
        env = dict(HOME=home, PATH=os.environ["PATH"])
        cmd = ["hcloud", *map(str, args)]
        if os.getenv("HCLOUD_TOKEN"):
            env["HCLOUD_TOKEN"] = os.environ["HCLOUD_TOKEN"]
        else:
            config = Path.home() / ".config/hcloud/cli.toml"
            cmd.extend(["--config", str(config), "--context", os.environ["HCLOUD_CONTEXT"],
                        "--endpoint", "https://api.hetzner.cloud/v1"])
        # Managed runners route HTTPS through their own proxy and trusted CA.
        for key in ("HTTP_PROXY", "HTTPS_PROXY", "NO_PROXY", "http_proxy", "https_proxy",
                    "no_proxy", "SSL_CERT_FILE", "SSL_CERT_DIR"):
            if key in os.environ:
                env[key] = os.environ[key]
        if not action and args[0] != "api":
            cmd.extend(["-o", "json"])
        result = subprocess.run(cmd, env=env, input=data, capture_output=True,
                                stdin=subprocess.DEVNULL if data is None else None,
                                timeout=180, check=False)
    check(result.returncode == 0, f"hcloud {args[0]} {args[1]} failed. "
          "Check access and inventory before retrying. A write may have succeeded.")
    if not action:
        return json.loads(result.stdout)


def one(items: list[JsonObject], key: str, value: str | int) -> JsonObject:
    matches = [item for item in items if item[key] == value]
    check(len(matches) == 1, f"Missing or ambiguous {key} for {value}. Check the live catalog.")
    return matches[0]


def monthly_prices(kind_id: int, location: str) -> tuple[Decimal, Decimal, str]:
    pricing = hcloud("api", "/pricing")["pricing"]

    def monthly(item: JsonObject) -> Decimal:
        price = one(item["prices"], "location", location)
        amount = Decimal(price["price_monthly"]["gross"])
        check(amount.is_finite() and amount >= 0, "Invalid price.")
        return amount

    base = monthly(one(pricing["server_types"], "id", kind_id))
    ipv4 = monthly(one(pricing["primary_ips"], "type", "ipv4"))
    check(base > 0, "Missing server price.")
    return base, ipv4, pricing["currency"]


def quote(args: argparse.Namespace, profile: bytes) -> str:
    for value in (args.kind, args.location):
        check(re.fullmatch("[a-z][a-z0-9-]{0,40}", value), "Use a catalog name.")
    kind = hcloud("server-type", "describe", args.kind)
    iso = hcloud("iso", "describe", args.iso)
    check(kind["architecture"] == "x86" and kind["name"] == args.kind, "Select x86-64.")
    location = one(kind["locations"], "name", args.location)
    check(location["available"] is True, "Server type unavailable in this location.")
    media = f"{iso['name']} {iso['description']}".lower()
    check(iso["id"] == args.iso and iso["type"] == "public" and iso["architecture"] == "x86"
          and "server" in media
          and re.search(r"ubuntu[-_ ]+24\.04\b", media)
          and not re.search("desktop|arm64|aarch64", media), "Select Ubuntu Server 24.04 amd64.")
    base, ipv4, currency = monthly_prices(kind["id"], args.location)
    summary = (f"{NAME} {args.kind} ({kind['cores']} vCPU, {kind['memory']} GB RAM, "
               f"{kind['disk']} GB disk) "
               f"in {args.location}, ISO {args.iso} {iso['name']}, firewall {FIREWALL}, "
               f"monthly gross server {base} + IPv4 {ipv4} = {base+ipv4:.2f} {currency}\n"
               f"Ubuntu Autoinstall v2 SHA-256 {autoinstall.digest(profile)}")
    trial = os.getenv("BRAIN_RUN")
    if trial:
        check(re.fullmatch("[a-z0-9-]{1,48}", trial), "Invalid run ID.")
        summary += f"\nRun {trial}"
    code = hmac.digest(initial_project(), summary.encode(), "sha256").hex()[:16]
    print(f"{summary}\napproval {code}", flush=True)
    return code


def private_firewall(number: int, code: str) -> JsonObject:
    fw: JsonObject = hcloud("api", f"/firewalls/{number}")["firewall"]
    check(fw["id"] == number and fw["name"] == FIREWALL and fw["labels"].get(LABEL) == code
          and fw["rules"] == [], "Stop. Unexpected firewall identity or rules.")
    return fw


def inspect(number: int, expected: ServerPlan | None = None) -> tuple[str, int | None]:
    server = hcloud("api", f"/servers/{number}")["server"]
    code = server["labels"].get(LABEL, "")
    check(server["id"] == number and server["name"] == NAME and re.fullmatch("[0-9a-f]{16}", code)
          and server["volumes"] == [], "Stop. Unrecognized server or attached volumes.")
    attached = server["public_net"]["firewalls"]
    check(len(attached) == 1 and attached[0]["status"] == "applied",
          "Stop. Expected exactly one applied firewall.")
    fw = attached[0]["id"]
    private_firewall(fw, code)
    iso = server["iso"]["id"] if server["iso"] else None
    if expected:
        actual = (code, fw, server["server_type"]["name"], server["location"]["name"],
                  server["status"], iso)
        check(actual == expected, "Stop. Server differs from the approved plan.")
    print(f"Server {number} {server['status']}, firewall {fw} applied, ISO {iso}, label {code}")
    return code, iso


def eject(args: argparse.Namespace) -> None:
    code, iso = inspect(args.id)
    check(code == args.label, "Wrong installation label. Do not eject media.")
    if iso is None:
        print("No ISO attached. No change.")
        return
    check(iso == args.iso, "Unexpected installation medium. Stop.")
    hcloud("server", "detach-iso", args.id, action=True)
    check(inspect(args.id) == (code, None), "Verify ejection in the console before proceeding.")


def previous(kind: str, name: str) -> list[JsonObject]:
    entries = hcloud(kind, "list")
    check(isinstance(entries, list), f"Unexpected {kind} inventory. Stop and check the CLI.")
    return [entry for entry in entries if entry["name"] == name or LABEL in entry["labels"]]


def provision(args: argparse.Namespace, code: str, profile: bytes) -> None:
    check(args.approval == code, "Quote changed or approval missing. Reconfirm the estimate.")
    servers = previous("server", NAME)
    if servers:
        sys.exit(f"Existing brain candidate ID {servers[0]['id']}. Use status only.")
    matches = previous("firewall", FIREWALL)
    label = f"{LABEL}={code}"
    if matches:
        check(len(matches) == 1 and matches[0]["id"] == args.firewall_id,
              "Existing firewall. Verify its ID and the interrupted purchase first.")
        fw = args.firewall_id
    else:
        check(args.firewall_id is None, "Previous firewall not found. Check the project.")
        fw = hcloud("firewall", "create", "--name", FIREWALL, "--label", label)["firewall"]["id"]
    print(f"Firewall {fw}", flush=True)
    check(private_firewall(fw, code)["applied_to"] == [], "Firewall is already in use.")
    server = hcloud("server", "create", "--name", NAME, "--type", args.kind,
                    "--location", args.location, "--image", "ubuntu-24.04",
                    "--firewall", fw, "--label", label, "--start-after-create=false",
                    "--user-data-from-file", "-", data=profile)
    number = server["server"]["id"]
    print(f"Purchased server {number}. Save this ID now.", flush=True)
    expected = (code, fw, args.kind, args.location, "off")
    inspect(number, (*expected, None))
    hcloud("server", "attach-iso", number, args.iso, action=True)
    inspect(number, (*expected, args.iso))
    hcloud("server", "poweron", number, action=True)
    print("Boot requested. Open the Hetzner console to confirm the installer.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="mode", required=True)
    commands.add_parser("status").add_argument("id", type=int)
    media = commands.add_parser("eject", help="Only after Ubuntu confirms installation completed")
    media.add_argument("id", type=int)
    media.add_argument("iso", type=int)
    media.add_argument("label", help="original brain-install label value")
    media.add_argument("--installed", required=True, action="store_true")
    loader = commands.add_parser("load", help="Verified fresh ISO at the language menu only")
    loader.add_argument("id", type=int)
    loader.add_argument("iso", type=int)
    loader.add_argument("label")
    loader.add_argument("--fresh", required=True, action="store_true")
    for mode in ("identity", "enroll"):
        private = commands.add_parser(mode, help="Private Mac handoff on the verified brain")
        private.add_argument("id", type=int)
        if mode == "identity":
            private.add_argument("iso", type=int)
        private.add_argument("label")
    for mode in ("quote", "create"):
        cmd = commands.add_parser(mode)
        cmd.add_argument("kind")
        cmd.add_argument("location")
        cmd.add_argument("iso", type=int)
        if mode == "create":
            cmd.add_argument("approval")
            cmd.add_argument("--firewall-id", type=int)
    args = parser.parse_args()
    check(sys.platform in ("darwin", "linux"), "Use macOS or Linux.")
    initial_project()
    if args.mode == "status":
        inspect(args.id)
        return
    if args.mode == "eject":
        eject(args)
        return
    if args.mode in ("identity", "enroll"):
        import mac_prompt
        mac_prompt.require_owner_tty()
        check(inspect(args.id) == (args.label, getattr(args, "iso", None)),
              "Unexpected server label or installation stage.")
        check(sys.platform == "darwin", "Use the owner's Mac for private prompts.")
        import installer_console
        installer_console.private(hcloud("server", "request-console", args.id), args.mode)
        return
    profile = autoinstall.release()["user-data"]
    if args.mode == "load":
        check(inspect(args.id) == (args.label, args.iso), "Unexpected label or installer.")
        import installer_console
        installer_console.load(hcloud("server", "request-console", args.id),
                               autoinstall.digest(profile))
        return
    code = quote(args, profile)
    if args.mode == "create":
        provision(args, code, profile)


if __name__ == "__main__":
    try:
        main()
    except (OSError, subprocess.TimeoutExpired, KeyError, TypeError, ValueError,
            AttributeError, InvalidOperation):
        sys.exit("Cannot verify hcloud output. Check CLI version, access and resource IDs "
                 "before retrying. A write may have succeeded.")
