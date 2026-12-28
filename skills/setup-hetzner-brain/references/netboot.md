# Terraform network boot and recovery

Use this opt-in route for a fresh `debian-13` CPX42 in `hel1`. It boots Ubuntu 24.04.5 amd64 from verified media. Debian starts during creation. The default [optical workflow](../SKILL.md#before-spending-on-an-optical-install) permits inspection before the first boot. A Terraform run stays under Terraform ownership through retirement.

## Start with the original run

Use the installed skill's absolute path and the Python environment that has the console dependencies. Set `RUN` to the owner's original persistent mode-0700 directory outside Git. Keep it through interruptions and reboots. The helper reads the ledger and private Terraform workspace from this directory.

```bash
NETBOOT=/absolute/path/to/setup-hetzner-brain/scripts/netboot_runtime.py
brain() { python3 -IB "$NETBOOT" "$@"; }
brain status "$RUN"
```

For a new run the launcher reads the full commit in the trusted skill's `runtime.rev`. On resume it selects the original ledger's `runtime_rev`, including after a skill upgrade. It verifies the detached checkout before the cloud program receives credentials. A copied skill can use its private runtime cache or fetch the pin from the official repository. From a trusted checkout the equivalent entry point is `python3 -IB /absolute/path/to/repo/scripts/netboot.py`. An older clone in the current directory provides no authority.

**An existing ledger with a missing or invalid `runtime_rev` stops before cloud access.** Preserve the run directory, Terraform state and both encrypted copies. Restore the owner's original private ledger backup containing the full recorded revision for this same project, run and numeric server ID. Then run status again. If the run predates revision recording and no such backup exists, keep the files intact for a separate provenance review. A checkout, current skill pin, branch HEAD or visible VM cannot establish which revision created the run. Never fill that field from a candidate release or start another installation to recover the old one.

For offline use, pass `--checkout /absolute/path/to/clean/trusted/release` **before** the command. Its Git objects must contain the pinned commit. A changed checkout or unavailable pin requires a clean, verified release or access to the official pin. Preserve the owner's clone. When publishing a skill, keep the exact signed runtime commit reachable from a durable official ref.

Each run is bound to the **exact API token used for its first plan**. Supply it through `HCLOUD_TOKEN` with `HCLOUD_CONTEXT` unset. Keep the token out of chat, command arguments, Terraform variables and Terminal prompts. For routine rotation, keep the original token available through verified retirement. If you have already issued a replacement, use the still-valid original for this run. Even a full-access replacement from the same project fails the ownership check for status, resume and destroy.

If the original token was lost or revoked, preserve the private run directory, ledger, Terraform state and both encrypted recovery copies if issued. Have an authorized project administrator independently reconcile the recorded resource IDs against the live project before deciding how to recover or retire the machine. A new plan or edited ledger cannot establish ownership of this run. Existing resources can continue to incur charges.

Check the reported project, run ID, numeric server and firewall IDs, both primary IP IDs and addresses. Status reconciles proven live IDs to Terraform state. An unresolved write, unknown candidate, changed attachment, lost state without proof, or project mismatch requires investigation. Never retry a purchase on the strength of a name or a running server.

## Fresh purchase

Use an authorized Mac for the private recovery window, an unrecorded Hetzner web console, Git, Python 3.10+, Terraform 1.16.2, the locked hcloud provider 1.72.0, a current hcloud with `hcloud api`, `age` and `age-keygen`. Install the [console Python dependencies](cli.md) in that same interpreter environment. Verify the owner controls the native age identity and the corresponding public recipient. Prepare an independent backup location accessible with the server off. Use a separate approved Ed25519 public key in an absolute `.pub` file. Confirm its signer is available with `ssh-add -T "$OWNER_PUB"` in the provisioning environment. Keep the private key with the owner.

Check the signed-in Mac Tailscale peer, permitted TCP 22 and 3284, Goose Desktop 1.50.1 and the owner's funded Together account. Keep public ingress closed. Without a Mac for the private receipt handoff, use the supported [optical and manual setup](../SKILL.md).

```bash
brain plan "$RUN" --project "$PROJECT" --ssh-public-key "$OWNER_PUB" \
  --identity "$AGE_IDENTITY" --recipient "$AGE_RECIPIENT"
brain apply "$RUN" --approve "$PURCHASE_CODE"
brain status "$RUN"
```

Run the first command on a fresh private directory. Present the saved plan, project, run, shape, disk, location, gross monthly price including IPv4 and separate usage charges. Obtain fresh explicit purchase consent for that quote before `apply`. A printed code identifies the plan. An interrupted apply goes straight to `status`. Re-plan an existing run with `brain plan "$RUN"` only after reconciliation and review the new quote before authorizing it.

## Disk receipt and lost acknowledgments

| Original run and observed evidence | Owner action |
| --- | --- |
| `created`, original installer recovery QR visible | Run `brain resume "$RUN" --step recover`. Select a separate encrypted backup file outside the run. In the private window compare the project, numeric ID, quoted machine, zero attached volumes, exact guest serial and bytes. After both saved ciphertexts decrypt and match this offer, explicitly confirm this disk. |
| `receipt-pending`, identical original offer remains | Use the same recovery command, identity and original backup path. It verifies both independent files and the recorded offer fingerprint. Obtain fresh consent for the exact disk before a repeat receipt. Prior purchase or erase consent cannot authorize a new offer. |
| `receipt-pending`, exact original acceptance QR visible | Use the same recovery command. It verifies both files and reconciles the matching ACK without another receipt. |
| `receipt-pending`, ACK has expired or approval window closed | Recheck status. Preserve both original copies. If the installed guest has booted, follow the proof below. Only verified copies **and** independent proof from the same booted disk can advance this ambiguous outcome. If neither the original offer/ACK nor installed proof is available, stop. |
| `disk-approved`, guest installing | Poll status on the same run. Wait for power-off. Never reload an installer or repeat erasure to hurry installation. |
| Retired run or pending destruction | Keep recovery and installation stopped. Reconcile retirement with the original state. |

The existing `mac_prompt.py recover-netboot RUN_DIR SERVER_ID` command checks the supplied numeric ID against the original ledger, selects that ledger's pinned runtime and runs the same reconciled recovery step.

## Private unlock and installed proof

1. If the recorded server is off after disk confirmation or a pending receipt, use `brain resume "$RUN" --step power-on`, then `brain status "$RUN"`. Check the actual numeric server in the authenticated Hetzner web console.
2. When the encrypted-root passphrase prompt for this installation appears, run `brain resume "$RUN" --step unlock`. The owner-only foreground window reopens and decrypts both copies and displays just the LUKS value. Type it at the recognized disk prompt. If console paste drops characters, enter it by hand. A shell, installer, login prompt, unknown screen or failed unlock calls for inspection. No unlock is sent automatically. Close the dedicated window after entry. Use `--step admin-password` separately for the brainadmin login or sudo password.
3. At the **Tailscale sign-in QR**, use `brain resume "$RUN" --step enroll` to authorize the expected ai-brain privately in the owner's browser. Already enrolled machines can proceed to verification. This QR establishes private transport. The installer ciphertext QR and its ACK serve disk recovery. The Goose pairing key is separate again.
4. Take the Tailscale IPv4 and Ed25519 fingerprint from this server's authenticated console. Recover them there with `tailscale ip -4` and `ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub`. Run the following command. A changed pin, inaccessible agent key, missing backup or failed guest check blocks setup.

```bash
brain resume "$RUN" --step verify-guest --ip "$BRAIN_IP" --ssh-pin "$SSH_PIN"
```

The helper uses strict host pinning and the approved owner key. It verifies Ubuntu 24.04 x86-64, ai-brain's private SSH listener, live instance metadata and DMI ID, installed run marker, mounted root's LVM → crypt → partition → disk chain, exact disk serial and size, and the installed storage/swap check. It records the boot ID after proof. The owner window and private local socket assume the owner's trusted OS account. Keep the run, identity and prompt private on that account.

## Together, Desktop and reboot

If the original console first-boot service is still waiting at its empty hidden Together prompt, follow [private Mac prompts](console.md#private-mac-prompts) to exit it and return to login before starting another copy. Have the brainadmin password available privately for sudo. Enter the Together key only in the owner's hidden provider prompt.

```bash
brain resume "$RUN" --step together
brain resume "$RUN" --step desktop
```

Initialize Goose Desktop once and quit it for a new pairing. The helper verifies the installed configuration, both private listeners and the server certificate. It pairs a blank external backend, preserves existing pairings, and checks the authorized peer, pinned TLS, authenticated ACP initialization, `/data/goose` and an active connection from Goose Desktop. A healthy socket alone cannot verify Desktop. On an external-backend warning choose **Quit**. After any failure check the original pairing and private service before sending. See [manual pairing and Linux checks](console.md).

On an already proven installation, `verify-guest`, `together` and `desktop` start a fresh check. Use the stage and boot ID from `status` to see how far that attempt got.

| Current stage | Evidence from the latest check |
| --- | --- |
| `recheck-pending` | The check started. The boot ID is empty until the guest and its storage pass. An interruption before SSH proof leaves this stage. |
| `installed` | The guest and encrypted disk passed on the reported boot. A public Goose listener or changed TLS fingerprint leaves this stage. |
| `setup-verified` | Setup, current boot, both private listeners and the saved TLS fingerprint passed. A rejected Desktop profile, failed ACP check or missing Desktop socket leaves this stage. |
| `desktop-verified` | The same remote pairing passed the authenticated Desktop check and the Desktop process has an active socket to that brain. |

The original `receipt-pending` installation keeps its receipt status until the ACK or independent installed proof resolves it. An observed power-off of a previously verified guest calls for unlock. After a failed Desktop check, preserve the pairing, restore the service or original external profile as indicated, and repeat `brain resume "$RUN" --step desktop`. Earlier pinned runtimes can retain historical stages after a failure. Require a fresh successful live verification before using chat.

After a reboot, unlock once, re-run guest proof and reverify the same Desktop pairing. Status shows the last observed stage and boot ID. An observed power-off requires fresh proof. Live model and conversation tests require separate bounded billing approval. Follow the release acceptance checks before promoting this experimental route.

For an explicitly disposable run, preview `brain destroy "$RUN"`. Compare its complete resource and primary IP IDs to the original inventory, obtain separate deletion consent, then use `brain destroy "$RUN" --approve "$DESTROY_CODE"` and `brain status "$RUN"`. Verify the project returned to its initial inventory and reconcile the trial tailnet device by its recorded identity.
