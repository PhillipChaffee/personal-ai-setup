"""Remove service keys before starting children. Keep only the selected step or supervised setup inputs."""
import argparse
import os
import re
import subprocess
import sys

AUTH_KEY = re.compile(r"tskey-auth-[A-Za-z0-9]{8,32}-[A-Za-z0-9_-]{20,128}")
PROMPTS = {
    "TS_AUTHKEY": "Enter a one-use Tailscale auth key for this Mac's tailnet. "
                  "Enable Ephemeral for a temporary trial. Leave it off for a permanent brain.",
    "TOGETHER_API_KEY": "Enter the API key for your Together project. Keep your Goose pairing key separate.",
}


def checked(name: str, value: str) -> str:
    if value and value == os.environ.get("HCLOUD_TOKEN"):
        raise SystemExit(f"Invalid {name}. Keep the project management credential separate.")
    if name == "TS_AUTHKEY" and AUTH_KEY.fullmatch(value):
        return value
    if name == "TOGETHER_API_KEY" and not value.startswith(("tskey-", "tgo_")):
        # Legacy project keys are opaque. A modern project prefix alone carries no key material.
        body = value.removeprefix("tgp_v1_")
        if re.fullmatch(r"[A-Za-z0-9._=-]+", body) and re.search(r"[A-Za-z0-9]", body):
            return value
    raise SystemExit("Invalid TS_AUTHKEY." if name == "TS_AUTHKEY" else "Invalid TOGETHER_API_KEY.")


def ask(name: str) -> str:
    if sys.platform != "darwin" or name not in PROMPTS:
        raise SystemExit("Use the owner's Mac for a private Tailscale or Together prompt.")
    script = f'''activate
set replyRecord to display dialog "{PROMPTS[name]}" default answer "" with hidden answer buttons {{"Cancel", "Continue"}} default button "Continue" cancel button "Cancel" with title "Private Brain Setup" giving up after 300
if gave up of replyRecord then error number -128
return text returned of replyRecord
'''
    try:
        result = subprocess.run(["/usr/bin/osascript", "-"], input=script.encode(), capture_output=True,
                                timeout=310, env={})
        if result.returncode == 0 and result.stdout.endswith(b"\n"):
            return checked(name, result.stdout[:-1].decode("ascii"))
    except (OSError, UnicodeError, subprocess.SubprocessError):
        pass
    raise SystemExit("Private credential entry cancelled, unavailable or timed out.")


def take(args: argparse.Namespace) -> None:
    together = os.environ.pop("TOGETHER_API_KEY", None)
    enrollment = os.environ.pop("TS_AUTHKEY", None)
    if args.action == "apply" and args.backup is not None:
        args.together_api_key = together
        args.ts_authkey = enrollment
    if args.action == "resume":
        if args.step == "together":
            args.together_api_key = together
        elif args.step == "enroll":
            args.ts_authkey = enrollment


def required(name: str, value: str | None, ask_keys: bool) -> str:
    if value is not None:
        return checked(name, value)
    if ask_keys:
        return ask(name)
    raise SystemExit(f"Missing {name}. Supply it privately or authorize a masked prompt with --ask-keys.")
