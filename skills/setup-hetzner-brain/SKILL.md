---
name: setup-hetzner-brain
description: Use when someone wants to set up a private Goose brain on Hetzner Cloud with encrypted Ubuntu, Tailscale and Together AI, or resume an interrupted first installation.
---

# Set up a Hetzner brain

Automate the server up to pairing. Use CLIs on a trusted remote Linux runner and the brain only. Leave the user's computer, Desktop, coding agents, existing data and unrelated infrastructure alone. If running on a personal computer, use an approved remote execution environment or guide the owner in a remote shell. Never inspect or configure their workstation.

Work one checkpoint at a time. Run the steps within reach. Reserve purchase approval, disk confirmation, sign-in and secrets for the owner. Never request a passphrase, token, pairing key, sign-in URL or raw console log in chat. No console recording or shell tracing. Resolve paths from this skill's directory.

## 1. Identify the starting point

Follow [CLI access](references/cli.md) for Python 3, `hcloud` and a dedicated project token injected as `HCLOUD_TOKEN`. Confirm the correct project, access to its web console, a funded [Together project](https://api.together.ai/settings/projects/~current/api-keys) and an independent disk passphrase. The owner should restrict Tailscale access to approved devices on TCP 3284 before joining. Never replace a shared policy.

Check `hcloud server list` and `hcloud firewall list` privately. Reconcile prior attempts by numeric ID and the saved `brain-install` label. Run `python3 scripts/hetzner.py status "$SERVER_ID"` for a known brain.

| Observed state | Action |
| --- | --- |
| Fresh project | Quote below. The installation files travel with the creation request. No Mac copy, public SSH, hosted download or runner tailnet membership required. |
| Server purchased, installer waiting | Skip purchase. Use [existing server delivery](references/autoinstall.md) if this server predates v2 or shows the ordinary installer. |
| Ubuntu installed or disk writes started | Never restart the installer. Check the current stage privately and [resume](references/autoinstall.md). |
| Unknown target, conflicting IDs, unexpected firewall or volume | Stop. Do not rebuild, delete or buy another server. |

## 2. Purchase only for a fresh installation

On the runner, find a nearby x86 type, typically 4 vCPUs and 8 GB. Set `TYPE` and `LOCATION` to catalog names and `ISO_ID` to the numeric public Ubuntu Server 24.04 LTS amd64 installer ID.

```bash
hcloud location list
hcloud server-type list
hcloud iso list --type public --architecture x86
python3 scripts/hetzner.py quote "$TYPE" "$LOCATION" "$ISO_ID"
```

Show the project, location, hardware, disk size, ISO and monthly gross estimate including IPv4. Explain separately billed usage and continuing charges while powered off. The single-disk server has IPv4 and IPv6 and blocks unsolicited public inbound traffic. The ISO must recognize Hetzner cloud-init data. Explain the [fallback](references/autoinstall.md) if it does not.

**Wait for explicit approval of this purchase.** The printed code identifies a quote and installer digest. It does not grant consent. After approval set `APPROVAL` to that code.

```bash
python3 scripts/hetzner.py create "$TYPE" "$LOCATION" "$ISO_ID" "$APPROVAL"
```

Record the server ID, firewall ID, label value, ISO ID, disk size and profile digest. Never repeat a write after a timeout without reconciling inventory and billing. If only the original unused firewall exists, confirm the purchase again and append `--firewall-id "$FIREWALL_ID"`. A changed quote, token or installer requires review.

## 3. Guide the private prompts

Follow [Ubuntu installation and recovery](references/autoinstall.md). The intended sequence is Ubuntu storage and administrator screens, first disk unlock, Tailscale authorization and a hidden Together prompt. The owner must select LUKS and approve the exact fresh disk. The first-boot service installs dependencies, configures UFW, joins Tailscale and runs Goose's authenticated check.

When Ubuntu reports a completed install and asks to remove media, verify the saved IDs and label with the owner. Only then eject from the runner. Let Ubuntu finish rebooting.

```bash
python3 scripts/hetzner.py eject "$SERVER_ID" "$ISO_ID" "$APPROVAL" --installed
python3 scripts/hetzner.py status "$SERVER_ID"
```

## 4. Verify and hand off

Require `running`, `ISO None` and the server's positive and negative pairing checks. If available, [check the certificate from an authorized tailnet host](references/console.md). Otherwise mark remote reachability untested.

Offer one separately billed Together request. Only with consent, run `sudo bash /opt/brain-setup/scripts/check-together.sh --allow-charge` on the brain. It sends “Say hi.” with a one-token output limit. Never retry a paid call automatically.

Return the **server ID, private URL, certificate SHA-256 fingerprint, server checks, remote check and Together result**. Distinguish skipped, failed and owner-reported checks. Desktop chat and persistence remain untested. Give the owner `sudo cut -d= -f2- /etc/personal-ai/pairing.env` to run privately. Never execute or capture it yourself. Remind them to revoke temporary access, unlock after reboot and test an independent encrypted backup before personal use. Stop before pairing.
