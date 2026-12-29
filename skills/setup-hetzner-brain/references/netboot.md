# Terraform network boot and recovery

Terraform is the default for a fresh Helsinki CPX42 (`hel1`) with the [owner's Mac prerequisites](#fresh-purchase). It starts `debian-13` and boots verified Ubuntu 24.04.5 amd64 media. Use the [powered-off optical workflow](../SKILL.md#before-spending-on-an-optical-install) for inspection before first power-on, other supported x86 shapes or locations, or Linux/manual provisioning. Existing runs keep their original method through retirement.

## Run the pinned launcher

Use the installed skill's absolute path and the Python environment with the [console dependencies](cli.md). Set `RUN` to a persistent, owner-private directory outside Git. Keep its ledger and Terraform workspace through interruptions and reboots.

```bash
NETBOOT=/absolute/path/to/setup-hetzner-brain/scripts/netboot_runtime.py
brain() { python3 -IB "$NETBOOT" "$@"; }
```

For a fresh installation choose a new path for `RUN` and start with [the first plan](#fresh-purchase). For a previous attempt use [the original run](#start-with-the-original-run).

For a new run the launcher reads the full commit in the trusted skill's `runtime.rev`. On resume it selects the original ledger's `runtime_rev`, including after a skill upgrade. It verifies the detached checkout before the cloud program receives credentials. A copied skill can use its private runtime cache or fetch the pin from the official repository. From a trusted checkout the equivalent entry point is `python3 -IB /absolute/path/to/repo/scripts/netboot.py`. An older clone in the current directory provides no authority.

For offline use, pass `--checkout /absolute/path/to/clean/trusted/release` **before** the command. Its Git objects must contain the pinned commit. A changed checkout or unavailable pin requires a clean, verified release or access to the official pin. Preserve the owner's clone. When publishing a skill, keep the exact signed runtime commit reachable from a durable official ref.

Each run is bound to the **exact API token used for its first plan**. Supply it through `HCLOUD_TOKEN` with `HCLOUD_CONTEXT` unset. Keep the token out of chat, command arguments, Terraform variables and Terminal prompts. For routine rotation, keep the original token available through verified retirement. If you have already issued a replacement, use the still-valid original for this run. Even a full-access replacement from the same project fails the ownership check for status, resume and destroy.

If the original token was lost or revoked, preserve the private run directory, ledger, Terraform state and both encrypted recovery copies if issued. Have an authorized project administrator independently reconcile the recorded resource IDs against the live project before deciding how to recover or retire the machine. A new plan or edited ledger cannot establish ownership of this run. Existing resources can continue to incur charges.

## Start with the original run

Use [the pinned launcher](#run-the-pinned-launcher) with the original mode-0700 `RUN` directory and exact token. Run `brain status "$RUN"` before resuming. A pending receipt or timed-out purchase belongs to this run.

**An existing ledger with a missing or invalid `runtime_rev` stops before cloud access.** Preserve the run directory, Terraform state and both encrypted copies. Restore the owner's original private ledger backup containing the full recorded revision for this same project, run and numeric server ID. Then run status again. If the run predates revision recording and no such backup exists, keep the files intact for a separate provenance review. A checkout, current skill pin, branch HEAD or visible VM cannot establish which revision created the run. Never fill that field from a candidate release or start another installation to recover the old one.

Check the reported project, run ID, numeric server, SSH key and firewall IDs, both primary IP IDs and addresses. Status reconciles proven live IDs to Terraform state. An unresolved write, unknown candidate, changed attachment, lost state without proof, or project mismatch requires investigation. Never retry a purchase on the strength of a name or a running server.

## Fresh purchase

Use an authorized Mac for the private recovery window, an unrecorded Hetzner web console, Git, Python 3.10+, Terraform 1.16.2, the locked hcloud provider 1.72.0, a current hcloud with `hcloud api`, `age` and `age-keygen`. Install the [console Python dependencies](cli.md) in that same interpreter environment. Verify the owner controls the native age identity and the corresponding public recipient. Prepare an independent backup location accessible with the server off. Use a separate approved Ed25519 public key in an absolute `.pub` file. Confirm its signer is available with `ssh-add -T "$OWNER_PUB"` in the provisioning environment. Keep the private key with the owner.

Check the signed-in Mac Tailscale peer, grants restricting TCP 22 and 3284 to authorized devices, Goose Desktop 1.50.1 and the owner's funded Together account. Leave shared policies unchanged. For a new pairing, open Desktop once and quit it.

For a [disposable trial](#retire-a-disposable-trial), have the owner privately record only the original blank `externalGoosed` object in `~/Library/Application Support/Goose/settings.json` or note that the field is absent. Never copy the profile or a secret. Leave any existing pairing or nonblank backend intact.

Use [the pinned launcher](#run-the-pinned-launcher) and a new, empty `RUN` path. The first plan creates the directory with mode 0700. Set `PROJECT` to the name of the project selected by `HCLOUD_TOKEN`, `OWNER_PUB` and `AGE_IDENTITY` to the respective file paths and `AGE_RECIPIENT` to the matching public recipient.

```bash
brain plan "$RUN" --project "$PROJECT" --ssh-public-key "$OWNER_PUB" \
  --identity "$AGE_IDENTITY" --recipient "$AGE_RECIPIENT"
```

Present the saved plan, project, run, shape, disk, location, gross monthly price including IPv4 and separate usage charges. Powered-off servers still incur charges. **Explain before purchase** that Terraform requests the deny-inbound firewall at creation. Debian starts immediately. The skill checks the applied firewall after boot, before disk confirmation. If the owner needs to inspect the firewall before power-on, stop here and choose optical before buying.

Obtain explicit owner approval for this purchase before setting `PURCHASE_CODE` to the plan's printed code. The disk needs separate consent after recovery readback.

```bash
brain apply "$RUN" --approve "$PURCHASE_CODE"
brain status "$RUN"
```

After any interrupted apply go straight to [status and reconciliation](#start-with-the-original-run). Check the IDs, both addresses, one applied empty firewall and zero attached volumes before disk approval. Re-plan an existing run with `brain plan "$RUN"` only after reconciliation and review the new quote before authorizing it.

## Disk receipt and lost acknowledgments

| Original run and observed evidence | Owner action |
| --- | --- |
| `created`, original installer recovery QR visible | Run `brain resume "$RUN" --step recover`. Select a separate encrypted backup file outside the run. In the private window compare the project, numeric ID, quoted machine, zero attached volumes, exact guest serial and bytes. After both saved ciphertexts decrypt and match this offer, have the owner explicitly approve erasing this disk. Require the matching acceptance QR (ACK). |
| `receipt-pending`, identical original offer remains | Use the same recovery command, identity and original backup path. It verifies both independent files and the recorded offer fingerprint. Obtain fresh consent for the exact disk before a repeat receipt. Prior purchase or erase consent cannot authorize a new offer. |
| `receipt-pending`, exact original acceptance QR visible | Use the same recovery command. It verifies both files and reconciles the matching ACK without another receipt. |
| `receipt-pending`, ACK has expired or approval window closed | Recheck status. Preserve both original copies. If the installed guest has booted, follow the proof below. Only verified copies **and** independent proof from the same booted disk can advance this ambiguous outcome. If neither the original offer/ACK nor installed proof is available, stop. |
| `disk-approved`, guest installing | Poll status on the same run. Wait for power-off. Never reload an installer or repeat erasure to hurry installation. |
| Retired run or pending destruction | Keep recovery and installation stopped. Reconcile retirement with the original state. |

The existing `python3 scripts/mac_prompt.py recover-netboot RUN_DIR SERVER_ID` command checks the supplied numeric ID against the original ledger, selects that ledger's pinned runtime and runs the same reconciled recovery step.

## Private unlock and installed proof

1. If the recorded server is off after disk confirmation or a pending receipt, use `brain resume "$RUN" --step power-on`, then `brain status "$RUN"`. Check the actual numeric server in the authenticated Hetzner web console.
2. When the encrypted-root passphrase prompt for this installation appears, run `brain resume "$RUN" --step unlock`. The owner-only foreground window reopens and decrypts both copies and displays just the LUKS value. Type it at the recognized disk prompt. If console paste drops characters, enter it by hand. A shell, installer, login prompt, unknown screen or failed unlock calls for inspection. No unlock is sent automatically. Close the dedicated window after entry.
3. If the brain still needs enrollment or first boot stopped, follow [first enrollment](#first-enrollment-and-http-403). If already enrolled with private SSH running, [verify the guest](#verify-the-guest).

For a `brainadmin` login or sudo prompt on the verified server, use `brain resume "$RUN" --step admin-password` separately if needed. Save the generated password privately in the owner's password manager **before copying the Together key**. Close the display before the next command. Setup and new Desktop pairing can both ask for that password.

### First enrollment and HTTP 403

At the **Tailscale sign-in QR**, run `brain resume "$RUN" --step enroll` on the Mac. It opens the console's current request in the default browser. Repeating it cannot generate a fresh request. The owner signs in with the Mac's active Tailscale account and approves only this new machine. Use a private browser window if the browser selects another account. Keep the URL, QR and console private.

On a 403, wrong account or expired QR, keep the authenticated Hetzner console open. Check `brain status "$RUN"` against the original project and numeric server. **Stop** if identity is uncertain or this server has a previous pairing, verified endpoint, `tailnet_ip`, `ssh_pin` or `tls_pin`. Preserve those records and the pairing. A 403 alone never justifies logout.

Use only the verified server's private Hetzner console for recovery, never SSH. Let a waiting sign-in time out. If setup reached the **empty** hidden Together prompt, press Enter there to [stop setup](console.md#private-mac-prompts). Finish any return-to-login prompt and log in as `brainadmin` if needed. Confirm you have a shell before typing commands.

Check `tailscale status --json` privately on both machines. Compare `BackendState` and `CurrentTailnet.MagicDNSSuffix`. For any mistaken enrollment, even on a permanent installation, privately record its tailnet, server `Self.ID` and assigned IPv4 **before logout**. Refer only that exact entry to its authorized administrator for removal after correction. Preserve the corrected enrollment. Keep raw output private. Leave the Mac, other devices, subscriptions and shared policies unchanged.

| Server state | Action |
| --- | --- |
| `Running` on the Mac's tailnet | Reuse the connection. |
| `NeedsMachineAuth` on the Mac's tailnet | Have the authorized administrator check the exact pending device there. Wait for approval and `Running`. |
| Unjoined, `NeedsLogin`, QR missing or expired | Let the old login and first boot finish. Resume first boot once as described below to request sign-in again. Use `enroll` when a QR appears. Skip logout. |
| Confirmed wrong initial tailnet on this new server | Follow the correction below. |
| Uncertain account, device or network | Stop and verify privately. |

**Confirmed wrong initial tailnet only.** Require `systemctl is-active brain-setup.service` to report inactive or failed, no interactive first-boot or sign-in process, and no `/opt/brain-setup/.complete` or prior pairing. Stop on uncertainty.

If the wrong network reached `Running`, SSH may still listen on its startup address. Check `systemctl is-active brain-ssh.service`. Only if active, run `sudo systemctl stop brain-ssh.service`. An absent or inactive unit is fine. Require `ss -Hltn 'sport = :22'` to succeed with **no listeners** before logout. Stop on any other state or error. Then run these commands in order in the same private console.

```bash
sudo tailscale logout
sudo tailscale up --hostname=ai-brain --ssh=false --qr --qr-format=large --timeout=10m --force-reauth
```

While this new QR is displayed, run the Mac `enroll` step again. Have the owner select the Mac's active account. Wait for `tailscale up` to finish and confirm `Running` on the intended tailnet. Resume first boot once, then [verify the guest](#verify-the-guest).

**Resume stopped first boot.** Confirm `brain-setup.service` is inactive or failed, no sign-in or first-boot process remains and `/opt/brain-setup/.complete` is absent. Run `sudo bash /opt/brain-setup/scripts/first-boot.sh` once interactively in the private console. It requests sign-in if needed and starts private SSH once joined. Never run two copies.

### Verify the guest

If first boot is waiting at the **empty** hidden Together prompt, [exit it](console.md#private-mac-prompts) and wait for the service or interactive copy to stop. Log in as `brainadmin` in the original private console if needed. Use the separate `admin-password` step above at the login prompt. Confirm you have a shell on the verified server before typing commands.

Compare `tailscale status --json` privately on both machines. Match the server's `Self.ID` and IPv4 to the `ID` and address of exactly one online `Peer` entry on the Mac. Get the IP and Ed25519 fingerprint from the server shell with `tailscale ip -4` and `ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub`. Require `ss -Hltn 'sport = :22'` to show exactly one listener on that current IPv4 at port 22. For a trial, record this tailnet, machine ID and address privately. Set `BRAIN_IP` and `SSH_PIN` on the Mac. A changed pin, inaccessible agent key, missing backup or failed guest check blocks setup.

```bash
brain resume "$RUN" --step verify-guest --ip "$BRAIN_IP" --ssh-pin "$SSH_PIN"
```

The helper uses strict host pinning and the approved owner key. It verifies Ubuntu 24.04 x86-64, ai-brain's private SSH listener, live instance metadata and DMI ID, installed run marker, mounted root's LVM → crypt → partition → disk chain, exact disk serial and size, and the installed storage/swap check. It records the boot ID after proof. The owner window and private local socket assume the owner's trusted OS account. Keep the run, identity and prompt private on that account.

## Together, Desktop and reboot

After guest verification, enter the Together key only in the owner's hidden provider prompt. Keep the saved `brainadmin` password available for sudo and pairing.

If the password was lost while setup or pairing waits for it, cancel at the waiting password prompt with Control-C. Finish any return prompt and wait for the launcher to exit. It holds `run.lock`. Check `brain status "$RUN"` and preserve any saved pairing. Use the [separate password display](#private-unlock-and-installed-proof), close it, then resume the interrupted step. Never run two launchers together.

```bash
brain resume "$RUN" --step together
brain resume "$RUN" --step desktop
```

The helper verifies the installed configuration, both private listeners and the server certificate. It pairs a blank external backend, preserves existing pairings, and checks the authorized peer, pinned TLS, authenticated ACP initialization, `/data/goose` and an active connection from Goose Desktop. A healthy socket alone cannot verify Desktop. On an external-backend warning choose **Quit**. After any failure check the original pairing and private service before sending. See [manual pairing and Linux checks](console.md).

On an already proven installation, `verify-guest`, `together` and `desktop` start a fresh check. Use the stage and boot ID from `status` to see how far that attempt got.

| Current stage | Evidence from the latest check |
| --- | --- |
| `recheck-pending` | The check started. The boot ID is empty until the guest and its storage pass. An interruption before SSH proof leaves this stage. |
| `installed` | The guest and encrypted disk passed on the reported boot. A public Goose listener or changed TLS fingerprint leaves this stage. |
| `setup-verified` | Setup, current boot, both private listeners and the saved TLS fingerprint passed. A rejected Desktop profile, failed ACP check or missing Desktop socket leaves this stage. |
| `desktop-verified` | The same remote pairing passed the authenticated Desktop check and the Desktop process has an active socket to that brain. |

The original `receipt-pending` installation keeps its receipt status until the ACK or independent installed proof resolves it. An observed power-off of a previously verified guest calls for unlock. After a failed Desktop check, preserve the pairing, restore the service or original external profile as indicated, and repeat `brain resume "$RUN" --step desktop`. Earlier pinned runtimes can retain historical stages after a failure. Require a fresh successful live verification before using chat.

After a reboot, unlock once, re-run guest proof and reverify the same Desktop pairing. Status shows the last observed stage and boot ID. An observed power-off requires fresh proof.

Obtain separate, bounded billing approval before a synthetic chat or recall test. One message can trigger multiple requests. Skip sends if the limit cannot be enforced. Never retry automatically. Verify recall in the same conversation after restarting Desktop and after rebooting the brain. Check [server history and model](console.md#together-checks).

Before personal use, restore a separate encrypted backup and verify the conversation and pairing. The recovery files restore passwords. They cannot restore your data.

## Retire a disposable trial

1. Quit Goose Desktop. Have the owner match the recorded trial machine ID and address to the verified peer and run. Check that `externalGoosed.url` is `https://<trial IPv4>:3284` and `certFingerprint` matches the run's `tls_pin`. Only for this unchanged trial pairing, restore just `externalGoosed` to its recorded blank state or remove that field if originally absent. Disabling it leaves the secret behind. Privately recheck that the saved backend matches its original blank value or absence, the trial secret is gone and unrelated preferences are intact. Report only match or mismatch without printing settings. On ambiguity, a prior pairing or conflicting edits, leave settings untouched and flag for review. Continue authorized cloud cleanup.
2. Preview `brain destroy "$RUN"`. Compare its complete resource and primary IP IDs to the original inventory, obtain separate deletion consent, then use `brain destroy "$RUN" --approve "$DESTROY_CODE"` and `brain status "$RUN"`. Verify the project returned to its initial inventory.
3. On each affected tailnet, including a mistaken first enrollment, have an authorized administrator remove only the exact recorded trial device by ID and address and verify its absence. Report unresolved entries. Leave other devices and policies intact.
