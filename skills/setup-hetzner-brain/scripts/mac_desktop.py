"""Pair a fresh Goose Desktop 1.50.1 profile or check its private connection."""
import argparse
from collections.abc import Callable
import getpass
import hashlib
import http.client
import ipaddress
import json
import os
from pathlib import Path
import re
import ssl
import subprocess
import sys
import tempfile
import time
from typing import Any, TypedDict
import warnings

APP = "/Applications/Goose.app"
SOCKET_ERROR = "Could not check Desktop connections. Inspect Goose before retrying."
PROFILE = Path.home() / "Library/Application Support/Goose/settings.json"


class Pairing(TypedDict):
    enabled: bool
    url: str
    certFingerprint: str
    workingDir: str
    secret: str


def require(ok: object, message: str) -> None:
    if not ok:
        sys.exit(message)


def require_peer(data: dict[str, Any], ip: str) -> None:
    require(data.get("BackendState") == "Running", "Reconnect Tailscale on the Mac.")
    peers = [p for p in data["Peer"].values() if ip in p.get("TailscaleIPs", [])]
    require(len(peers) == 1 and peers[0].get("HostName") == "ai-brain" and peers[0].get("Online") is True
            and peers[0].get("Expired", False) is False and isinstance(peers[0]["TailscaleIPs"], list)
            and peers[0]["TailscaleIPs"].count(ip) == 1,
            "Expected ai-brain offline or missing. Verify the device and unlock the disk.")


def authenticate(ip: str, pin: str, secret: str, port: int = 3284) -> None:
    # Goose uses a self-signed leaf. Authenticate this very socket before sending a header.
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    tls.check_hostname = False
    tls.verify_mode = ssl.CERT_NONE
    client = http.client.HTTPSConnection(ip, port, timeout=8, context=tls)
    try:
        client.connect()
        client.auto_open = False
        cert = client.sock.getpeercert(binary_form=True) if client.sock else None
        if not cert:
            sys.exit("Missing Goose TLS certificate. Stop and check the server console.")
        digest = hashlib.sha256(cert).digest().hex(":").upper()
        require(digest == pin, "Goose TLS fingerprint mismatch. Stop and check the server console.")
        payload = {"jsonrpc": "2.0", "id": 1, "method": "initialize",
                   "params": {"protocolVersion": 1, "clientCapabilities": {}}}
        client.request("POST", "/acp", body=json.dumps(payload),
                       headers={"Content-Type": "application/json", "X-Secret-Key": secret,
                                "Accept": "application/json, text/event-stream"})
        reply = client.getresponse()
        require(reply.status == 200, "Goose refused ACP initialization. Check the private pairing.")
        message = json.loads(reply.read(262144))
        require(message.get("jsonrpc") == "2.0" and type(message.get("id")) is int
                and message["id"] == 1 and "error" not in message,
                "Unexpected ACP response. Stop before sending.")
        result = message.get("result", {})
        require(type(result.get("protocolVersion")) is int and result["protocolVersion"] == 1
                and result.get("agentCapabilities", {}).get("loadSession") is True,
                "No authenticated ACP session support. Stop before sending.")
    finally:
        client.close()


def child_env() -> dict[str, str]:
    return {k: os.environ[k] for k in ("PATH", "HOME", "SSH_AUTH_SOCK", "LANG") if k in os.environ}


def capture(*args: str) -> str:
    return subprocess.run(args, check=True, capture_output=True, timeout=10, text=True, env=child_env()).stdout.strip()


def connected(records: str, ip: str, executable: Callable[[str], str]) -> bool:
    pid = ""
    has_name = False
    matches = []
    for row in records.splitlines():
        if row.startswith("p"):
            require((not pid or has_name) and row[1:].isdigit(), SOCKET_ERROR)
            pid, has_name = row[1:], False
        elif row.startswith("n"):
            require(pid and row[1:].strip(), SOCKET_ERROR)
            has_name = True
            if row.endswith(f"->{ip}:3284"):
                matches.append(pid)
        else:
            require(pid and row.startswith(("c", "f")), SOCKET_ERROR)
    require(not records or has_name, SOCKET_ERROR)
    return any(executable(pid).startswith(APP + "/Contents/") for pid in matches)


