"""Plan, apply, inspect or destroy one fresh Terraform-managed Hetzner brain."""
import argparse
from collections.abc import Callable
from decimal import InvalidOperation
import fcntl
import hashlib
import hmac
from importlib.metadata import version
import ipaddress
import json
import os
from pathlib import Path
import re
import secrets
import select
import shutil
import stat
import subprocess
import sys
import tempfile
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "skills/setup-hetzner-brain/scripts"
MODULE = ROOT / "terraform/hetzner"
sys.path.insert(0, str(SKILL))
if __name__ == "__main__":
    sys.dont_write_bytecode = True
    import netboot_runtime
    try:
        netboot_runtime.main(direct=ROOT)
    except (OSError, ValueError, TypeError, subprocess.SubprocessError):
        sys.exit("Could not verify the pinned runtime or original run directory.")

import autoinstall  # noqa: E402
import hetzner  # noqa: E402
import installer_console  # noqa: E402
import goose_server  # noqa: E402
import mac_prompt  # noqa: E402
import netboot_credentials  # noqa: E402
import netboot_install  # noqa: E402
import netboot_session  # noqa: E402
import netboot_postboot as postboot  # noqa: E402
import netboot_recovery as recovery  # noqa: E402
import netboot_runtime as runtime  # noqa: E402

Json = dict[str, Any]
Inventory = dict[str, list[Json]]
ADDRESSES = {kind: f"hcloud_{kind}.brain" for kind in ("firewall", "ssh_key", "server")}
SETUP = "terraform_data.setup[0]"
MODULE_FILES = ("main.tf", "outputs.tf", ".terraform.lock.hcl")
require = recovery.require


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def binding(run_id: str) -> str:
    require(os.getenv("HCLOUD_TOKEN") and not os.getenv("HCLOUD_CONTEXT"),
            "Select a single project with its HCLOUD_TOKEN.")
    return hmac.digest(hetzner.project_key(), f"terraform-netboot:{run_id}".encode(), "sha256").hex()


def check_project(ledger: Json) -> None:
    require(ledger.get("method") == "terraform-netboot",
            "Use optical recovery for an optical ledger. Check the original provisioning method.")
    require(hmac.compare_digest(ledger["project_binding"], binding(ledger["run_id"])),
            "The recorded token-bound project differs.")


def inventory() -> Inventory:
    """Use the raw paginated API so IDs, attachments and auto-delete are available."""
    result: Inventory = {}
    for kind in (*ADDRESSES, "primary_ip", "volume", "image", "floating_ip", "load_balancer", "network"):
        entries = []
        filters = ("&type=snapshot", "&type=backup") if kind == "image" else ("",)
        for selector in filters:
            page = 1
            while True:
                plural = kind + "s"
                data = hetzner.hcloud("api", f"/{plural}?per_page=50&page={page}{selector}")
                entries.extend(data[plural])
                next_page = data["meta"]["pagination"]["next_page"]
                if next_page is None:
                    break
                require(next_page == page + 1, "Unexpected inventory pagination.")
                page += 1
        ids = [item["id"] for item in entries]
        require(all(type(i) is int and i > 0 for i in ids) and len(ids) == len(set(ids)),
                "Ambiguous project inventory. Inspect the project.")
        result[kind] = entries
    return result


def snapshot(live: Inventory) -> dict[str, list[int]]:
    return {kind: sorted(item["id"] for item in items) for kind, items in live.items()}


def check_server(ledger: Json, live: Inventory, vm: Json, firewall: int) -> None:
    net = vm["public_net"]
    require(vm["server_type"]["name"] == ledger["server_type"] == "cpx42"
            and vm["location"]["name"] == ledger["location"] == "hel1"
            and vm["image"]["name"] == "debian-13" and vm["iso"] is None
            and vm["volumes"] == [] and vm["private_net"] == [] and vm["backup_window"] is None
            and vm["load_balancers"] == [] and vm["placement_group"] is None
            and not vm["rescue_enabled"] and net["floating_ips"] == []
            and net["firewalls"] == [{"id": firewall, "status": "applied"}],
            "Unexpected server shape, boot image, attachments, backups or firewall.")
    assigned = [item for item in live["primary_ip"] if item["assignee_id"] == vm["id"]]
    require(len(assigned) == 2, "Expected exactly two assigned primary IPs.")
    for family in ("ipv4", "ipv6"):
        address = net[family]
        item = hetzner.one(assigned, "type", family)
        require(item["assignee_type"] == "server" and item["auto_delete"] is True
                and item["id"] == address["id"] == ledger.get(family + "_id", item["id"])
                and item["id"] not in ledger["initial_inventory"].get("primary_ip", []),
                "Primary IP identity, ownership or auto-delete differs.")
        if family == "ipv4":
            ip = str(ipaddress.IPv4Address(address["ip"]))
            require(ip == str(ipaddress.IPv4Address(item["ip"])), "IPv4 address differs.")
            field = "ipv4"
        else:
            subnet = ipaddress.IPv6Network(address["ip"])
            primary = item["ip"]
            primary_subnet = ipaddress.IPv6Network(primary if "/" in primary else f"{primary}/64")
            require(subnet.prefixlen == 64 and subnet == primary_subnet, "IPv6 network differs.")
            ip, field = str(subnet), "ipv6_network"
        if field in ledger:
            recorded = (str(ipaddress.IPv4Address(ledger[field])) if family == "ipv4"
                        else str(ipaddress.IPv6Network(ledger[field])))
            require(recorded == ip, "Recorded IP address changed.")
        ledger[field] = ip
        ledger[family + "_id"] = item["id"]


