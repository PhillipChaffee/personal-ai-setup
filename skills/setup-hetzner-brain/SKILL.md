---
name: setup-hetzner-brain
description: Use when someone wants a private Goose brain on Hetzner Cloud from a Mac or Linux host, asks for one Terraform apply through Desktop, needs to resume a Terraform network boot or encrypted optical install, sees a pending recovery receipt or Tailscale sign-in error (403), or cannot reconnect Goose Desktop over Tailscale.
---

# Set up a Hetzner brain

Run the setup for the owner from this skill directory. On a prepared Mac, [Terraform network boot](references/netboot.md) can finish through Goose Desktop without Terminal windows, browser sign-in or typing passwords. Check for missing keys before spending. Honor existing approvals within their exact scope.

Use the owner's authorized Mac. The optical fallback also supports a trusted Linux host. Keep LUKS, verified SSH and the deny-inbound firewall. Leave coding agents and shared policies alone. Disable tracing and recording. Keep credentials, sign-in links, console images and raw logs out of chat.

## Choose the installation method

For an interrupted run, find the original private run directory and provisioning method first. A server visible in Hetzner can belong to another run. If the ledger or Terraform state is missing, recover the owner's private records and reconcile ownership before any write.

| Situation | Where to start |
| --- | --- |
| Existing Terraform run or pending recovery receipt | Follow [Start with the original run](references/netboot.md). Use its recorded runtime and `status`. Preserve state and both encrypted copies. Older runs keep their private prompts. |
| Existing optical or manual install | Resume with the recorded `brain-install` label and IDs below or follow the [original manual path](references/console.md). |
| Fresh CPX42 in Helsinki (`hel1`) with the owner's Mac and the [Fresh purchase prerequisites](references/netboot.md) | **Default to [Terraform network boot](references/netboot.md).** Follow that guide from the one-time checks through Desktop verification. Skip all optical steps below. |
| Inspection before first power-on, another supported x86 shape or location, or a Linux runner | Use the powered-off optical route below or the [manual console route](references/console.md). |

For a fresh Mac installation requested in **one Terraform apply**, follow [One apply through Desktop](references/netboot.md#one-apply-through-desktop) from the first plan. Use the pinned launcher with live input. Keep the same apply open through the disk and unlock decisions. Completion requires a successful exit with `desktop-verified`. For a stopped apply, use status and recover the same run.

**Explain firewall timing before purchase.** Terraform includes the deny-inbound firewall in the create request. Debian starts immediately. The skill verifies the applied firewall after boot and before disk confirmation. Get the owner's approval for the quoted purchase and separate approval to erase the identified disk. Paid model tests need their own bounded approval.

## Before spending on an optical install

**The rest of this installation procedure is for optical installs only.** Follow [CLI access](references/cli.md) to select one project and a public key, check Tailscale and prepare Python. Confirm the owner has web console access, a recovery plan and a funded Together account. Check that existing tailnet grants limit TCP 22 and 3284 to authorized devices. Leave shared policies unchanged.

Save a private local ledger outside Git with project, run ID, inventory, quote, profile SHA-256, approval label, resource IDs and stages. Use `hcloud all list -o json` with the same explicit context as the helper. Record only IDs and ownership metadata. For disposable trials choose a unique `BRAIN_RUN` before quoting and prepare [cleanup](references/cli.md) first.

| State | Next action |
| --- | --- |
| New project, no prior attempt | Quote below. |
| Timeout or interrupted purchase | Reconcile server, firewall and primary IP IDs and `brain-install` labels. Run `python3 scripts/hetzner.py status "$SERVER_ID"`. Never blindly retry. |
| Matching unused firewall only | Confirm the failed request settled, reconfirm purchase and supply its verified numeric `--firewall-id` to create. |
| Approved server still off before first boot | Follow [interrupted provisioning](references/autoinstall.md). |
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

Save IDs immediately. Compare live inventory with the ledger, including both primary IPs, backups and volumes. Status alone cannot prove first boot. Verify one applied empty firewall and the approved ISO. The helper boots only after checking the powered-off target.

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

Have the owner unlock the disk. On a Mac use [enroll](references/autoinstall.md) to open Tailscale approval in the owner's browser. Keep the link private. Follow [Mac verification](references/console.md) in order. Pin SSH first, finish Together setup in the private window, then check both listeners and the separate TLS fingerprint.

## Pair and verify

For a blank profile on Mac Desktop 1.50.1, quit Goose and run the first command below. The owner enters the Ubuntu password once in private. The helper saves the pairing key without displaying it and opens Desktop. Preserve any prior pairing. See [manual pairing and recovery](references/console.md) for other cases. The **Remote Working Directory** is `/data/goose`.

```bash
python3 scripts/mac_prompt.py connect "$BRAIN_IP" "$SSH_PIN" "$FINGERPRINT"
python3 scripts/mac_desktop.py verify "$BRAIN_IP" "$FINGERPRINT"
```

**Stop before sending** if verification fails. Run verify after pairing, reconnects and reboot. Require the expected Tailscale peer, saved fields, pinned TLS, authenticated ACP and a live Desktop socket. On a warning choose **Quit**. The default retry switches to local mode. After a reboot unlock the disk before reconnecting.

On the brain run `sudo bash /opt/brain-setup/scripts/check-together.sh --check-config` without billing. Preserve migrated provider settings. See [connection and provider recovery](references/console.md).

Obtain separate approval before paid tests. One Desktop message may trigger multiple provider requests. A strict request limit must be enforceable. Otherwise skip chat. Never retry automatically. With approval, test a synthetic chat, reopen the same session, reboot, unlock, verify again and test recall. Check server history and the session model.

Report server ID, private URL, verified fingerprints, encryption and swap, ISO removal, public port checks, valid and invalid authentication, owner confirmations and skipped tests. Remind the owner to test an encrypted backup.

## Common mistakes

| Stop when | Action |
| --- | --- |
| A local Desktop check fails | Wait for apply to exit. Use the original run and [recover its last proven step](references/netboot.md#start-with-the-original-run). Preserve the server and receipts. |
| A purchase times out | Reconcile the ledger and project before another write. |
| Terraform enrollment returns 403 or opens the wrong account | Check the tailnet in [First enrollment and HTTP 403](references/netboot.md). |
| The installer ignores metadata | Use the guarded loader. Keep public SSH closed. |
| A key scan or health check succeeds | Match independent fingerprints and verify Desktop. |
| Someone proposes a tunnel or a quick test send | Use the private listener directly. Verify without inference first. |
