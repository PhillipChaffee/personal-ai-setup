"""CLI-only provisioning for a new brain. No delete, rebuild or reboot operations."""
import argparse
from decimal import Decimal, InvalidOperation
import hmac
import json
import os
import re
import subprocess
import sys
import tempfile

import autoinstall

NAME = "ai-brain"
FIREWALL = "ai-brain-private"
LABEL = "brain-install"


def check(ok, reason):
    if not ok:
        raise SystemExit(reason)


def hcloud(*args, action=False, data=None):
    # Keep CLI config, debug settings and credentials from other projects out.
    # Both output streams of 'server create' may contain the root password.
    with tempfile.TemporaryDirectory() as home:
        env = dict(HOME=home, PATH=os.environ["PATH"], HCLOUD_TOKEN=os.environ["HCLOUD_TOKEN"])
        # Managed runners route HTTPS through their own proxy and trusted CA.
        for key in ("HTTP_PROXY", "HTTPS_PROXY", "NO_PROXY", "http_proxy", "https_proxy",
                    "no_proxy", "SSL_CERT_FILE", "SSL_CERT_DIR"):
            if key in os.environ:
                env[key] = os.environ[key]
        cmd = ["hcloud", *map(str, args)]
        if not action and args[0] != "api":
            cmd.extend(["-o", "json"])
        result = subprocess.run(cmd, env=env, input=data, capture_output=True,
                                stdin=subprocess.DEVNULL if data is None else None,
                                timeout=180, check=False)
    check(result.returncode == 0, f"hcloud {args[0]} {args[1]} failed. "
          "Check access and inventory before retrying. A write may have succeeded.")
    if not action:
        return json.loads(result.stdout)


def one(items, key, value):
    matches = [item for item in items if item[key] == value]
    check(len(matches) == 1, f"Missing or ambiguous {key} for {value}. Check the live catalog.")
    return matches[0]


def quote(args, profile):
    for value in (args.kind, args.location):
        check(re.fullmatch("[a-z][a-z0-9-]{0,40}", value), "Use a catalog name.")
    kind = hcloud("server-type", "describe", args.kind)
    iso = hcloud("iso", "describe", args.iso)
    check(kind["architecture"] == "x86" and kind["name"] == args.kind, "Select x86-64.")
    media = f"{iso['name']} {iso['description']}".lower()
    check(iso["id"] == args.iso and iso["type"] == "public" and iso["architecture"] == "x86"
          and "server" in media
          and re.search(r"ubuntu[-_ ]+24\.04\b", media)
          and not re.search("desktop|arm64|aarch64", media), "Select Ubuntu Server 24.04 amd64.")
    pricing = hcloud("api", "/pricing")["pricing"]

    def monthly(item):
        location = one(item["prices"], "location", args.location)
        amount = Decimal(location["price_monthly"]["gross"])
        check(amount.is_finite() and amount >= 0, "Invalid price.")
        return amount

    base = monthly(one(pricing["server_types"], "id", kind["id"]))
    ipv4 = monthly(one(pricing["primary_ips"], "type", "ipv4"))
    check(base > 0, "Missing server price.")
    summary = (f"{NAME} {args.kind} ({kind['cores']} vCPU, {kind['memory']} GB RAM, "
               f"{kind['disk']} GB disk) "
               f"in {args.location}, ISO {args.iso} {iso['name']}, firewall {FIREWALL}, "
               f"monthly gross server {base} + IPv4 {ipv4} = {base+ipv4:.2f} {pricing['currency']}\n"
               f"Ubuntu Autoinstall v2 SHA-256 {autoinstall.digest(profile)}")
    # Bind the user's quote to this project token without persisting either.
    code = hmac.digest(os.environ["HCLOUD_TOKEN"].encode(), summary.encode(), "sha256").hex()[:16]
    print(f"{summary}\napproval {code}", flush=True)
    return code


def private_firewall(number, code):
    fw = hcloud("api", f"/firewalls/{number}")["firewall"]
    check(fw["id"] == number and fw["name"] == FIREWALL and fw["labels"].get(LABEL) == code
          and fw["rules"] == [], "Stop. Unexpected firewall identity or rules.")
    return fw


def inspect(number, expected=None):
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


def eject(args):
    code, iso = inspect(args.id)
    check(code == args.label, "Wrong installation label. Do not eject media.")
    if iso is None:
        print("No ISO attached. No change.")
        return
    check(iso == args.iso, "Unexpected installation medium. Stop.")
    hcloud("server", "detach-iso", args.id, action=True)
    check(inspect(args.id) == (code, None), "Verify ejection in the console before proceeding.")


def previous(kind, name):
    entries = hcloud(kind, "list")
    check(isinstance(entries, list), f"Unexpected {kind} inventory. Stop and check the CLI.")
    return [entry for entry in entries if entry["name"] == name or LABEL in entry["labels"]]


def provision(args, code, profile):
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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="mode", required=True)
    commands.add_parser("status").add_argument("id", type=int)
    media = commands.add_parser("eject", help="Only after Ubuntu confirms installation completed")
    media.add_argument("id", type=int)
    media.add_argument("iso", type=int)
    media.add_argument("label", help="original brain-install label value")
    media.add_argument("--installed", required=True, action="store_true")
    for mode in ("quote", "create"):
        cmd = commands.add_parser(mode)
        cmd.add_argument("kind")
        cmd.add_argument("location")
        cmd.add_argument("iso", type=int)
        if mode == "create":
            cmd.add_argument("approval")
            cmd.add_argument("--firewall-id", type=int)
    args = parser.parse_args()
    check(sys.platform.startswith("linux"), "Use a remote Linux runner.")
    check(os.environ.get("HCLOUD_TOKEN"), "Inject HCLOUD_TOKEN via the runner secret store.")
    if args.mode == "status":
        inspect(args.id)
        return
    if args.mode == "eject":
        eject(args)
        return
    profile = autoinstall.release()["user-data"]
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