def reconcile(ledger: Json, live: Inventory, state: dict[str, int]) -> dict[str, int]:
    """Cross-check state, independent live IDs and ledger before proposing imports."""
    require(set(state) <= set(ADDRESSES.values()), "Foreign resources in the run state.")
    retiring = ledger.get("write_pending") == "destroy" or ledger["stage"] == "destroyed"
    missing: dict[str, int] = {}
    owned: dict[str, Json] = {}
    for kind, address in ADDRESSES.items():
        field = f"{kind}_id"
        saved, tracked = ledger.get(field), state.get(address)
        require(not (saved and tracked and saved != tracked), "State and ledger IDs differ.")
        require(not tracked or saved or ledger.get("write_pending") == "apply",
                "Unexpected state IDs outside the journaled apply.")
        number = saved or tracked
        candidates = [item for item in live[kind]
                      if item["id"] == number or "brain-run" in item["labels"]
                      or hetzner.LABEL in item["labels"] or item["name"] in
                      (f"brain-{ledger['run_id']}", hetzner.NAME, hetzner.FIREWALL)
                      or (kind == "ssh_key" and item["public_key"].split()[:2] ==
                          ledger["owner_ssh_public_key"].split())]
        if kind == "firewall" and not ledger.get("server_id"):
            require(not any(entry["type"] == "label_selector" for item in live[kind] for entry in item["applied_to"]),
                    "A project firewall selects servers by label. Use a dedicated project to ensure private ingress at creation.")
        if not candidates:
            require(not number or retiring, f"Recorded {kind} missing. Inspect the run.")
            continue
        if kind == "ssh_key" and any(obj["id"] in ledger["initial_inventory"].get(kind, [])
                                     and obj["public_key"].split()[:2] == ledger["owner_ssh_public_key"].split()
                                     for obj in candidates):
            raise SystemExit("The project already contains that SSH key. Supply a fresh owner-controlled "
                             "Ed25519 public key for this run or select a fresh project.")
        require(len(candidates) == 1 and type(number) is int and candidates[0]["id"] == number
                and number not in ledger["initial_inventory"].get(kind, []),
                f"Candidate {kind} IDs {[obj['id'] for obj in candidates]}. A saved ID is required for ownership.")
        obj = candidates[0]
        require(obj["name"] == f"brain-{ledger['run_id']}" and obj["labels"].get("brain-run") == ledger["run_id"],
                f"Live {kind} identity differs.")
        owned[kind] = obj
        ledger[field] = number
        if not tracked:
            missing[address] = int(obj["id"])

    vm = owned.get("server")
    ledger["power"] = vm.get("status") if vm else None
    if ledger["power"] == "off" and ledger.get("unlock_console") == "armed":
        ledger.pop("unlock_console")
    if not retiring and ledger["power"] == "off" and ledger["stage"] in (*postboot.VERIFIED, postboot.RECHECK_PENDING):
        if previous := ledger.get("boot_id") or ledger.get("last_verified_boot"):
            ledger["retired_boot_id"] = previous
        ledger.update(stage="unlock-required", boot_id=None)
    if "firewall" in owned:
        fw = owned["firewall"]
        attached = [(entry["type"], (entry.get("server") or {}).get("id")) for entry in fw["applied_to"]]
        require(fw["rules"] == [] and attached == ([("server", vm["id"])] if vm else []),
                "Firewall rules or attachments differ.")
    if "ssh_key" in owned:
        require(owned["ssh_key"]["public_key"].split()[:2] == ledger["owner_ssh_public_key"].split(),
                "SSH public key differs.")
    if vm:
        require("firewall" in owned and "ssh_key" in owned, "Missing run firewall or SSH key.")
        check_server(ledger, live, vm, owned["firewall"]["id"])

    current = snapshot(live)
    for kind, ids in current.items():
        allowed = {owned[kind]["id"]} if kind in owned else set()
        if kind == "primary_ip":
            allowed = {ledger.get("ipv4_id"), ledger.get("ipv6_id")}
        require(sorted(set(ids) - allowed) == ledger["initial_inventory"].get(kind, []),
                f"Project {kind} inventory changed outside this run. Inspect the IDs.")
    ledger["live_ids"] = {ADDRESSES[kind]: obj["id"] for kind, obj in owned.items()}

    if vm and not retiring and not missing:
        if ledger["stage"] in ("prepared", "planned"):
            ledger["stage"] = "created"
        ledger["write_pending"] = None
    elif owned and not retiring and not missing and ledger.get("write_pending") == "apply":
        started = ledger.get("started_creates")
        if started and set(started) <= set(state):
            ledger.update(stage="partial", write_pending=None)
    elif (ledger.get("write_pending") == "apply" and ledger.get("prewrite_rejection")
          and not state and current == ledger["initial_inventory"]):
        ledger.pop("review", None)
        ledger.update(stage="prepared", write_pending=None)
    if retiring and not state and current == ledger["initial_inventory"]:
        ledger.update(stage="destroyed", write_pending=None)
    return missing


