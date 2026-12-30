# Terraform network boot and recovery

Use the owner's Mac for a new Helsinki CPX42 (`hel1`). The launcher automates the Hetzner console protocol. The owner runs the purchase command in an existing private terminal, reviews the live disk and presses Return to approve it. The server stays encrypted across reboots. Each later unlock needs separate permission.

| Situation | Start here |
| --- | --- |
| New server | [Prepare once](#fresh-purchase) and [select server verification on the first plan](#review-and-apply). |
| Interrupted purchase, setup or reboot | [Check the original run](#start-with-the-original-run) before any write. |
| Inspection before first power-on, another supported x86 shape or location, Linux or manual provisioning | Choose the [optical route](autoinstall.md#before-spending-on-an-optical-install) before purchase. |

## Run the pinned launcher

Give the owner the following shell function with the installed launcher's actual absolute path. Use the same [Python environment](cli.md) and account for the whole run. Disable recording and tracing. Never use app automation, open pop-ups, inspect a Desktop profile, copy secrets, or send local input on the owner's behalf. Stop on errors.

```bash
NETBOOT=/absolute/path/to/setup-hetzner-brain/scripts/netboot_runtime.py
brain() {
  python3 -IB "$NETBOOT" "$@"
}
```

For a fresh run the launcher verifies the checkout pinned by `runtime.rev` using its private cache or the official repository. Offline, put `--checkout /absolute/path/to/clean/trusted/release` before the command. Preserve changed checkouts. Use a clean copy containing the pin. Keep published pins reachable from a durable official ref.

## Start with the original run

Keep the original private `RUN` directory, ledger, Terraform state, age identity and both recovery files. **Never upgrade on resume.** The launcher uses the ledger's `runtime_rev`. Keep the first plan's **exact** `HCLOUD_TOKEN` with `HCLOUD_CONTEXT` unset through retirement. Even a same-project replacement fails ownership checks.

Run `brain status "$RUN"`. Match project, run ID, numeric server, firewall, SSH key, both primary IP IDs and addresses against the record and live inventory. Status reconciles proven IDs. Stop on unresolved writes, unknown resources, changed attachments or missing proof. Never buy again, adopt by name or reinstall after a timeout.

| What you find | Next step |
| --- | --- |
| Token lost or revoked | Preserve all records. Have an authorized project administrator reconcile the IDs independently before recovery or retirement. Charges can continue. |
| Missing or invalid `runtime_rev` | Restore the original ledger backup for this project, run and server. Otherwise stop for review. Never guess or edit the revision. |
| Older pin, including `5fff56b`, `b2a5626` or an interactive release | See [older runs](#older-runs-and-manual-recovery). Some commands are blocked because they can open apps or change settings. Never bypass that guard. |
| Current install interrupted | Check [receipt evidence](#if-the-receipt-is-uncertain). Resume from the last proven step. Never repeat an uncertain submission. |
| Previously verified guest | Follow [reboot and reconnect](#server-verification-and-reboot) with its existing enrollment and pins. |

## Fresh purchase

**Before spending**, check for nonempty variables without displaying values. Use the owner's trusted credential manager to supply the environment. Never inspect a Keychain, write to credential stores or pass secrets as arguments or Terraform variables. Guide the owner privately for missing keys.

| Input | Where to get it and when to use it |
| --- | --- |
| `HCLOUD_TOKEN` | For one dedicated project [create a read/write token](https://docs.hetzner.com/cloud/api/getting-started/generating-api-token/). Required before planning through retirement. Unset `HCLOUD_CONTEXT`. A CLI context cannot authenticate Terraform. |
| `TS_AUTHKEY` | For initial enrollment create a one-use [auth key](https://console.tailscale.com/admin/settings/keys) on the Mac's intended tailnet. Keep **Reusable off**. Select **Pre-approved** if device approval requires it and you have permission. Set **Ephemeral on** for disposable trials only. Leave it off for a lasting brain. |
| `TOGETHER_API_KEY` | [Create a project key](https://api.together.ai/settings/projects/~current/api-keys) in the funded Together project. Use a [project API key](https://docs.together.ai/docs/administration/api-keys) (`tgp_v1_`). A one-hour project key is an option for short trials only. Never use an organization-management key (`tgo_v1_`), Tailscale key or Desktop pairing secret. |

Use supplied keys directly. Have the owner prepare missing keys before spending. For missing service variables, use `--ask-keys` with consent on the fresh apply. Each missing key gets a hidden prompt in the same terminal. For staged recovery use `--step enroll --ask-key` or `--step together --ask-key` as appropriate. Stop on cancellation, invalid input or unsafe echo. Syntax checks cannot establish provider access or available credit.

### Mac checklist

- Check Git, Python 3.10+ with [console dependencies](cli.md), Terraform 1.16.2, locked hcloud provider 1.72.0, `hcloud api`, OpenSSH, `age` and `age-keygen`. Obtain authorization before installing anything.
- Set `PROJECT` to the token's project name. Choose a new empty absolute `RUN` path outside Git. The first plan creates it with mode 0700. Use absolute paths for the files below.
- Set `AGE_IDENTITY` to the owner's native age identity path. If missing on a new run, have the owner create it privately with `age-keygen -o "$AGE_IDENTITY"` and protect a separate copy. Use `age-keygen -y "$AGE_IDENTITY"` for the public `AGE_RECIPIENT`. Planning tests decryption.
- Set `BACKUP` to a new absolute file path in a protected directory outside `RUN`, available with the brain off.
- For `OWNER_PUB`, obtain a separate approved Ed25519 `.pub` file new to the project. Check `ssh-add -T "$OWNER_PUB"`. Have the owner enable a missing signer privately.
- Confirm exclusive Hetzner console access, Mac Tailscale login and grants restricting TCP 22 and 3284 to authorized devices. Preserve shared policy.
- Use the owner's existing foreground terminal for stdin, stdout and stderr. No redirects, pipes, terminal automation or other writers. Goose Desktop can be absent. For [trials](#retire-a-disposable-trial), record the initial project inventory and relevant tailnet IDs privately.

### Review and apply

For a new supported Mac install, include `--through-server` on the **first** plan. This is the default skill workflow. The raw module leaves setup off for infrastructure-only use in an independent workspace. Keep the launcher’s private run directory exclusively under launcher control.

```bash
brain plan "$RUN" --through-server --project "$PROJECT" --ssh-public-key "$OWNER_PUB" \
  --identity "$AGE_IDENTITY" --recipient "$AGE_RECIPIENT"
```

Present the saved plan, project, run, hardware, disk, location, gross monthly price including IPv4 and separate usage charges. Powered-off servers still cost money. Terraform requests the deny-inbound firewall at creation. Debian 13 starts immediately and boots verified Ubuntu 24.04.5 amd64 media. The skill verifies the applied firewall after boot and before disk approval.

After explicit approval of the unchanged quote, set `PURCHASE_CODE` to the full value from the `Approval code` line of the reviewed purchase plan. For both purchase and destruction, never infer a code from a display label, truncate it or reuse it. Honor approvals already given for the exact action. **Purchase and disk erasure need separate consent.**

#### One apply through server verification

Confirm the plan lists three cloud creates and a local wait for the private Goose server. With the owner's approval for that purchase and one power-on and unlock after installation, give **the owner** this command to run once in their existing private terminal. Append `--ask-keys` when needed. Have them supply missing Tailscale and Together keys only at the matching hidden prompts, before Terraform starts.

```bash
brain apply "$RUN" --approve "$PURCHASE_CODE" --backup "$BACKUP" --unlock-once
```

The launcher applies the saved plan once. Terraform holds the state lock while the Mac checks the cloud IDs and firewall, monitors installation and verifies the server. Leave it running. Never run a second command against this directory during apply.

1. **Check the displayed disk.** The owner compares project, run, server ID, serial, bytes and full offer hash. Wait for `Press Return to ERASE` and press Return once to approve this disk. `Ignored early Return` means a blank line arrived too soon. To decline, type `cancel` and press Return. Finish any partial cancellation. Never inject input for the owner. Cancellation can leave a billable server.
2. **Wait for the server.** `Disk confirmation received` acknowledges the owner’s choice. Do not press Return again. The launcher checks two independent encrypted copies and the unchanged live offer before submitting the receipt. It verifies shutdown, powers on the same server, unlocks this boot once, enrolls Tailscale, verifies the guest and configures Together. All remote keystrokes use the Hetzner console protocol.
3. **Stop at a successful exit with `setup-verified`.** Report the private URL and what was tested. No local application, pairing or paid test runs. A saved record or no-op plan cannot prove a fresh connection. For later use see [server verification and reboot](#server-verification-and-reboot).

**If apply stops**, keep the run, both copies and all receipts. After it exits use `brain status "$RUN"` and [recover the recorded stage](#start-with-the-original-run). A failed local step can leave the server running. Never repeat the purchase, disk receipt, unlock or enrollment to clear a Terraform error. A changed or already attempted enrollment prompt requires [independent review](#first-enrollment-and-http-403). Resume the original steps below or use a separately approved [retirement](#retire-a-disposable-trial).

#### Staged purchase

For an existing staged plan made without `--through-server`, apply only its reviewed infrastructure. Continue with [disk recovery](#disk-receipt-and-lost-acknowledgments).

```bash
brain apply "$RUN" --approve "$PURCHASE_CODE"
brain status "$RUN"
```

On interruption [reconcile the same run](#start-with-the-original-run). Only after reconciliation, re-plan if needed with `brain plan "$RUN"` and get approval for any changed quote.

## Disk receipt and lost acknowledgments

For a current `created` run, check all IDs, both addresses, the applied empty firewall and zero attached volumes. Use the private console exclusively.

**Wait for each transition.** Poll `brain status "$RUN"` for `running` or `off`. Use the prompt check only [on supported releases](#start-with-the-original-run) while `running` with no pending cloud write or interrupted SSH confirmation. Run `brain resume "$RUN" --step inspect-console`. It reads once without typing and returns one label.

| Stage and expected prompt | Wait for |
| --- | --- |
| `created`, installer disk offer before `inspect-disk` | `offer` |
| `disk-approved` or `unlock-required`, armed encrypted disk prompt before `unlock-console` | `unlock` |
| First `disk-approved` boot, Tailscale request before `enroll` | `join` |
| Same initial boot, SSH confirmation before `verify-guest` | `ssh` |

On `waiting` or an expected power transition, repeat the check. Pause at most 30 seconds and return control between checks. Stop after 20 minutes per transition or immediately on any error, uncertainty or unexpected label, including a previous prompt. Preserve and [reconcile the original run](#start-with-the-original-run). Skip the probe for `receipt-pending`, `recheck-pending` and established connections. For a previously verified guest at `unlock-required`, check only for `unlock`.

On `295d725`, `waiting` can persist when Ubuntu puts both `Mounting root file system` and `/scripts/local-top` before the unlock prompt on one line. `1cf8072` and the current reader recognize that layout. At the wait limit, stop and reconcile the same run before [manual recovery](#older-runs-and-manual-recovery). Never change the pin or type on `waiting`.

A label grants no permission. Each action must recheck its target and prompt. Never probe with an input step or repeat uncertain input, including a receipt, password, Tailscale key or Return.

Wait for `offer`, then read the disk evidence without accepting the offer.

```bash
brain resume "$RUN" --step inspect-disk
```

Check `project`, `run_id`, `server_id`, `disk_serial`, `disk_bytes` and `offer_sha256` against the intended purchase. Set `OFFER_SHA256` to the full lowercase digest. It identifies the offer. **The owner runs recovery in their own terminal, waits for `Press Return to ERASE` and presses Return once to approve this exact disk.** Never treat an earlier confirmation or a digest as permission.

```bash
brain resume "$RUN" --step recover --backup "$BACKUP" --approve-disk "$OFFER_SHA256"
```

The helper saves, decrypts and compares both independent encrypted files, rechecks the live target and unchanged offer, then submits the receipt permitting erasure. Require the matching acceptance QR (ACK) and `disk-approved`. While installation finishes, poll only `brain status "$RUN"` for `off` within the same wait limit. Continue to [private unlock](#private-unlock-and-installed-proof).

### If the receipt is uncertain

Keep the original identity, run and backup path. Status shows the recorded stage. Only the installer can show the live ACK. A matching binding, closed approval window or power change cannot settle `receipt-pending`. Check the [original version](#older-runs-and-manual-recovery) before using any fallback.

| Evidence | Safe action |
| --- | --- |
| Identical original offer still present | Recheck both files. Require fresh erase consent before repeating recovery on that exact offer. |
| Matching original ACK | Reconcile with the original recovery command, backup and digest. The launcher verifies the copies without sending another receipt or asking for another erase. |
| ACK expired and guest installed | If off, use `--step power-on` on this run. Use [manual unlock](#older-runs-and-manual-recovery). If enrollment is needed, use private console sign-in. Require both verified copies and [independent proof of the same booted disk](#verify-the-guest). |
| Changed offer, missing proof, expired window with no installed evidence, or uncertain screen | Stop. Preserve both copies. Never reload the installer or resend blindly. |
| Destruction pending or completed | Keep installation stopped. Reconcile retirement with original state. |

## Private unlock and installed proof

**With explicit permission for private unlock on this boot**, reserve the console exclusively and leave it untouched. Require observed power `off` on the same `disk-approved` or previously verified `unlock-required` run. Use its helper to power on.

```bash
brain resume "$RUN" --step power-on
brain status "$RUN"
```

Poll status for `running`. Require a fresh `unlock_console` value of `armed`, then [wait for `unlock`](#disk-receipt-and-lost-acknowledgments). Never submit on `null` or `attempted`.

```bash
brain resume "$RUN" --step unlock-console
```

The helper requires two direct frames matching the exact supported Ubuntu 1280×800 `brain-crypt` prompt. It checks both recovery files and records `attempted` before typing once. A saved status or a screen alone cannot prove a hidden field is empty. Never automate after manual input, shared access, an interruption, a stale boot or an uncertain result. On an unfamiliar layout stop for [private recovery](#older-runs-and-manual-recovery). After a successful submission continue to enrollment or verify the existing guest. Only fresh guest proof confirms boot.

### First enrollment and HTTP 403

On a new, unpaired `disk-approved` server only, run the following steps individually. Keep the console exclusive. [Wait for `join`](#disk-receipt-and-lost-acknowledgments) before enrollment and `ssh` before first guest verification.

```bash
brain resume "$RUN" --step enroll
brain resume "$RUN" --step verify-guest
brain resume "$RUN" --step together
```

1. `enroll` checks the fresh JOIN QR for this run, server and disk. It encrypts `TS_AUTHKEY`, checks the unchanged request and submits once. On interruption check enrollment privately before proceeding. Never automatically retry a key or switch to a browser.
2. `verify-guest` reads the SSH QR from the same private console. It matches the exact online peer ID and IPv4, pins the Ed25519 fingerprint and verifies the guest on that boot before confirming the unchanged prompt. For a trial privately record the actual tailnet, device ID and address.
3. `together` sends the checked administrator password over pinned SSH once first boot exits. It writes the project key only if missing. It then verifies the same boot, provider configuration, private listeners, TLS and authenticated ACP. A complete guest needs no new service key.

### Wrong account or stalled enrollment

On HTTP 403, a wrong account or expired QR, recheck project and numeric server with `brain status "$RUN"`. **Stop** on prior pairing, verified endpoint, `tailnet_ip`, `ssh_pin` or `tls_pin`. Preserve enrollment and pairing. A 403 alone never justifies logout.

Use the authenticated server console only. Let sign-in finish or time out. Reach a verified shell before typing commands. Compare `BackendState` and `CurrentTailnet.MagicDNSSuffix` privately with `tailscale status --json` on both machines. Preserve other devices, subscriptions and policy.

| Server state | Action |
| --- | --- |
| `Running` on the correct tailnet | Reuse it. Continue with SSH proof. |
| `NeedsMachineAuth` on the correct tailnet | Have the authorized administrator approve the exact device and wait for `Running`. |
| Unjoined or `NeedsLogin`, request expired | Check whether the key was consumed. After confirming first boot stopped, restart it once below. Use a fresh one-use key only on a confirmed new JOIN with authorization. |
| Confirmed wrong initial enrollment | Record the mistaken tailnet, server `Self.ID` and IPv4 privately before the correction below. Ask its authorized administrator to remove that exact entry after correction. Preserve the corrected device. |
| Unknown first-boot, account, peer or key state | Stop. Reconcile privately before further input. |

**Confirmed wrong initial tailnet only.** Require `systemctl is-active brain-setup.service` to report inactive or failed, no interactive first-boot or sign-in process, no `/opt/brain-setup/.complete` and no prior pairing. If the wrong network reached `Running`, check `systemctl is-active brain-ssh.service`. Only if active, run `sudo systemctl stop brain-ssh.service`. An absent or inactive unit is fine. Require `ss -Hltn 'sport = :22'` to succeed with no listeners. Stop on other states or errors.

In that verified private console only, correct the initial sign-in with owner authorization.

```bash
sudo tailscale logout
sudo tailscale up --hostname=ai-brain --ssh=false --qr --qr-format=large --timeout=10m --force-reauth
```

On the current pin, manual sign-in recovery needs an unset `TS_AUTHKEY`, no `--ask-key` and the owner's private terminal. At the verified JOIN or sign-in QR, the owner runs `brain resume "$RUN" --step enroll --browser`. Despite the flag name, this displays the private URL in the terminal. The owner opens it, selects the Mac's active account, approves only this machine and presses Return to clear the display. Confirm `Running` on the correct tailnet. Keep the URL out of chat.

**Resume stopped first boot.** Require inactive or failed `brain-setup.service`, no active first-boot or sign-in process and no completion marker. Run `sudo bash /opt/brain-setup/scripts/first-boot.sh` once in the private console. Enroll only if needed. If a manually restarted script shows the SSH QR, let it expire and use [independent guest proof](#verify-the-guest). Never run two copies.

### Verify the guest

Require fresh proof of Ubuntu 24.04 x86-64, the `ai-brain` hostname, metadata and DMI server ID, installed run marker, current boot ID and private SSH listener. The helper checks storage and swap and traces the mounted root through LVM, encryption and partition to the approved disk serial and size.

After interrupted SSH confirmation, resume `--step verify-guest` only on the same boot with the original service inactive or the unchanged prompt and proof that Return was never sent. Never send a second Return. **Changed boot?** Never send Return. Independently verify the original endpoint on the authenticated console and supply **both** options below. Preserve all pins.

Privately match the server's `Self.ID` and IPv4 in `tailscale status --json` to exactly one online Mac peer. From the verified server shell take `BRAIN_IP` from `tailscale ip -4` and `SSH_PIN` from `ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub`. Require `ss -Hltn 'sport = :22'` to show exactly one listener on this IPv4. Stop on any discrepancy.

```bash
brain resume "$RUN" --step verify-guest --ip "$BRAIN_IP" --ssh-pin "$SSH_PIN"
```

## Server verification and reboot

Start with [status](#start-with-the-original-run). For an off server use [private unlock](#private-unlock-and-installed-proof). An unexpected restart may require the owner's manual unlock. Preserve the original peer, IP and pins. Never re-enroll a verified machine to fix a connection.

```bash
brain resume "$RUN" --step verify-server
```

The current launcher repeats the guest, boot, storage, provider and listener checks. It matches the pinned certificate before authenticating ACP with the private key and checks the key against its saved digest. It makes no model call. Stop on any mismatch.

| Latest stage | Evidence |
| --- | --- |
| `recheck-pending` | Verification started. The boot ID remains empty until guest proof succeeds. |
| `installed` | Current boot and encrypted disk verified. If setup remains incomplete, resume `--step together`. |
| `setup-verified` | Same boot, private ports 22 and 3284, provider settings, verified TLS and authenticated ACP. |

**Optional owner action after setup.** For [manual Desktop pairing](console.md#manual-pairing), the owner runs the following in their own private terminal and types `SHOW` followed by a space and the displayed numeric server ID. Press Return after saving the details. Do not capture this output.

```bash
brain resume "$RUN" --step pairing
```

Only the owner configures and launches Goose. Never read or edit local settings. Server checks cannot prove Desktop operation, inference access or quota. Leave paid messages to the owner with separate approval. One message can trigger multiple requests. Never automatically retry.

Before personal use, test restoring a separate encrypted data backup. Verify conversations and pairing. The two recovery files recover passwords only.

## Older runs and manual recovery

Use the current launcher with the original ledger. Keep a clean checkout of its exact revision. Older commands vary. Check the original help first. If the launcher refuses an older command, keep the run intact and use independent evidence or the owner's manual recovery route. Never invoke a blocked helper directly.

- **Older pins.** Use `status` and reviewed `destroy` on the original run. A historical `desktop-verified` entry describes a previous check. It cannot establish current readiness. Never use an older automated Desktop or browser command. Releases `5fb8729` and `c8df6c8` require owner intervention for interactive operations. Keep service keys out of these helpers.
- **Disk recovery.** For the current release, `brain resume "$RUN" --step recover` without options lets the owner specify the separate backup path and confirm erasure privately. Reconcile an ACK without another erase. If the original release cannot give the owner a safe prompt, stop and preserve the records.
- **Unexpected prompt.** On the current release use `--step unlock` only at a known empty encrypted-root prompt, or `--step admin-password` for a verified `brainadmin` login or sudo prompt. The owner displays one value with `SHOW <server ID>` and enters it manually in the private server console. Either password display disarms automatic unlock. Stop on uncertainty. Never submit twice.
- **Interrupted enrollment.** Follow [the initial account checks](#wrong-account-or-stalled-enrollment). For verified, incomplete guests with first boot stopped and a release supporting manual setup, the owner can run `sudo bash /opt/brain-setup/scripts/first-boot.sh --manual` on the guest. Recheck the [guest](#verify-the-guest), configuration and private endpoint. Preserve existing connections and settings.

## Retire a disposable trial

Complete authorized cleanup even after failure or interruption. Keep all records through verification.

1. Match the recorded server, peer ID, tailnet and private address. Leave all local applications and settings alone. If the owner manually paired a client, remind them to remove that trial connection themselves.
2. Before destruction, for an authorized online ephemeral trial with verified pins, request `sudo tailscale logout` **on that exact guest** over the trusted connection. Never log out the Mac or another machine. Continue authorized cloud teardown even if the guest is unreachable.
3. Reconcile `brain status "$RUN"` and preview `brain destroy "$RUN"`. Match every resource and primary IP ID. Set `DESTROY_CODE` to the full value from the `Approval code` line of this reviewed destroy plan. With separate deletion authorization covering exactly these resources, use `brain destroy "$RUN" --approve "$DESTROY_CODE"` and recheck status. Independently compare live project inventory to the starting IDs, including both primary IPs, keys, firewall, backups, snapshots and volumes.
4. Check the recorded device ID and address on every affected tailnet. Verify [ephemeral device removal](https://tailscale.com/docs/features/ephemeral-nodes) independently. Have the authorized administrator remove any remaining exact trial entries, including mistaken enrollments. Verify absence and report unresolved items. Leave other devices and policies alone.
