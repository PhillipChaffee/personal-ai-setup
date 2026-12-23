---
name: setup-hetzner-brain
description: Use when someone wants a private Goose brain on Hetzner Cloud from a Mac or Linux host, needs to resume an encrypted Ubuntu install, or sees the language menu despite Hetzner user data.
---

# Set up a Hetzner brain

Use the owner's authorized Mac or trusted Linux host. Keep the brain private behind a deny-inbound cloud firewall. Preserve disk confirmation, LUKS, verified SSH and private credential entry. Keep coding agents and policy changes out of base setup.

Work from this skill directory. Guide one private action at a time. Never ask for credentials, sign-in URLs, console screenshots or raw logs in chat. Disable tracing and console recording.

## Before spending

Follow [CLI access](references/cli.md) to select one project and a public key, check Tailscale and prepare Python. Confirm the owner has web console access, a recovery plan and a funded Together account. Check that existing tailnet grants limit TCP 22 and 3284 to authorized devices. Leave shared policies unchanged.

Save a private local ledger outside Git with project, run ID, inventory, quote, profile SHA-256, approval label, resource IDs and stages. Use `hcloud all list -o json` with the same explicit context as the helper. Record only IDs and ownership metadata. For disposable trials choose a unique `BRAIN_RUN` before quoting and prepare [cleanup](references/cli.md) first.

| State | Next action |
| --- | --- |
| New project, no prior attempt | Quote below. |
| Timeout or interrupted purchase | Reconcile server, firewall and primary IP IDs and `brain-install` labels. Run `python3 scripts/hetzner.py status "$SERVER_ID"`. Never blindly retry. |
| Matching unused firewall only | Confirm the failed request settled, reconfirm purchase and supply its verified numeric `--firewall-id` to create. |
| Fresh live ISO at language menu | Use load below. |
| Disk writes started or Ubuntu installed | [Resume](references/autoinstall.md). Never restart installation. |
| Uncertain identity, extra storage, unexpected rules or data | Stop and investigate. |

## Quote and create

Choose live catalog names for TYPE and LOCATION and the numeric public Ubuntu Server 24.04 amd64 ISO_ID. Use one shell environment throughout.

```bash
hcloud server-type list
hcloud iso list --type public --architecture x86
python3 scripts/hetzner.py quote "$TYPE" "$LOCATION" "$ISO_ID"
```

Present the project, hardware, disk, location, ISO, gross pricing including IPv4 and separately billed usage. Powered-off servers still incur charges. **Wait for explicit purchase approval within the quoted scope.** The printed code identifies the quote. It grants no consent. Set APPROVAL to that code after approval. Requote on changes.

```bash
python3 scripts/hetzner.py create "$TYPE" "$LOCATION" "$ISO_ID" "$APPROVAL"
```

Save IDs immediately. Verify one applied empty firewall, both primary IPs and the approved ISO. The helper boots only after checking the powered-off target.

## Load and install

On the identified fresh server, allow the ISO to reach the language menu. Follow [Ubuntu installation](references/autoinstall.md) and run the guarded loader before any disk writes.

```bash
python3 scripts/hetzner.py load "$SERVER_ID" "$ISO_ID" "$APPROVAL" --fresh
```

Confirm guided storage appears. Hand the console to the owner for LUKS, review of the exact disk and erase confirmation. For identity, use [private Mac entry](references/autoinstall.md) at the first empty password field. Only eject after Ubuntu reports successful installation and asks to remove media.

```bash
python3 scripts/hetzner.py eject "$SERVER_ID" "$ISO_ID" "$APPROVAL" --installed
python3 scripts/hetzner.py status "$SERVER_ID"
```

Have the owner unlock. On a Mac, use [enroll](references/autoinstall.md) to open Tailscale approval directly in their browser. Never send the link through chat. Verify [Mac SSH and TLS](references/console.md) against console fingerprints. Use [private Mac prompts](references/console.md) for Together and owner-only pairing. The Mac launcher closes its own window on success.

## Verify and hand off

Require running, ISO None, encrypted storage and swap, private listeners, valid and invalid Goose authentication, and Mac certificate verification. Give the owner the server ID, private HTTPS URL, fingerprint, checks and outstanding tests. Only the owner reveals the 64-character Goose **Secret Key** in the private pairing window. Keep the Together key on the server.

Pair Goose Desktop under [Settings → Agent → External Backend (ACP) → Use external backend](https://goose-docs.ai/docs/guides/remote-goose-server/) on Mac 1.50.1. Set **Remote Working Directory** to `/data/goose` even if labeled optional. Follow [Desktop reconnect](references/console.md) after saving or rebooting. At an external backend error choose **Quit**. The default retry disables the remote connection.

Obtain separate approval before billed requests. Explain that one Desktop message can trigger multiple provider requests through tools or automatic naming. If the owner sets a strict request limit, proceed only when that limit can be enforced. With approval, test a synthetic chat, reconnect, reboot and unlock, then reopen the same conversation. Verify the server history. The optional `sudo bash /opt/brain-setup/scripts/check-together.sh --allow-charge` is a separate billed request. If the probe reports changed defaults, check the active session model instead of overwriting configuration. Never retry automatically. Distinguish observed, owner-reported and skipped checks. Remind the owner to test an encrypted backup.

## Common mistakes

| Shortcut | Risk |
| --- | --- |
| Boot the stock cloud image to fix NoCloud | Skips encrypted installation. |
| Publish a seed or open SSH for delivery | The verified loader needs neither. |
| Treat a timeout as an empty project | A billable server may already exist. |
| Trust a key scan alone | Compare the independent console fingerprint before login. |