def record_create_events(run: Path, ledger: Json, output: bytes, returncode: int | None) -> None:
    """Interrupted streams prove individual completed IDs; only terminal streams prove which requests started."""
    terminal = returncode in (0, 1)
    events = []
    for line in output.splitlines():
        try:
            events.append(json.loads(line))
        except ValueError:
            terminal = False
            break
    if not events or events[0].get("type") != "version" or events[0].get("terraform") != "1.16.2":
        return
    errors = [e["diagnostic"] for e in events if e.get("diagnostic", {}).get("severity") == "error"]
    if returncode == 1 and not errors:
        terminal = False
    kind_by_address = {addr: kind for kind, addr in ADDRESSES.items()}
    started: set[str] = set()
    for event in events:
        if not event["type"].startswith("apply_"):
            continue
        hook = event["hook"]
        addr = hook["resource"]["addr"]
        if addr == SETUP and ledger.get("setup_server") is True:
            require(hook["action"] == "create", "Unexpected setup event.")
            continue
        require(addr in kind_by_address and hook["action"] == "create", "Unexpected Terraform apply event.")
        if event["type"] == "apply_start":
            started.add(addr)
        require(addr in started, "Incomplete Terraform event stream.")
        if event["type"] == "apply_complete" and hook.get("id_key") == "id":
            number = int(hook["id_value"])
            field = kind_by_address[addr] + "_id"
            require(number > 0 and ledger.get(field, number) == number, "Terraform reported a different ID.")
            ledger[field] = number
    if terminal:
        ledger["started_creates"] = sorted(started)
        # These saved-plan checks run before the graph can submit a provider request.
        if (returncode == 1 and len(errors) == len(events) - 1 and errors
                and all(e.get("summary") in ("Saved plan is stale", "Saved plan does not apply to the given state",
                                             "Error acquiring the state lock") for e in errors)):
            ledger["prewrite_rejection"] = True
    recovery.write_ledger(run, ledger)


def terraform_env(run: Path) -> dict[str, str]:
    # Never inherit workspace, CLI arguments, provider endpoint or credentials selectors.
    env = {key: os.environ[key] for key in ("PATH", "HCLOUD_TOKEN", "HTTPS_PROXY", "HTTP_PROXY",
           "NO_PROXY", "https_proxy", "http_proxy", "no_proxy", "SSL_CERT_FILE", "SSL_CERT_DIR")
           if key in os.environ}
    env.update(HOME=str(run), TF_CLI_CONFIG_FILE=os.devnull, TF_INPUT="0", CHECKPOINT_DISABLE="1",
               TF_DATA_DIR=str(run / "tf-data"), TF_IN_AUTOMATION="1")
    return env


def tf(run: Path, *args: str, journal: Json | None = None) -> str:
    env = terraform_env(run)
    try:
        result = subprocess.run(["terraform", f"-chdir={run / 'terraform'}", *args],
                                env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=600)
    except subprocess.TimeoutExpired as error:
        if journal is not None and error.output:
            record_create_events(run, journal, error.output, None)
        raise
    if journal is not None:
        record_create_events(run, journal, result.stdout, result.returncode)
    if result.returncode:
        # Keep stderr and the public seed out of terminal transcripts.
        raise SystemExit(f"Terraform {args[0]} failed. Check the private run and use status before retrying.")
    return result.stdout.decode()


def split_marker(resources: list[Json], ledger: Json) -> tuple[list[Json], Json | None]:
    cloud: list[Json] = []
    local: list[Json] = []
    for item in resources:
        (local if item["address"] == SETUP else cloud).append(item)
    if not local:
        return cloud, None
    item = local[0]
    require(ledger.get("setup_server") is True and len(local) == 1 and item["mode"] == "managed"
            and item["type"] == "terraform_data" and item["name"] == "setup" and item["index"] == 0
            and item["provider_name"] == "terraform.io/builtin/terraform"
            and not item.get("previous_address") and not item.get("deposed"), "Unexpected local Terraform resource.")
    return cloud, item


def marker_id(values: Json, ledger: Json, ids: dict[str, int]) -> str:
    number = str(values["id"])
    observed = values["input"]
    expected = {addr: ids.get(addr, ledger.get(kind + "_id")) for kind, addr in ADDRESSES.items()}
    require(re.fullmatch(r"[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}", number)
            and ledger.get("setup_resource_id", number) == number
            and observed == {"run_id": ledger["run_id"], "ids": expected}
            and all(type(v) is int and v > 0 for v in observed["ids"].values()),
            "The local setup record does not match this run and its cloud IDs.")
    return number


def state_ids(run: Path, ledger: Json) -> dict[str, int]:
    state = json.loads(tf(run, "show", "-json"))
    module = state.get("values", {}).get("root_module", {})
    require(not module.get("child_modules"), "Foreign child module in the run state.")
    cloud, marker = split_marker(module.get("resources", []), ledger)
    ids: dict[str, int] = {}
    for item in cloud:
        addr = item["address"]
        require(addr in ADDRESSES.values() and addr not in ids and item["mode"] == "managed",
                "Foreign or duplicate Terraform state resource.")
        number = int(item["values"]["id"])
        require(number > 0, "Invalid state ID.")
        ids[addr] = number
    if marker:
        require(ids or ledger.get("write_pending") != "destroy", "A local resource remains. Inspect the state.")
        ledger["setup_resource_id"] = marker_id(marker["values"], ledger, ids)
    else:
        # Status can reimport proven cloud IDs after state loss. A local marker cannot be imported.
        ledger.pop("setup_resource_id", None)
    return ids


