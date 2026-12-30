"""Verify the private Goose server from the Mac without sending a model request."""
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
from typing import Any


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


def private_key(ip: str, ssh_pin: str, public: Path, *, password: str) -> str:
    require(password and "\r" not in password and "\n" not in password, "Expected one password.")
    # No PTY or terminal echo. The password goes only to sudo over pinned OpenSSH.
    ssh = Path(__file__).with_name("mac_ssh.py")
    result = subprocess.run([sys.executable, "-IB", str(ssh), "--identity-public", str(public), ip, ssh_pin,
                             "sudo -kS -p '' cat /etc/personal-ai/pairing.env"],
                            input=(password + "\n").encode(), capture_output=True, timeout=30, env=child_env())
    require(b"SSH host key mismatch" not in result.stderr, "SSH host key mismatch. Stop and check the console.")
    record = re.fullmatch(rb"GOOSE_SERVER__SECRET_KEY=([a-f0-9]{64})\n?", result.stdout)
    if result.returncode or not record:
        sys.exit("Private SSH or sudo failed. Check the host pin and Ubuntu password.")
    return record[1].decode()


def verify(ip: str, tls: str, ssh_pin: str, public: Path, *, password: str) -> str:
    """Return the in-memory pairing key only after authenticated ACP initialization."""
    try:
        require(sys.platform == "darwin" and ipaddress.IPv4Address(ip) in ipaddress.ip_network("100.64.0.0/10"),
                "Use the Mac and the verified Tailscale IPv4 address.")
        require(re.fullmatch(r"(?:[0-9A-F]{2}:){31}[0-9A-F]{2}", tls), "Expected colon-separated TLS SHA-256.")
        require(re.fullmatch(r"SHA256:[A-Za-z0-9+/]{43}", ssh_pin), "Expected verified SSH pin.")
        require_peer(json.loads(capture("tailscale", "status", "--json")), ip)
        key = private_key(ip, ssh_pin, public, password=password)
        authenticate(ip, tls, key)
        return key
    except (OSError, ValueError, KeyError, TypeError, AttributeError, http.client.HTTPException,
            subprocess.SubprocessError):
        raise SystemExit("Goose check stopped. Inspect Tailscale, private SSH and the server before retrying.") from None
