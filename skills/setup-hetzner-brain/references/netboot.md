# Terraform network boot and recovery

Run these steps on the owner's authorized Mac for a fresh Helsinki CPX42 (`hel1`). With keys and approvals ready, the skill can verify Goose Desktop without Terminal windows, a browser, manual screen checks or typing passwords. No background service unlocks the server.

| Situation | Start here |
| --- | --- |
| New server | [Prepare once](#fresh-purchase) and [select the route on the first plan](#review-and-apply). For one apply, keep the launcher open through Desktop. |
| Interrupted purchase, setup or reboot | [Check the original run](#start-with-the-original-run) before any write. |
| Inspection before first power-on, another supported x86 shape or location, Linux or manual provisioning | Choose the [optical route](../SKILL.md#before-spending-on-an-optical-install) before purchase. |

## Run the pinned launcher

Use the installed launcher's absolute path, the same [Python environment](cli.md) and the owner's account. Run one command at a time. Stop on errors. Disable tracing and recording. Never put secrets, sign-in links, console images or settings in chat, logs or the clipboard.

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
| Interactive release `5fb8729` or `c8df6c8` | Use the [original private prompts](#older-runs-and-manual-recovery). Keep `TS_AUTHKEY` and `TOGETHER_API_KEY` out of old helpers. |
| `8e56538`, `295d725`, `1cf8072` or `b2a5626` | All support `inspect-disk`, `unlock-console`, `--ask-key`, `--browser` and manual provider setup. Use `inspect-console` on all except `8e56538`, which requires private prompt checks. |
| Current `5fff56b` | Includes the staged commands above. For a fresh [one-apply purchase](#one-apply-through-desktop) the plan records `setup_desktop`. Recover with the same runtime. |
| Current install interrupted | Check [receipt evidence](#if-the-receipt-is-uncertain). Resume from the last proven step. Never repeat an uncertain submission. |
| Previously verified guest | Follow [reboot and reconnect](#together-desktop-and-reboot) with its existing enrollment, pins and pairing. |

## Fresh purchase

**Before spending**, check for nonempty variables without displaying values. Use the owner's trusted credential manager to supply the environment. Never inspect a Keychain, write to credential stores or pass secrets as arguments or Terraform variables. Guide the owner privately for missing keys.

| Input | Where to get it and when to use it |
| --- | --- |
| `HCLOUD_TOKEN` | For one dedicated project [create a read/write token](https://docs.hetzner.com/cloud/api/getting-started/generating-api-token/). Required before planning through retirement. Unset `HCLOUD_CONTEXT`. A CLI context cannot authenticate Terraform. |
| `TS_AUTHKEY` | For initial enrollment create a one-use [auth key](https://console.tailscale.com/admin/settings/keys) on the Mac's intended tailnet. Keep **Reusable off**. Select **Pre-approved** if device approval requires it and you have permission. Set **Ephemeral on** for disposable trials only. Leave it off for a lasting brain. |
| `TOGETHER_API_KEY` | [Create a project key](https://api.together.ai/settings/projects/~current/api-keys) in the funded Together project. Use a [project API key](https://docs.together.ai/docs/administration/api-keys) (`tgp_v1_`). A one-hour project key is an option for short trials only. Never use an organization-management key (`tgo_v1_`), Tailscale key or Desktop pairing secret. |

Use supplied keys directly. If the manager cannot supply a service key, have the owner prepare it before spending. With consent, leave the missing variable unset and choose `--ask-keys` for one apply. For staged recovery choose `--step enroll --ask-key` or `--step together --ask-key` at the matching step. Each masked Mac dialog asks only for one missing key. Empty or malformed input, cancellation or timeout stops setup.

### Mac checklist

- Check Git, Python 3.10+ with [console dependencies](cli.md), Terraform 1.16.2, locked hcloud provider 1.72.0, `hcloud api`, OpenSSH, `age` and `age-keygen`. Obtain authorization before installing anything.
- Set `PROJECT` to the token's project name. Choose a new empty absolute `RUN` path outside Git. The first plan creates it with mode 0700. Use absolute paths for the files below.
- Set `AGE_IDENTITY` to the owner's native age identity path. If missing on a new run, have the owner create it privately with `age-keygen -o "$AGE_IDENTITY"` and protect a separate copy. Use `age-keygen -y "$AGE_IDENTITY"` for the public `AGE_RECIPIENT`. Planning tests decryption.
- Set `BACKUP` to a new absolute file path in a protected directory outside `RUN`, available with the brain off.
- For `OWNER_PUB`, obtain a separate approved Ed25519 `.pub` file new to the project. Check `ssh-add -T "$OWNER_PUB"`. Have the owner enable a missing signer privately.
- Confirm exclusive Hetzner console access, Mac Tailscale login and grants restricting TCP 22 and 3284 to authorized devices. Preserve shared policy.
- For first pairing confirm Goose Desktop 1.50.1 in Applications has been initialized and quit. Require a blank external backend. Preserve existing choices. Pairing stores a secret locally. For [trials](#retire-a-disposable-trial), privately record the blank backend or absence, project inventory and tailnet IDs.

### Review and apply

For the one-apply route, use the current pin and set `--through-desktop` on the **first** plan. Keep the run on this route through retirement. This candidate needs live qualification before becoming the default. For the established staged route, omit `--through-desktop` and use the [staged purchase](#staged-purchase) after review.

```bash
brain plan "$RUN" --through-desktop --project "$PROJECT" --ssh-public-key "$OWNER_PUB" \
  --identity "$AGE_IDENTITY" --recipient "$AGE_RECIPIENT"
```

Present the saved plan, project, run, hardware, disk, location, gross monthly price including IPv4 and separate usage charges. Powered-off servers still cost money. Terraform requests the deny-inbound firewall at creation. Debian 13 starts immediately and boots verified Ubuntu 24.04.5 amd64 media. The skill verifies the applied firewall after boot and before disk approval.

After explicit approval of the unchanged quote, set `PURCHASE_CODE` to the full value from the `Approval code` line of the reviewed purchase plan. For both purchase and destruction, never infer a code from a display label, truncate it or reuse it. Honor approvals already given for the exact action. **Purchase and disk erasure need separate consent.**

#### One apply through Desktop

The reviewed plan must list the three cloud creates and the wait for authenticated Desktop. Run this command **once** with an open input pipe or foreground terminal on the Mac. With permission, append `--ask-keys` for missing service keys only. Ask before spending. The optional masked dialogs run before Terraform starts.

```bash
brain apply "$RUN" --approve "$PURCHASE_CODE" --backup "$BACKUP"
```

The launcher runs one real `terraform apply` of the saved plan. Terraform writes the cloud IDs to state and holds its lock while the Mac verifies the live server and finishes setup. Keep that process and its input open. Running Terraform directly skips the owner checks and can buy a server without a working handoff. Wait for the running launcher to request each decision. Send only the following nonsecret lines to that **same process**. Never prefill input, send service keys on stdin or start a second command against this run while it holds the lock.

| Live request | What to do |
| --- | --- |
| Disk offer | Match the quoted project and run, server ID, single disk serial, byte count and full offer hash. Get separate erase permission for this disk. When authorized, send `ERASE <64-character offer_sha256>` with the actual digest. Both encrypted copies must verify before the receipt goes to the installer. |
| Power off after installation | Check the same server ID and permission to power on and unlock this boot once. When authorized, send `UNLOCK <numeric server ID>`. The Mac checks the private console, unlocks once and finishes enrollment, SSH, Together and Desktop verification. |
| Missing permission or unexpected identity | Withhold input. Ask only for missing consent. Cancel on a mismatch. After exit, reconcile the billed resources. |

Use existing authority within its exact scope. The skill sends these decisions for the owner. Never ask the owner to type a password into this session. Only a **successful exit with `desktop-verified`** proves a fresh connection. Stop here on success. A no-op plan or saved local record cannot establish a live connection. Paid chats require separate permission.

**If apply stops**, keep the run, both copies and all receipts. After it exits use `brain status "$RUN"` and [recover the recorded stage](#start-with-the-original-run). A failed local step can leave the server running. Never repeat the purchase, disk receipt, unlock or enrollment to clear a Terraform error. A changed or already attempted enrollment prompt requires [independent review](#first-enrollment-and-http-403). Resume the original steps below or use a separately approved [retirement](#retire-a-disposable-trial).

#### Staged purchase

Only for a plan created without `--through-desktop`, run the following commands. This apply ends at cloud creation. Continue with [disk recovery](#disk-receipt-and-lost-acknowledgments).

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

Check the JSON fields `project`, `run_id`, `server_id`, `disk_serial`, `disk_bytes` and `offer_sha256` against the intended purchase and disk. Inspection sends no receipt. Require explicit permission to erase **this exact disk**. For that unchanged offer set `OFFER_SHA256` to its full 64-character lowercase digest. Supply both options exactly once.

```bash
brain resume "$RUN" --step recover --backup "$BACKUP" --approve-disk "$OFFER_SHA256"
```

The helper saves, decrypts and compares both independent encrypted files, rechecks the live target and unchanged offer, then submits the receipt permitting erasure. Require the matching acceptance QR (ACK) and `disk-approved`. While installation finishes, poll only `brain status "$RUN"` for `off` within the same wait limit. Continue to [private unlock](#private-unlock-and-installed-proof).

### If the receipt is uncertain

Keep the original identity, run and backup path. On the original interactive releases use only private recovery. A matching binding, closed approval window or power change cannot settle `receipt-pending`.

| Evidence | Safe action |
| --- | --- |
| Identical original offer still present | Recheck both files. Require fresh erase consent before repeating recovery on that exact offer. |
| Matching original ACK | Use the [private recovery step](#older-runs-and-manual-recovery) to verify both files and reconcile without resending. Never authorize another erase for an ACK. |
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
brain resume "$RUN" --step desktop
```

1. `enroll` checks the fresh JOIN QR for this run, server and disk. It encrypts `TS_AUTHKEY`, checks the unchanged request and submits once. On interruption check enrollment privately before proceeding. Never automatically retry a key or switch to a browser.
2. `verify-guest` reads the SSH QR from the same private console. It matches the exact online peer ID and IPv4, pins the Ed25519 fingerprint and verifies the guest on that boot before confirming the unchanged prompt. For a trial privately record the actual tailnet, device ID and address.
3. `together` uses the checked administrator password over pinned SSH once first boot exits. It writes the project key only if missing. A configured provider or complete guest needs no new key. Require the setup, boot, private listener and certificate checks.
4. `desktop` pairs the blank profile over verified connections, opens Goose and checks [the live pairing](#together-desktop-and-reboot). No routine step displays either password.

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

For explicit browser recovery on [releases with `--browser`](#start-with-the-original-run), unset `TS_AUTHKEY`, omit `--ask-key` and use `brain resume "$RUN" --step enroll --browser` on a known fresh JOIN or the actual sign-in QR. The owner selects the Mac's active account and approves only this machine. Wait for sign-in to finish and confirm `Running` on the correct tailnet. Interactive releases use plain `--step enroll` at the sign-in QR.

**Resume stopped first boot.** Require inactive or failed `brain-setup.service`, no active first-boot or sign-in process and no completion marker. Run `sudo bash /opt/brain-setup/scripts/first-boot.sh` once in the private console. Enroll only if needed. If a manually restarted script shows the SSH QR, let it expire and use [independent guest proof](#verify-the-guest). Never run two copies.

### Verify the guest

Require fresh proof of Ubuntu 24.04 x86-64, the `ai-brain` hostname, metadata and DMI server ID, installed run marker, current boot ID and private SSH listener. The helper checks storage and swap and traces the mounted root through LVM, encryption and partition to the approved disk serial and size.

After interrupted SSH confirmation, resume `--step verify-guest` only on the same boot with the original service inactive or the unchanged prompt and proof that Return was never sent. Never send a second Return. **Changed boot?** Never send Return. Independently verify the original endpoint on the authenticated console and supply **both** options below. Preserve all pins.

Privately match the server's `Self.ID` and IPv4 in `tailscale status --json` to exactly one online Mac peer. From the verified server shell take `BRAIN_IP` from `tailscale ip -4` and `SSH_PIN` from `ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub`. Require `ss -Hltn 'sport = :22'` to show exactly one listener on this IPv4. Stop on any discrepancy.

```bash
brain resume "$RUN" --step verify-guest --ip "$BRAIN_IP" --ssh-pin "$SSH_PIN"
```

## Together, Desktop and reboot

After a normal quit or reboot, start with [status](#start-with-the-original-run). For a powered-off server use [private unlock](#private-unlock-and-installed-proof). A restart outside that flow needs manual unlock if still locked. Match the original peer, IP and pins, then run `--step verify-guest`, `--step together` and `--step desktop`. A healthy completed guest needs neither service key. Never re-enroll, unpin or re-pair a verified machine.

The current `desktop` step stops if the socket check lists a process without a socket name. It can reopen a quit app when the exact authenticated `externalGoosed` settings still match this run's `desktop_pairing_sha256`. A saved pairing without that record needs a good live connection first. Never launch over a running disconnected app or overwrite saved choices. Standalone `mac_desktop.py verify` is read-only. On a warning choose **Quit**. Check the original profile and service before resuming.

| Latest stage | Evidence |
| --- | --- |
| `recheck-pending` | Fresh proof started. Boot ID remains empty until the guest passes. |
| `installed` | Current boot and encrypted disk verified. |
| `setup-verified` | Same boot, installed configuration, private listeners on 22 and 3284 and TLS fingerprint verified. |
| `desktop-verified` | Expected peer, saved fields, `/data/goose`, pinned TLS, authenticated ACP and a live Desktop socket to this brain verified. |

Require a fresh successful check before sending. Older stages can be historical. Local key checks cover syntax and purpose only. Configuration, ACP and Desktop connectivity cannot establish inference access, quota or billing. **Skip paid sends without separate, bounded approval.** One message can trigger multiple requests. Skip unenforceable limits and never retry automatically. For authorized tests verify recall in the same conversation after Desktop restart and brain reboot. Check [server history and model](console.md#together-checks).

Before personal use, test restoring a separate encrypted data backup. Verify conversations and pairing. The two recovery files recover passwords only.

## Older runs and manual recovery

Use these private owner actions for the original interactive releases or a recognized recovery case. Match the numeric server in its authenticated Hetzner console. Keep the owner's foreground windows private and close each after use.

1. For interactive disk recovery use `brain resume "$RUN" --step recover` without options. Compare project, server, quote, zero volumes, serial and bytes. Select the independent backup for a new offer. Verify both copies before explicit erase approval and require the matching ACK. Follow [pending receipt rules](#if-the-receipt-is-uncertain).
2. After confirmed shutdown use `--step power-on`. For unfamiliar layouts stop automation, recheck status, target and keyboard layout. Only at a recognized empty encrypted-root prompt use `--step unlock` to display the LUKS value privately and have the owner type it there. Resolve any partial input first. Stop on an installer, shell, unknown prompt or failed unlock. Never automatically retry.
3. On the original interactive releases use `--step enroll` for browser sign-in at the actual Tailscale QR. At an **empty** hidden Together prompt [stop setup](console.md#private-mac-prompts), finish any return prompt and wait for exit. For a confirmed `brainadmin` login or sudo prompt only, `--step admin-password` displays the password privately. Either password display disarms automatic unlock.
4. Follow [independent guest proof](#verify-the-guest). Interactive releases then use `--step together` and `--step desktop` with the owner's private sudo and hidden provider prompts as needed. Reopen an existing pairing privately. If a prompt blocks recovery, cancel with Control-C, finish any return prompt and let the launcher release `run.lock` before checking status.
5. If the verified guest needs manual provider setup, check that [its release supports it](#start-with-the-original-run) and confirm first boot stopped and incomplete. Run `sudo bash /opt/brain-setup/scripts/first-boot.sh --manual` privately there. Use the hidden provider prompt. Recheck guest, setup and Desktop from the Mac.

## Retire a disposable trial

Complete authorized cleanup even after failure or interruption. Keep all records through verification.

1. Quit Desktop. Privately match the unchanged trial backend, peer ID, `https://<trial IPv4>:3284` and `certFingerprint` to this run and `tls_pin`. Restore **only** `externalGoosed` in `~/Library/Application Support/Goose/settings.json` to its original recorded blank object or absence. Verify the original state, removal of the trial secret and unchanged unrelated preferences without printing settings. On ambiguity or conflicting edits preserve settings and flag for review. Continue cloud cleanup.
2. Before destruction, for an authorized online ephemeral trial with verified pins, request `sudo tailscale logout` **on that exact guest** over the trusted connection. Never log out the Mac or another machine. Continue authorized cloud teardown even if the guest is unreachable.
3. Reconcile `brain status "$RUN"` and preview `brain destroy "$RUN"`. Match every resource and primary IP ID. Set `DESTROY_CODE` to the full value from the `Approval code` line of this reviewed destroy plan. With separate deletion authorization covering exactly these resources, use `brain destroy "$RUN" --approve "$DESTROY_CODE"` and recheck status. Independently compare live project inventory to the starting IDs, including both primary IPs, keys, firewall, backups, snapshots and volumes.
4. Check the recorded device ID and address on every affected tailnet. Verify [ephemeral device removal](https://tailscale.com/docs/features/ephemeral-nodes) independently. Have the authorized administrator remove any remaining exact trial entries, including mistaken enrollments. Verify absence and report unresolved items. Leave other devices and policies alone.