def review_graph(changes: list[Json], ledger: Json, ids: dict[str, int], destroy: bool) -> list[str]:
    cloud, marker = split_marker(changes, ledger)
    lines = review_changes(cloud, ids, destroy)
    if not ledger.get("setup_server") or (destroy and marker is None and "setup_resource_id" not in ledger):
        return lines
    if marker is None:
        raise SystemExit("Missing local setup record. Inspect this run before proceeding.")
    change = marker["change"]
    require(not change.get("importing"), "Unexpected setup import.")
    if not ids and not destroy:
        require(change["actions"] == ["create"] and change["before"] is None
                and change["after"]["input"] == {"run_id": ledger["run_id"], "ids": {}}
                and change["after_unknown"]["input"]["ids"] == dict.fromkeys(ADDRESSES.values(), True),
                "The saved plan must wait for Goose server verification on these new cloud resources.")
        lines.append("Continue through encrypted installation and a verified private Goose server. "
                     "Press Return at the disk prompt to approve erasure. --unlock-once permits one boot. No model message.")
    else:
        require(change["actions"] == (["delete"] if destroy else ["no-op"])
                and "setup_resource_id" in ledger,
                "Do not repeat installation. Inspect status, resume the original run or review a destroy plan.")
        marker_id(change["before"], ledger, ids)
        if not destroy:
            marker_id(change["after"], ledger, ids)
        lines.append("Remove local setup record only." if destroy else "Setup record unchanged. No new connection test.")
    return lines


def review_changes(changes: list[Json], ids: dict[str, int], destroy: bool) -> list[str]:
    reviewed: dict[str, str] = {}
    for item in changes:
        addr, change = item["address"], item["change"]
        require(addr in ADDRESSES.values() and addr not in reviewed and not item.get("previous_address")
                and not item.get("deposed") and not change.get("importing"), "Unexpected plan resource.")
        actions = change["actions"]
        before = change["before"]
        if addr in ids:
            require(before and int(before["id"]) == ids[addr] and
                    actions == (["delete"] if destroy else ["no-op"]), "Unapproved existing resource change.")
        else:
            require(not destroy and before is None and actions == ["create"], "Unapproved resource action.")
        reviewed[addr] = actions[0]
    require(set(reviewed) == (set(ids) if destroy else set(ADDRESSES.values())),
            "Plan omits a resource or contains an unexpected action.")
    return [f"{addr} {action}" + (f" ID {ids[addr]}" if addr in ids else "")
            for addr, action in sorted(reviewed.items())]


def price(ledger: Json) -> str:
    kind = hetzner.hcloud("server-type", "describe", ledger["server_type"])
    location = hetzner.one(kind["locations"], "name", ledger["location"])
    require(kind["name"] == "cpx42" and kind["architecture"] == "x86"
            and location["available"] is True, "Approved shape is unavailable.")
    base, ipv4, currency = hetzner.monthly_prices(kind["id"], ledger["location"])
    return (f"{kind['cores']} vCPU, {kind['memory']} GB RAM, {kind['disk']} GB disk. "
            f"Monthly gross server {base} + IPv4 {ipv4} = {base+ipv4:.2f} {currency}. "
            "Powered-off servers incur charges. Excess traffic is billed separately.")


def prepare(run: Path, args: argparse.Namespace) -> Json:
    require(args.project and args.ssh_public_key and args.identity and args.recipient,
            "First plan needs --project, --ssh-public-key, --identity and --recipient. See plan --help.")
    require(re.fullmatch(r"[\w .-]{1,80}", args.project), "Choose a short printable project label.")
    run_id = args.run_id or secrets.token_hex(12)
    require(re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,46}[a-z0-9])?", run_id), "Invalid run ID.")
    identity = args.identity.absolute()
    revision = runtime.git(ROOT, "rev-parse", "HEAD")
    scope = binding(run_id)
    recovery.preflight(identity, args.recipient)
    os.environ["BRAIN_SSH_PUB"] = str(args.ssh_public_key.absolute())
    public = autoinstall.public_key()
    require(public, "Supply the owner's public Ed25519 key.")
    # Render with the same verified release used by the optical installer.
    with tempfile.TemporaryDirectory(dir=run) as tmp:
        profile = Path(tmp) / "base-profile"
        profile.write_bytes(autoinstall.release()["user-data"])
        subprocess.run([sys.executable, str(ROOT / "installer/ubuntu/render.py"), "--base-profile", str(profile),
                        "--run-id", run_id, "--recipient", args.recipient, "--out", tmp],
                       check=True, timeout=30, stdin=subprocess.DEVNULL, env={"PATH": os.environ["PATH"]})
        seed = (Path(tmp) / "user-data").read_bytes()
    require(0 < len(seed) <= 32768, "Rendered user data exceeds the byte limit.")
    live = inventory()
    ledger = dict(module_sha256={name: digest((MODULE / name).read_bytes()) for name in MODULE_FILES},
                  method="terraform-netboot", runtime_rev=revision, project=args.project, project_binding=scope, run_id=run_id,
                  stage="prepared", write_pending=None, initial_inventory=snapshot(live), setup_server=args.through_server,
                  recipient=args.recipient, identity_file=str(identity), server_type="cpx42", location="hel1",
                  owner_ssh_public_key=public, seed_sha256=digest(seed))
    reconcile(ledger, live, {})
    variables = {key: ledger[key] for key in ("run_id", "server_type", "location", "owner_ssh_public_key")}
    variables["user_data"] = seed.decode()
    variables["setup_server"] = ledger["setup_server"]
    payload = json.dumps(variables).encode()
    ledger["inputs_sha256"] = digest(payload)
    (run / "inputs.json").write_bytes(payload)
    recovery.write_ledger(run, ledger)
    return ledger