def desktop_socket(ip: str) -> bool:
    result = subprocess.run(["/usr/sbin/lsof", "-nP", "-a", "-iTCP@" + ip + ":3284",
                             "-sTCP:ESTABLISHED", "-Fpn"], capture_output=True, text=True, timeout=8, env=child_env())
    if result.returncode == 1 and not result.stdout and not result.stderr:
        return False
    require(result.returncode == 0 and result.stdout and not result.stderr, SOCKET_ERROR)
    return connected(result.stdout, ip, lambda pid: capture("/bin/ps", "-p", pid, "-o", "comm="))


def profile(data: bytes) -> dict[str, Any]:
    try:
        obj = json.loads(data)
        if isinstance(obj, dict) and isinstance(obj.get("externalGoosed", {}), dict):
            return obj
    except ValueError:
        pass
    sys.exit("Invalid Desktop settings. Preserve the file and check Desktop privately.")


def pairing(ip: str, pin: str, key: object) -> Pairing:
    if not isinstance(key, str) or not re.fullmatch("[0-9a-f]{64}", key):
        sys.exit("Missing or invalid pairing key.")
    return Pairing(enabled=True, url=f"https://{ip}:3284", certFingerprint=pin, workingDir="/data/goose", secret=key)


def backend_settings(path: Path) -> tuple[dict[str, Any], str]:
    require(path.is_file() and not path.is_symlink(), "Restore the original Desktop settings.")
    backend = profile(path.read_bytes()).get("externalGoosed", {})
    # A normal quit can rewrite unrelated preferences and reorder settings.
    digest = hashlib.sha256(json.dumps(backend, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    return backend, digest


def verify(path: Path, ip: str, pin: str, *, verified_pairing: str | None = None) -> str:
    backend, digest = backend_settings(path)
    require(verified_pairing is None or verified_pairing == digest,
            "Desktop pairing changed. Restore the original verified pairing before retrying.")
    expected = pairing(ip, pin, backend.get("secret"))
    require(backend.get("enabled") is True and all(backend.get(k) == v for k, v in expected.items()),
            "Desktop settings mismatch. Check the external backend and restart Desktop.")
    authenticate(ip, pin, expected["secret"])
    if not desktop_socket(ip):
        require(verified_pairing is not None, "No active Goose Desktop connection to this brain. Restart Desktop and verify again.")
        require_quit()
        require(backend_settings(path)[1] == digest, "Desktop pairing changed before launch.")
        open_desktop(ip)
    require(backend_settings(path)[1] == digest, "Desktop pairing changed during verification.")
    print("Verified Desktop settings, signed-in peer, TLS, authenticated ACP and a live Desktop connection.")
    return digest


def blank(data: bytes) -> dict[str, Any]:
    obj = profile(data)
    old = obj.get("externalGoosed", {})
    require(not any(old.values()), "Existing pairing or preferences. Preserve them and use manual pairing.")
    return obj


def save(path: Path, before: bytes, settings: Pairing) -> None:
    obj = blank(before)
    obj["externalGoosed"] = settings
    with tempfile.TemporaryDirectory(dir=path.parent) as work:
        tmp = Path(work) / "settings.json"
        with tmp.open("x") as out:
            os.fchmod(out.fileno(), 0o600)
            json.dump(obj, out)
            out.flush()
            os.fsync(out.fileno())
        require(not path.is_symlink() and path.read_bytes() == before, "Settings changed. No update made.")
        os.replace(tmp, path)


def private_key(ip: str, ssh_pin: str, public: Path | None = None, *, password: str | None = None) -> str:
    if password is None:
        require(sys.stdin.isatty() and sys.stdout.isatty(), "Use a private Mac Terminal.")
        with warnings.catch_warnings():
            warnings.simplefilter("error", getpass.GetPassWarning)
            password = getpass.getpass("Ubuntu password for brainadmin (hidden): ")
    require(password and "\r" not in password and "\n" not in password, "Expected one password.")
    # No PTY or terminal echo. The password goes only to sudo over pinned OpenSSH.
    ssh = Path(__file__).with_name("mac_ssh.py")
    identity = ["--identity-public", str(public)] if public else []
    result = subprocess.run([sys.executable, "-IB", str(ssh), *identity, ip, ssh_pin,
                             "sudo -kS -p '' cat /etc/personal-ai/pairing.env"],
                            input=(password + "\n").encode(), capture_output=True, timeout=30, env=child_env())
    require(b"SSH host key mismatch" not in result.stderr, "SSH host key mismatch. Stop and check the console.")
    record = re.fullmatch(rb"GOOSE_SERVER__SECRET_KEY=([a-f0-9]{64})\n?", result.stdout)
    if result.returncode or not record:
        sys.exit("Private SSH or sudo failed. Check the host pin and Ubuntu password.")
    return record[1].decode()


def require_quit() -> None:
    result = subprocess.run(["/usr/bin/pgrep", "-x", "Goose"], capture_output=True, timeout=5, env=child_env())
    require(result.returncode == 1 and not result.stdout and not result.stderr,
            "Could not confirm Goose Desktop is quit. Check the app before retrying.")


def open_desktop(ip: str) -> None:
    subprocess.run(["/usr/bin/open", "-a", APP], check=True, timeout=10, env=child_env())
    for _ in range(20):
        if desktop_socket(ip):
            return
        time.sleep(1)
    sys.exit("No active Goose Desktop connection. Check Desktop and run verify before sending.")


def install(ip: str, pin: str, ssh_pin: str, public: Path | None = None, *, password: str | None = None) -> None:
    require_quit()
    before = PROFILE.read_bytes()
    blank(before)
    print(f"Pair Goose Desktop to https://{ip}:3284. This saves the pairing key in local Desktop settings.")
    key = private_key(ip, ssh_pin, public, password=password)
    authenticate(ip, pin, key)
    require_quit()
    save(PROFILE, before, pairing(ip, pin, key))
    open_desktop(ip)


def connect(ip: str, pin: str, ssh_pin: str | None = None, public: Path | None = None,
            *, password: str | None = None, verified_pairing: str | None = None) -> str:
    try:
        require(sys.platform == "darwin" and ipaddress.IPv4Address(ip) in ipaddress.ip_network("100.64.0.0/10"),
                "Use the Mac and the verified Tailscale IPv4 address.")
        require(re.fullmatch(r"(?:[0-9A-F]{2}:){31}[0-9A-F]{2}", pin), "Expected colon-separated TLS SHA-256.")
        if ssh_pin is not None:
            require(verified_pairing is None, "Preserve the verified Desktop pairing.")
            require(re.fullmatch(r"SHA256:[A-Za-z0-9+/]{43}", ssh_pin), "Expected verified SSH pin.")
        require(capture("/usr/bin/plutil", "-extract", "CFBundleShortVersionString", "raw",
                        APP + "/Contents/Info.plist") == "1.50.1", "Use manual pairing for other Desktop versions.")
        require(PROFILE.is_file() and not PROFILE.is_symlink(), "Initialize Desktop first and check the settings path.")
        require_peer(json.loads(capture("tailscale", "status", "--json")), ip)
        if ssh_pin is not None:
            install(ip, pin, ssh_pin, public, password=password)
        return verify(PROFILE, ip, pin, verified_pairing=verified_pairing)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, http.client.HTTPException,
            subprocess.SubprocessError, getpass.GetPassWarning):
        raise SystemExit("Desktop check stopped. Inspect Tailscale, private SSH and Goose before retrying.") from None


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("pair", "verify"))
    parser.add_argument("ip", type=ipaddress.IPv4Address)
    parser.add_argument("tls")
    parser.add_argument("ssh", nargs="?")
    parser.add_argument("--identity-public", type=Path)
    args = parser.parse_args()
    ssh_pin = (args.ssh or "") if args.mode == "pair" else None
    connect(str(args.ip), args.tls.upper(), ssh_pin, args.identity_public)


if __name__ == "__main__":
    main()
