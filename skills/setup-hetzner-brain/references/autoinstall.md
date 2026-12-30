# Ubuntu installation and recovery

## Before spending on an optical install

**Optical installations only.** Follow [CLI access](cli.md) to select one project and a public key, check Tailscale and prepare Python. Confirm the owner has web console access, a recovery plan and a funded Together account. Check that existing tailnet grants limit TCP 22 and 3284 to authorized devices. Leave shared policies unchanged.

Save a private local ledger outside Git with project, run ID, inventory, quote, profile SHA-256, approval label, resource IDs and stages. Use `hcloud all list -o json` with the same explicit context as the helper. Record only IDs and ownership metadata. For disposable trials choose a unique `BRAIN_RUN` before quoting and prepare [cleanup](cli.md) first.

| State | Next action |
| --- | --- |
| New project, no prior attempt | Quote below. |
| Timeout or interrupted purchase | Reconcile server, firewall and primary IP IDs and `brain-install` labels. Run `python3 scripts/hetzner.py status "$SERVER_ID"`. Never blindly retry. |
| Matching unused firewall only | Confirm the failed request settled, reconfirm purchase and supply its verified numeric `--firewall-id` to create. |
| Approved server still off before first boot | Follow [interrupted provisioning](#interrupted-provisioning). |
| Fresh live ISO at language menu | Use load below. |
| Disk writes started or Ubuntu installed | [Resume](#resume-after-an-interruption). Never restart installation. |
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

On the identified fresh server, allow the ISO to reach the language menu. Follow [Ubuntu installation](#fresh-v2-server) and run the guarded loader before any disk writes.

```bash
python3 scripts/hetzner.py load "$SERVER_ID" "$ISO_ID" "$APPROVAL" --fresh
```

Confirm guided storage appears. Hand the console to the owner for LUKS, review of the exact disk and erase confirmation. For identity, use [private Mac entry](#private-mac-entry) at the first empty password field. Only eject after Ubuntu reports successful installation and asks to remove media.

```bash
python3 scripts/hetzner.py eject "$SERVER_ID" "$ISO_ID" "$APPROVAL" --installed
python3 scripts/hetzner.py status "$SERVER_ID"
```

Have the owner unlock the disk. Use [enrollment](#private-mac-entry) to show the sign-in link privately. The owner opens it. Follow [Mac verification](console.md) for SSH, Together, private listeners and TLS.

## Fresh v2 server

The [Ubuntu installer](https://canonical-subiquity.readthedocs-hosted.com/en/latest/tutorial/providing-autoinstall.html) checks /autoinstall.yaml before cloud-config. The live ISO may select [NoCloud](https://docs.cloud-init.io/en/latest/reference/datasources/nocloud.html), which expects user-data and meta-data. Hetzner supplies a different metadata path. Delivery alone does not prove the installer read the profile.

1. Match the ledger, server ID, applied firewall and installer. Wait for the language menu on a **fresh, untouched** ISO. Run the [load command](#load-and-install). It uses hcloud's temporary secure WebSocket console, recognizes the Ubuntu 24.04.3 1280×800 language screen, presses F2, checks for the installer shell, retrieves the metadata inside the VM, checks SHA-256 against the locally generated profile, then copies it to /autoinstall.yaml and restarts Subiquity. No public hosting, installer SSH or boot argument needed. The initial load message only confirms submission. Verify **Guided storage configuration** privately or rerun load before any disk edits to recognize that screen without sending input. For any other screen stop the loader. See interrupted provisioning below for an F2 shell.

   For a different ISO or display, use F2 at the verified language menu only. In the private installer shell run `curl -qfsS --noproxy '*' -m 10 -o /tmp/profile http://169.254.169.254/hetzner/v1/userdata` and `sha256sum /tmp/profile`. Require an exact match to the saved quote. Check /autoinstall.yaml is absent and no writes have begun before `cp -i /tmp/profile /autoinstall.yaml && snap restart subiquity`. Never overwrite an existing file. Confirm guided storage before continuing.
2. Confirm the **new, empty built-in disk** matches the approved server and capacity. Reject extra disks or unexpected data. Have the owner choose the whole disk, LVM and **Encrypt the LVM group with LUKS**. Verify `/` is inside LUKS before approving the erase. Small boot partitions remain outside. The owner enters a private passphrase and stores a recovery copy off-server.
3. On the identity screen set hostname `ai-brain` and create the administrator `brainadmin`. Use [private Mac entry](#private-mac-entry) below or have the owner type directly into Ubuntu. Keep the web console available for recovery. The keyed install restricts OpenSSH to brainadmin over Tailscale.
4. Ubuntu checks the target's encrypted backing and installs the packaged files into `/opt/brain-setup`. Wait for installation success. Select **Reboot Now** and wait for the remove-media prompt. Then use the [guarded ejection step](#load-and-install). The owner finishes the reboot and unlocks the disk.
5. Wait for Tailscale sign-in and use the Mac enrollment command below or open the displayed link privately. Approve only the expected device. Use [private Mac prompts](console.md#private-mac-prompts) for Together or type directly at the hidden prompt. Wait for the private URL, SHA-256 fingerprint and **Goose server checks passed**. Never paste keys, sign-in links or screenshots into chat. Press Enter to return to login.

### Private Mac entry

Use the same project and ledger as the purchase. Give the owner the command for their existing private foreground terminal. It reads the identified server's private Hetzner console over the console protocol. Keep all terminal streams attached, with tracing and recording disabled. Never open or inspect a local app.

**At Profile configuration** on Ubuntu Server 24.04.3 with US keyboard and English defaults, use `brain` for Your name, `ai-brain` for the server and `brainadmin` for the username. Tab to the first empty password field. Leave both password fields empty. Stop other console input. With token-only provisioning use the manual private command below. With the same named HCLOUD_CONTEXT, run from the skill directory

```bash
python3 scripts/mac_prompt.py identity "$SERVER_ID" "$ISO_ID" "$APPROVAL"
```

For token-only access the owner runs `python3 scripts/hetzner.py identity "$SERVER_ID" "$ISO_ID" "$APPROVAL"` in the same private environment. Choose one method.

The owner enters the new Ubuntu password twice at hidden Mac prompts. Use a unique password manager value of 12–64 printable ASCII characters without spaces. Keep this for sudo. The helper checks the expected screen before prompting and again before sending keystrokes. Verify Ubuntu proceeds. If interrupted, inspect the private screen before doing anything else. Never send credentials to an uncertain screen. Use manual typing for other layouts. Web console paste can drop or change input.

**After ISO ejection and disk unlock**, when the Tailscale sign-in QR code appears, run this on the authorized Mac with the [QR dependencies](cli.md) installed

```bash
python3 scripts/hetzner.py enroll "$SERVER_ID" "$APPROVAL"
```

The helper reads the verified sign-in QR code on the remote console. It shows the link in the owner's foreground terminal. The owner opens it privately, checks the account and device before approval and presses Return to clear the link. If decoding fails, the owner can use the private web console. Verify the peer and SSH fingerprint independently. Keep the URL, code and console image out of chat.

## Interrupted provisioning

For a server left off during purchase, stop until pending actions settle. Reconcile the project, run label, quoted type and location, server ID, both auto-delete IPs, approved ISO and empty applied firewall against the purchase ledger. Confirm no backups or volumes. Use `python3 scripts/hetzner.py status "$SERVER_ID"` before every next step. A server that may have booted already needs private console inspection and the resume procedure. Never infer freshness solely from power state.

Only for an approved server proven never booted, if the ISO is absent attach it with `hcloud server attach-iso "$SERVER_ID" "$ISO_ID"`. If the exact ISO is already attached, skip attachment. Stop for any other ISO. Recheck status and ledger, then use `hcloud server poweron "$SERVER_ID"` once. Reconcile any timeout before another action. Never repeat create to finish booting.

If load stopped in the F2 shell of a verified untouched installer before disk writes, cancel partial input with Ctrl-C. If /autoinstall.yaml is absent use step 1's verified download. If already present, compare its SHA-256 with the original saved quote. Only on an exact match and a confirmed failed restart run `snap restart subiquity` once. Stop on a mismatch, uncertain state or any indication installation began. Never overwrite an existing profile.

## Package mirror errors

The profile uses [curtin's APT configuration](https://curtin.readthedocs.io/en/latest/topics/apt_source.html) to skip optional package description translations and retry transient downloads three times. Keep security updates and signature and hash checks enabled.

If Ubuntu reports an unexpected file size or hash mismatch before installation succeeds, keep the ISO attached. Record only the failed index and stage. A mirror can be mid-sync. Wait for it to settle. An incomplete target is unsafe for metadata recovery. After disk writes, never rerun load or restart partitioning. Preserve the disk for diagnosis. For an authorized disposable trial only, clean up, verify inventory and start a fresh approved deployment.

## Existing server delivery

An earlier purchase cannot receive new creation data in place. Match the saved ID and label. Never use a rebuild or a second purchase to deliver the installer.

### Recovery from v2 creation data

Use this on the brain only when a console-only v2 purchase booted the ordinary installer, the owner completed a fresh encrypted Ubuntu install, and `/opt/brain-setup` is absent. To finish Ubuntu manually, follow storage and account steps 2–4 above. No public hosting or Mac transfer is needed if the original v2 data is available.

Set `PROFILE_SHA` from the **saved purchase quote**, never from the download. Read only this server's public setup profile using [Hetzner's metadata source](https://github.com/canonical/cloud-init/blob/main/cloudinit/sources/DataSourceHetzner.py). Run this block together in the private Ubuntu console. Stop on any error. Do not print metadata.

```bash
(
  set -eu
  cd "$(mktemp -d)"
  curl -q -fsS --noproxy '*' --max-time 10 http://169.254.169.254/hetzner/v1/userdata -o profile
  printf '%s  profile\n' "$PROFILE_SHA" | sha256sum --check -
  python3 -c 'import json,sys
with open("profile") as f:
    next(f)
    sys.stdout.write(json.load(f)["autoinstall"]["late-commands"][0][2])' > brain-v2.sh
  sudo bash brain-v2.sh --installed
)
```

### Earlier purchase or missing creation data

For console-only recovery, if a trusted public HTTPS release exists, set `BASE_URL` to its **immutable version directory** ending in a slash. From the provisioning host verify the exact bytes against this copy of the skill before using them.

```bash
python3 scripts/autoinstall.py verify "$BASE_URL"
```

- **Installer waiting, no disk writes yet.** With permission to restart the installer, return to the ISO boot menu. Press `e`, append the printed `ds=nocloud-net\;s=…` argument to the `linux` line before `---` and boot with Ctrl+X. Preserve the escaped semicolon and trailing slash. Keep disk confirmation enabled. Continue at the storage and identity screens. If those screens do not appear as expected, stop. The [NoCloud source](https://docs.cloud-init.io/en/latest/reference/datasources/nocloud.html) needs both `user-data` and `meta-data`. HTTPS hosting must remain trusted through boot.
- **Fresh encrypted Ubuntu already installed, no brain files yet.** Skip the ISO. In a private console set `BASE_URL` to that same directory and `EXPECTED` to the verified `brain-v2.sh` SHA-256 from the runner. Use this only on a clean Ubuntu 24.04 x86-64 host after confirming LUKS. The script configures the host firewall. Run it from the console, never over public SSH.

```bash
(
  set -eu
  dir=$(mktemp -d)
  cd "$dir"
  curl -q -fsSL --proto '=https' --proto-redir '=https' "${BASE_URL}brain-v2.sh" -o brain-v2.sh
  printf '%s  brain-v2.sh\n' "$EXPECTED" | sha256sum --check -
  sudo bash brain-v2.sh --installed
)
```

If no trusted release exists, an authorized remote runner on the same tailnet can transfer the exported `brain-v2.sh` after encrypted Ubuntu is installed. Use [verified SSH delivery](console.md) with that filename and its own SHA-256. If neither route is available, report the blocker. Use only authorized hosts.

## Resume after an interruption

| What happened | What to do |
| --- | --- |
| Disk is locked | Unlock in Hetzner Console. Tailscale starts afterward. |
| Setup stopped or timed out | Log in privately. Once the original process has stopped, run `sudo bash /opt/brain-setup/scripts/first-boot.sh` from your home directory. Only root can enter the setup directory. The service allows 30 minutes and Tailscale login allows 10. For a dropped paste after SSH is ready, use [private Mac prompts](console.md#private-mac-prompts). |
| Login appears without setup | Check `sudo systemctl is-active brain-setup.service` and `sudo test -f /opt/brain-setup/.complete`. Never launch a second copy during setup. If no files were staged, use the encrypted Ubuntu path above. |
| Goose already installed | Use `sudo bash /opt/brain-setup/scripts/check-brain.sh`. Inspect `sudo ss -ltnp` privately. Goose must listen only on the verified tailnet IPv4 address on port 3284. |
| Bad storage, missing pairing file or unknown existing data | Stop, preserve data and investigate privately. Never generate a replacement pairing key to work around the failure. |

## Preparing a release

Only a maintainer preparing a release needs this step. For a generic public build unset BRAIN_SSH_PUB and export to a **new** directory, verify the checksums and test the files before publication.

```bash
python3 scripts/autoinstall.py export brain-release-v2
(cd brain-release-v2 && shasum -a 256 -c SHA256SUMS)
```

The release contains public `user-data`, `meta-data`, `brain-v2.sh` and `SHA256SUMS`. The script embeds the original checksum-verified Goose installer. Keep these files together under an immutable release tag. Publishing requires separate authorization. A local export is not a URL.