def setup_module(run: Path, ledger: Json) -> None:
    workspace = run / "terraform"
    require(not workspace.is_symlink() and not (run / "tf-data").is_symlink(),
            "Choose the original private Terraform workspace.")
    workspace.mkdir(exist_ok=True)
    for path in workspace.iterdir():
        require(path.is_file() and not path.is_symlink() and
                (path.name in MODULE_FILES or path.name in ("terraform.tfstate", "terraform.tfstate.backup",
                                                            ".terraform.tfstate.lock.info")),
                "Unexpected file or state lock in the Terraform workspace.")
    for name in MODULE_FILES:
        local, source = workspace / name, MODULE / name
        require(digest(source.read_bytes()) == ledger["module_sha256"][name],
                "Select the Terraform module revision recorded for this run.")
        if local.exists():
            require(local.read_bytes() == source.read_bytes(), "Use the reviewed runtime revision for this run.")
        else:
            shutil.copyfile(source, local)
    require(digest(recovery.private_read(run / "inputs.json", 100000)) == ledger["inputs_sha256"],
            "The recorded immutable Terraform inputs changed.")
    # Terraform validates the current platform's installed provider against the lock
    # without contacting the registry. A partial extraction can leave its directory.
    try:
        tf(run, "validate", "-no-color")
    except SystemExit:
        tf(run, "init", "-input=false", "-lockfile=readonly", "-no-color")
        tf(run, "validate", "-no-color")


def inspect_run(run: Path, ledger: Json, allow_import: bool) -> dict[str, int]:
    # The local backend locks the state inode with POSIX fcntl. Its .lock.info
    # is diagnostic metadata and can survive the process which held the lock.
    state_path = run / "terraform/terraform.tfstate"
    fd = os.open(state_path, os.O_CREAT | os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    with os.fdopen(fd, "rb") as state:
        require(stat.S_ISREG(os.fstat(state.fileno()).st_mode), "Expected a regular Terraform state file.")
        try:
            fcntl.lockf(state, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except (BlockingIOError, PermissionError):
            raise SystemExit("An active Terraform writer holds the local state. Resume when it exits.") from None
        ids = state_ids(run, ledger)
        missing = reconcile(ledger, inventory(), ids)
        if missing:
            require(allow_import, "State recovery needed. Run status, then review a new plan.")
            ledger.pop("review", None)
        recovery.write_ledger(run, ledger)
    if missing:
        for addr, number in missing.items():
            tf(run, "import", "-input=false", "-lock-timeout=10s", f"-var-file={run / 'inputs.json'}",
               addr, str(number))
        return inspect_run(run, ledger, allow_import=False)
    return ids


def review(run: Path, ledger: Json, ids: dict[str, int], destroy: bool) -> Json:
    plan = run / "review.tfplan"
    data = json.loads(tf(run, "show", "-json", str(plan)))
    require(data.get("complete") is True and not data.get("errored") and not data.get("deferred_changes")
            and not data.get("action_invocations"),
            "Incomplete plan or unexpected provider action. Inspect the run.")
    variables = {name: item["value"] for name, item in data["variables"].items()}
    require(variables == json.loads(recovery.private_read(run / "inputs.json", 100000)),
            "The saved plan uses different run inputs.")
    # A destroy retry can refresh already deleted resources out of state. Require exactly
    # the IDs that still exist now, including when rechecking a previously saved plan.
    if destroy:
        ids = ledger["live_ids"]
    require(variables["setup_server"] is ledger.get("setup_server"), "The approved setup mode changed.")
    lines = review_graph(data.get("resource_changes", []), ledger, ids, destroy)
    amount = price(ledger) if not destroy and ADDRESSES["server"] not in ids else ""
    header = (f"{'Destroy' if destroy else 'Apply'} project {ledger['project']} "
              f"(token binding {ledger['project_binding'][:12]}), run {ledger['run_id']}, "
              f"debian-13 on {ledger['server_type']} in {ledger['location']}, "
              f"seed SHA-256 {ledger['seed_sha256']}")
    summary = [header, *lines]
    if amount:
        summary.append(amount)
    if destroy and ledger.get("server_id"):
        summary.append(f"Auto-delete primary IP IDs {ledger.get('ipv4_id')}, {ledger.get('ipv6_id')}.")
    fingerprint = digest(plan.read_bytes())
    consent = hmac.digest(hetzner.project_key(), json.dumps([fingerprint, summary]).encode(), "sha256").hex()[:20]
    return {"action": "destroy" if destroy else "apply", "code": consent,
            "plan_sha256": fingerprint, "summary": summary}


def console_ready() -> None:
    mac_prompt.require_owner_tty()
    require(sys.stdin is not None and not select.select([sys.stdin.fileno()], [], [], 0)[0],
            "Leave the owner terminal input empty until the exact disk appears.")
    try:
        from websockets.sync.client import connect
        from websockets.typing import Subprotocol
        require(callable(connect) and callable(Subprotocol) and 15 <= int(version("websockets").split(".")[0]) <= 17,
                "Install websockets 15–17 for console access.")
        installer_console.decode_qr((64, 64), bytes(64 * 64 * 2), allow_blank=True)
    except (ImportError, AttributeError, OSError, ValueError):
        raise SystemExit("Check websockets 15–17, Pillow and zxing-cpp in this Python environment.") from None


def mac_node() -> str:
    tailnet = json.loads(goose_server.capture("tailscale", "status", "--json"))
    node = tailnet.get("Self") or {}
    require(tailnet.get("BackendState") == "Running" and node.get("Online") is True and not node.get("Expired")
            and isinstance(node.get("ID"), str) and node["ID"], "Connect the Mac to the intended Tailscale account first.")
    return str(node["ID"])


def server_inputs(run: Path, ledger: Json, args: argparse.Namespace) -> tuple[netboot_install.Inputs, str]:
    require(sys.platform == "darwin" and ledger["stage"] == "planned" and not ledger.get("server_id")
            and args.backup and args.unlock_once == 1,
            "Use a fresh server plan on the original Mac with --backup and --unlock-once.")
    console_ready()
    backup = args.backup
    parent = backup.parent.resolve(strict=True)
    require(not backup.exists() and not backup.is_symlink() and not parent.is_relative_to(run)
            and parent.is_dir() and os.access(parent, os.W_OK | os.X_OK)
            and not any((p / ".git").exists() for p in (parent, *parent.parents)),
            "Choose a new writable backup file outside the run and Git.")
    node = mac_node()
    with tempfile.TemporaryDirectory(dir=run) as folder:
        public = Path(folder) / "owner.pub"
        public.write_text(ledger["owner_ssh_public_key"] + "\n")
        try:
            goose_server.capture("ssh-add", "-T", str(public))
        except (OSError, subprocess.SubprocessError):
            raise SystemExit("Load the matching Ed25519 signer in the Mac SSH agent first.") from None
    inputs = netboot_install.Inputs(
        backup=parent / backup.name,
        ts_authkey=netboot_credentials.required("TS_AUTHKEY", args.ts_authkey, args.ask_keys),
        together_api_key=netboot_credentials.required("TOGETHER_API_KEY", args.together_api_key, args.ask_keys))
    require(mac_node() == node, "The Mac changed Tailscale accounts during setup.")
    return inputs, node


def apply_server(run: Path, ledger: Json, flags: list[str], prepared: tuple[netboot_install.Inputs, str],
                  lock_fd: int) -> None:
    """Reconcile live resources without starting any Terraform commands under its writer lock."""
    inputs, node = prepared

    def events(output: bytes, returncode: int | None) -> None:
        recovery.verify_lock(run / "run.lock", lock_fd)
        require(recovery.load_ledger(run) == ledger, "Run changed. Preserve its latest records and inspect status.")
        record_create_events(run, ledger, output, returncode)

    def complete(ids: dict[str, int], guard: Callable[[], None]) -> None:
        require(ledger["stage"] == "planned" and ledger.get("write_pending") == "apply"
                and ids == {addr: ledger.get(kind + "_id") for kind, addr in ADDRESSES.items()},
                "Creation events do not confirm these resources. Inspect status.")

        def refresh() -> None:
            guard()
            check_project(ledger)
            recovery.verify_lock(run / "run.lock", lock_fd)
            require(mac_node() == node, "The Mac changed Tailscale accounts. Inspect the original run.")
            current = recovery.load_ledger(run)
            require(current == ledger, "Run changed during setup. Inspect status.")
            observed = dict(ledger)
            require(not reconcile(observed, inventory(), ids) and observed["live_ids"] == ids,
                    "Cloud and Terraform IDs do not match.")
            guard()
            if observed != current:
                require(recovery.load_ledger(run) == current, "Run changed during inventory.")
                recovery.write_ledger(run, observed)
                ledger.clear()
                ledger.update(observed)

        refresh()
        netboot_install.complete(run, ledger, inputs, refresh, lock_fd, guard=guard)
        refresh()
        require(ledger["stage"] == "setup-verified" and ledger.get("boot_id") and ledger.get("tls_pin")
                and ledger.get("pairing_sha256"),
                "The live server proof is incomplete. Inspect status.")

    try:
        netboot_session.apply(["terraform", f"-chdir={run / 'terraform'}", *flags], terraform_env(run),
                              run, ledger["run_id"], events, complete)
    except netboot_session.NotStarted:
        require(recovery.load_ledger(run) == ledger, "Run changed before Terraform startup. Inspect status.")
        ledger["prewrite_rejection"] = True
        recovery.write_ledger(run, ledger)
        raise SystemExit("Terraform could not start. Check status and review a new plan.") from None
    require(ledger["stage"] == "setup-verified", "Server verification did not complete. Inspect status.")


def operate(action: str, args: argparse.Namespace, run: Path, ledger: Json) -> None:
    revision = runtime.ledger_revision(ledger, args.recovery_server)
    require(revision == runtime.git(ROOT, "rev-parse", "HEAD"), "Select the recorded runtime revision.")
    check_project(ledger)
    if action == "resume":
        if args.step in ("inspect-console", "inspect-disk", "recover", "power-on", "unlock-console"):
            require(ledger.get("write_pending") is None, "Use status to reconcile the pending cloud write first.")
        if args.step == "inspect-console":
            require(ledger["stage"] in ("created", "disk-approved", "unlock-required"),
                    "Inspect only the active installer or an unverified boot. Check status.")
        postboot.begin_recheck(run, ledger, args.step)
    setup_module(run, ledger)
    selecting = action == "plan" or (action == "destroy" and not args.approve)
    ids = inspect_run(run, ledger, selecting or action == "status")
    if action == "status":
        print(json.dumps({key: ledger.get(key) for key in ("project", "run_id", "stage", "write_pending",
              "server_id", "firewall_id", "ssh_key_id", "ipv4_id", "ipv6_id", "ipv4", "ipv6_network",
              "method", "power", "unlock_console", "runtime_rev", "boot_id", "tailnet_ip", "ssh_pin", "tls_pin",
              "setup_server", "setup_resource_id")}, indent=2))
        return
    require(ledger["stage"] != "destroyed", "This run was retired. Select a fresh run.")
    destroy = action == "destroy"
    require(ledger["stage"] != "partial" or destroy, "Retire the verified partial deployment with a reviewed destroy plan.")
    pending = ledger.get("write_pending")
    require(not pending or (pending == "destroy" and destroy),
            "A cloud write is unresolved. Use status to verify IDs before another operation.")
    if action == "resume":
        require(set(ids) == set(ADDRESSES.values()), "Reconcile the original server and all resource IDs first.")
        def confirm_shutdown() -> None:
            recovery.verify_lock(run / "run.lock", args.lock_fd)
            check_project(ledger)
            require(recovery.load_ledger(run) == ledger, "Run changed before power-on. Inspect status.")
            current = inspect_run(run, ledger, allow_import=False)
            require(current == ids and ledger["power"] == "off", "Server changed before power-on. Inspect status.")

        postboot.postboot(run, ledger, args, refresh=confirm_shutdown if args.step == "power-on" else None)
        return
    if not destroy and ADDRESSES["server"] not in ids:
        recovery.preflight(Path(ledger["identity_file"]), ledger["recipient"])
    if destroy:
        require(ids, "No verified deployment to retire.")
    plan = run / "review.tfplan"
    if selecting:
        ledger.pop("review", None)
        recovery.write_ledger(run, ledger)
        flags = ["-destroy"] if destroy else []
        tf(run, "plan", "-input=false", "-lock-timeout=10s", *flags,
           f"-var-file={run / 'inputs.json'}", f"-out={plan}")
        saved = review(run, ledger, ids, destroy)
        ledger["review"] = saved
        if ledger["stage"] == "prepared":
            ledger["stage"] = "planned"
        recovery.write_ledger(run, ledger)
        print(*saved["summary"], f"Approval code {saved['code']}", sep="\n")
        return
    saved = ledger.get("review") or {}
    require(saved.get("action") == action and args.approve and hmac.compare_digest(saved["code"], args.approve),
            "Select the saved plan and obtain its explicit approval.")
    require(review(run, ledger, ids, destroy) == saved, "Plan or price changed. Review a new plan.")
    if not destroy and set(ids) == set(ADDRESSES.values()):
        ledger.pop("review")
        recovery.write_ledger(run, ledger)
        print(f"No changes to run {ledger['run_id']}.")
        return
    inputs = None
    if not destroy and ledger.get("setup_server"):
        inputs = server_inputs(run, ledger, args)
        recovery.verify_lock(run / "run.lock", args.lock_fd)
        require(recovery.load_ledger(run) == ledger, "Run changed during preparation. Inspect status.")
        check_project(ledger)
        console_ready()
        require(inspect_run(run, ledger, allow_import=False) == ids and review(run, ledger, ids, False) == saved,
                "The plan or price changed during preparation. Review a new plan.")
        require(recovery.load_ledger(run) == ledger, "Run changed during review. Inspect status.")
    elif not destroy:
        require(args.backup is None and not args.ask_keys and not args.unlock_once,
                "Select --through-server on the first plan.")
    ledger.update(write_pending=action)
    ledger["approved_" + action] = saved
    ledger.pop("review")
    ledger.pop("started_creates", None)
    ledger.pop("prewrite_rejection", None)
    recovery.write_ledger(run, ledger)
    flags = ["apply", "-json", "-input=false", "-lock-timeout=10s", str(plan)]
    if inputs is None:
        tf(run, *flags, journal=None if destroy else ledger)
    else:
        print("Applying the approved plan. Keep this terminal open for the disk confirmation.", flush=True)
        apply_server(run, ledger, flags, inputs, args.lock_fd)
    inspect_run(run, ledger, allow_import=False)
    if inputs is not None:
        require(ledger.get("setup_resource_id") and ledger["stage"] == "setup-verified" and ledger.get("tailnet_ip"),
                "Failed to confirm the completed server state. Inspect status.")
    require(not ledger.get("write_pending"), "Write outcome uncertain. Run status to reconcile.")
    print(f"Run {ledger['run_id']} stage {ledger['stage']}. Server ID {ledger.get('server_id')}.")
    if inputs is not None:
        print(f"Verified private server https://{ledger['tailnet_ip']}:3284")
        print('For manual pairing, run brain resume "$RUN" --step pairing in your private terminal.')


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, epilog="Use an explicit HCLOUD_TOKEN. "
        "Choose a persistent private RUN_DIR outside Git. Review one saved plan before authorizing its code.")
    commands = parser.add_subparsers(dest="action", required=True)
    for action in ("plan", "apply", "status", "destroy", "resume"):
        cmd = commands.add_parser(action, allow_abbrev=False)
        cmd.add_argument("run_dir", type=Path)
        if action == "resume":
            cmd.add_argument("--step", choices=postboot.STEPS, action="append", required=True)
            cmd.add_argument("--backup", type=Path, action="append", help="separate absolute encrypted backup for recover")
            cmd.add_argument("--approve-disk", action="append",
                             help="full offer SHA-256 from inspect-disk, only after explicit disk consent")
            credential = cmd.add_mutually_exclusive_group()
            credential.add_argument("--browser", action="store_true", help="show the private sign-in link for manual use at --step enroll")
            credential.add_argument("--ask-key", action="store_true",
                                    help="prompt privately in the foreground terminal for a missing service key")
            cmd.add_argument("--ip", help="Tailscale IPv4 shown on the authenticated server console")
            cmd.add_argument("--ssh-pin", help="Ed25519 SHA256 fingerprint shown on the same console")
        if action == "apply":
            cmd.add_argument("--backup", type=Path, action="append",
                             help="new absolute path outside this run for the second encrypted recovery copy")
            cmd.add_argument("--ask-keys", action="store_true",
                             help="prompt in this terminal for missing Tailscale and Together keys")
            cmd.add_argument("--unlock-once", action="count", default=0,
                             help="allow the confirmed server to power on and unlock once after installation")
        if action in ("apply", "destroy"):
            cmd.add_argument("--approve", required=action == "apply",
                             help="code of the reviewed purchase or destruction plan; obtain owner consent first")
        if action == "plan":
            cmd.add_argument("--through-server", action="store_true",
                             help="keep one apply open through private Goose server verification")
            cmd.add_argument("--project", help="human display name of the project selected by HCLOUD_TOKEN")
            cmd.add_argument("--run-id", help="optional unique run ID for the first plan")
            cmd.add_argument("--ssh-public-key", type=Path, help="owner-supplied Ed25519 .pub file for first plan")
            cmd.add_argument("--identity", type=Path, help="owner's local age identity for first plan")
            cmd.add_argument("--recipient", help="matching public age recipient for first plan")
    args = parser.parse_args()
    if args.action == "apply":
        if args.backup is not None:
            require(len(args.backup) == 1 and args.backup[0].is_absolute(),
                    "Choose one absolute --backup for the server apply.")
            args.backup = args.backup[0]
        require(args.unlock_once == int(args.backup is not None), "Use --backup with exactly one --unlock-once.")
        require(not args.ask_keys or args.backup is not None, "Use --ask-keys only with --backup.")
    if args.action == "resume":
        require(len(args.step) == 1, "Choose a single resume step.")
        args.step = args.step[0]
        if args.backup is not None or args.approve_disk is not None:
            require(args.step == "recover" and len(args.backup or []) == len(args.approve_disk or []) == 1
                    and args.backup[0].is_absolute() and re.fullmatch("[a-f0-9]{64}", args.approve_disk[0]),
                    "Use --step recover with one absolute --backup and one full --approve-disk digest.")
            args.backup, args.approve_disk = args.backup[0], args.approve_disk[0]
        require(not args.browser or args.step == "enroll", "Choose --browser only for --step enroll.")
        require(not args.ask_key or args.step in ("enroll", "together"), "Choose --ask-key only for enroll or together.")
        require(args.step in ("verify-guest", "together", "verify-server", "pairing") or (args.ip is None and args.ssh_pin is None),
                "Supply SSH pins at verify-guest.")
    netboot_credentials.take(args)
    selected = os.environ.get("BRAIN_RECOVERY_SERVER_ID")
    args.recovery_server = int(selected) if selected is not None else None
    os.umask(0o077)
    run = args.run_dir.absolute()
    resolved = run.resolve()
    require(not any((parent / ".git").exists() for parent in (resolved, *resolved.parents)),
            "Keep the run directory outside Git.")
    if args.action == "plan":
        run.mkdir(parents=True, exist_ok=True, mode=0o700)
    status = run.lstat()
    require(stat.S_ISDIR(status.st_mode) and status.st_uid == os.getuid() and stat.S_IMODE(status.st_mode) == 0o700,
            "Choose an owner-private mode-0700 run directory.")
    run = resolved

    with recovery.exclusive(run / "run.lock") as lock_fd:
        args.lock_fd = lock_fd
        if (run / "ledger.json").exists():
            ledger = recovery.load_ledger(run)
            if args.action == "plan":
                require(not any((args.project, args.run_id, args.ssh_public_key, args.identity, args.recipient,
                                 args.through_server)),
                        "The run is already prepared. Resume with plan RUN_DIR.")
        else:
            require(args.action == "plan" and set(p.name for p in run.iterdir()) == {"run.lock"},
                    "Select an empty private directory for the first plan.")
            ledger = prepare(run, args)
        operate(args.action, args, run, ledger)
    if args.action == "resume" and args.step in ("inspect-disk", "recover"):
        if args.step == "inspect-disk" or args.backup is not None:
            recovery.disk_handoff(run, ledger, args.backup, args.approve_disk)
            return
        require(sys.platform == "darwin", "Use the owner's foreground Mac for the recovery handoff.")
        server = args.recovery_server if args.recovery_server is not None else ledger["server_id"]
        recovery.launch_recovery(run, server, mac_prompt.launch)


def cli() -> None:
    try:
        main()
    except (OSError, ValueError, InvalidOperation, KeyError, TypeError, RuntimeError, subprocess.SubprocessError):
        sys.exit("Could not verify the run. Inspect the private state and project inventory before retrying.")
