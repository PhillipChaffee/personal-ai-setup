# Manual fallback and remote TLS verification

For Terraform stay with [network boot and recovery](netboot.md), including on reboot. The Terminal and pairing steps here are for optical and manual installs.

For optical setup use [Autoinstall](autoinstall.md) first. For a keyed install use Mac verification below and section 5. Sections 1–4 are an opt-in fallback for the original manual path only. Never repeat an installation step on an existing system. The v1 path uses `~/personal-ai-setup` in place of `/opt/brain-setup`.

Guide the owner one checkpoint at a time. Use the Hetzner web console for the new server ID. Keep it open through verification. Commands here run **on the brain** as `brainadmin` unless marked runner. Stop on errors.

## Mac verification

Use the numeric Tailscale IPv4 address and SSH Ed25519 SHA256 fingerprint printed on the private console. If needed, the owner can recover them with `tailscale ip -4` and `ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub` there. They are distinct from the Goose TLS fingerprint. Set BRAIN_IP and SSH_PIN to those public values on the Mac.

```bash
python3 scripts/mac_ssh.py "$BRAIN_IP" "$SSH_PIN"
python3 scripts/mac_ssh.py "$BRAIN_IP" "$SSH_PIN" 'systemctl is-active --quiet brain-ssh && ss -ltn'
```

Before entering Together credentials, require hostname ai-brain and port 22 on the verified Tailscale IPv4 only. Goose starts after setup. The helper pins the host for each invocation and uses the Mac's default identity or agent without forwarding it. Never accept a mismatch. After setup follow the pairing checks below.

### Private Mac prompts

To move from the web console to Mac Terminal, press Enter at the empty hidden Together prompt to stop setup. An empty-key error is expected. Wait for it to exit, including the final return-to-login prompt. Confirm the original setup has stopped and `systemctl is-active brain-setup` reports inactive or failed. Never start two copies.

After verifying the hostname above, open a separate owner window from the skill directory. Run `python3 scripts/mac_prompt.py together "$BRAIN_IP" "$SSH_PIN"`. Use the Ubuntu administrator password at sudo and paste the Together key only at the hidden provider prompt. Press Return after the checks. The window closes automatically on success. If hidden, use Command-Tab to switch to Terminal. Check for a running copy before retrying.

If Terminal automation is unavailable, the owner can run this directly in a private Terminal instead.

```bash
python3 scripts/mac_ssh.py --tty "$BRAIN_IP" "$SSH_PIN" 'sudo bash /opt/brain-setup/scripts/first-boot.sh'
```

### Pair automatically on Mac

After Together setup require **Goose server checks passed**. Check both services separately over pinned SSH. Compare the certificate fingerprint printed by the server with section 5 on the Mac. Recover the server fingerprint privately with `sudo bash /opt/brain-setup/scripts/check-brain.sh` if needed. No model request is required.

```bash
python3 scripts/mac_ssh.py "$BRAIN_IP" "$SSH_PIN" 'systemctl is-active --quiet brain-ssh && systemctl is-active --quiet goose-serve && ss -ltn'
```

Require only the verified Tailscale IPv4 on ports 22 and 3284. Check both ports from outside via public IPv4 and IPv6. Keep the firewall and tailnet policy unchanged.

For Desktop 1.50.1 in /Applications, initialize Desktop once and quit it. Explain that pairing stores the secret in the owner's local Goose settings. Use the skill's **connect** command for a blank external backend only. It opens a private Terminal, uses the Ubuntu password for sudo over pinned SSH, and checks the retrieved key on the pinned TLS connection before updating the settings. The helper preserves other preferences and opens Desktop. Check for a saved pairing before retrying an interrupted launch. The Together key stays on the server.

For an existing matching pairing skip connect and run **verify**. A different pairing belongs to the owner. Explain the conflict and get their decision before replacing it. Neither command needs the owner to paste a key into chat.

### Manual pairing

For a separate pairing window, only the owner runs `python3 scripts/mac_prompt.py pair "$BRAIN_IP" "$SSH_PIN"`. Give the owner one step at a time.

1. In Terminal, press Return at **Owner only**. At sudo, use your Ubuntu password.
2. Copy the 64 letters and digits that appear. In Goose Desktop, paste them into **Secret Key**. The server generated this key during setup. The Together API key stays on the server.
3. Return to Terminal and press Return to close the private window.

As a manual fallback, only the owner runs `python3 scripts/mac_ssh.py --tty "$BRAIN_IP" "$SSH_PIN" 'sudo cut -d= -f2- /etc/personal-ai/pairing.env'` in private. Close the window after copying the key into Desktop. Keep credentials out of command arguments, chat, recordings and logs.

### Desktop reconnect

In **Settings → Agent → External Backend (ACP)** enable **Use external backend**.

| Desktop field | Value |
| --- | --- |
| Backend Base URL | `https://<Tailscale IPv4>:3284` without `/acp` |
| Remote Working Directory (optional) | `/data/goose` on the brain |
| Secret Key | The 64 characters from the owner-only pairing window |
| Certificate Fingerprint | The verified Goose TLS SHA-256 value with colons |

Click outside each field to save. Restart Desktop after saving. A blank remote directory sends a Mac path to Linux and can cause **Invalid directory path**. Set the directory above before opening a new chat. Quit Desktop before rebooting the server. Reopen it after unlock and a matching Mac TLS check.

On Desktop 1.50.1, choose **Quit** if the external backend is unreachable. **Disable External Backend & Retry** switches to a local backend. If already clicked, re-enable **Use external backend**, verify all four fields and restart Desktop. A new trial has a new address, certificate and pairing key. Check for a connection to the correct private address before sending. Confirm the conversation actually appears on the server.

### Before sending and after reconnecting

On Mac 1.50.1 run `python3 scripts/mac_desktop.py verify "$BRAIN_IP" "$FINGERPRINT"`. It checks the saved fields and current peer, pins TLS before sending the pairing key, requests ACP initialization without inference, and requires an established connection from the installed app to this exact address. Keep a new chat window open. This proves connectivity. Confirm actual routing from the session history after an approved send.

For a different version verify those checks manually. Compare the peer, settings and certificate with the ledger. Require successful server authentication checks and an established Goose connection to that exact IP and port using `lsof -nP -a -iTCP@"$BRAIN_IP":3284 -sTCP:ESTABLISHED`. If any check is inconclusive, leave the chat unsent.

| Symptom | Recovery in order |
| --- | --- |
| Mac disconnected | Quit Goose. Reconnect the owner's existing Tailscale account. Check `tailscale status` privately. Match the machine ID and IP against the ledger. |
| Peer offline after reboot | Check Hetzner power and ISO status. Unlock the existing disk in the private console. Check `systemctl is-active tailscaled` there. Resume setup only if incomplete and stopped. |
| Peer online but unreachable | Check grants for this Mac, the pinned hostname and both private listeners. Report a denied grant. Leave shared policy alone. |
| SSH or TLS mismatch | Stop. Check device identity and both fingerprints through the independent console. Preserve the saved pins. |
| ACP rejected or wrong key | Run the installed check-brain script privately. If it fails, inspect storage, service status and the original pairing file. Restore missing keys from backup. If the server passes, have the owner correct the saved pairing. |
| Provider not set, local fallback or no Desktop socket | Choose Quit. Verify all four fields above, restart Desktop and verify again. Check for an existing saved turn before any proposed retry. |
| Connection interrupted mid-send | Treat delivery and charges as unknown. Inspect server history privately and obtain fresh approval before any repeat. |

### Together checks

Run `sudo bash /opt/brain-setup/scripts/check-together.sh --check-config` on the brain. It checks the original flat default or Goose's migrated `active_provider` and `providers.together.model` plus the provider descriptor, without contacting Together. Keep python3-yaml installed. Treat mismatches as a possible intentional change. Do not rewrite the file or send a probe to diagnose it.

A saved default cannot prove which model answered. In the same reopened chat verify the model selector. On the brain use the owner's private session history to match the conversation, provider and model. For Goose 1.51.0 the read-only database fields are `sessions.provider_name` and `sessions.model_config_json` under `/data/goose/data/sessions/sessions.db`. Keep session text and logs out of chat. Report missing evidence.

For an independently approved, separately billed single-request probe only, run `sudo bash /opt/brain-setup/scripts/check-together.sh --allow-charge`. It bypasses Desktop and cannot prove session routing. Tool use and naming can add requests to a chat turn.

### Mac agent unavailable

If the pinned command fails with `Permission denied (publickey)` and the authorized Mac shell lacks SSH_AUTH_SOCK, try the logged-in owner's existing macOS agent in a subshell. Use the same approved public key as the quote. This changes no global settings.

```bash
(
  set -eu
  [[ $(uname -s) == Darwin && -z ${SSH_AUTH_SOCK:-} ]] || exit 1
  SSH_AUTH_SOCK=$(launchctl getenv SSH_AUTH_SOCK) || exit 1
  export SSH_AUTH_SOCK
  [[ -S $SSH_AUTH_SOCK ]] || exit 1
  ssh-add -T "$BRAIN_SSH_PUB" || exit 1
  python3 scripts/mac_ssh.py "$BRAIN_IP" "$SSH_PIN"
)
```

Require `ai-brain`. If the agent cannot sign, ask the owner to unlock the approved identity privately. Never bypass a fingerprint mismatch or forward the agent.

## 1. Encrypt the new disk

1. Match the project, numeric server ID, installed ISO and disk size to the approved purchase. Confirm the owner sees the Ubuntu Server 24.04 amd64 installer and approves erasing **this fresh built-in disk**. Stop for existing data, extra disks, a different boot screen or any uncertainty.
2. In Guided storage, choose the whole disk, LVM and **Encrypt the LVM group with LUKS**. Verify `/` will be inside LUKS. Small boot partitions remain outside. The owner enters a unique passphrase privately, checks the keyboard layout and stores a recovery copy off-server.
3. Use hostname `ai-brain` and an administrator such as `brainadmin`. Select OpenSSH server for private SSH delivery. No SSH key from the temporary cloud image survives this install.
4. When Ubuntu asks to remove the installation medium, eject the ISO in Hetzner and reboot. The owner unlocks the disk in the console now and after every server reboot. Networking starts after unlock.
5. Log in, check `lsblk -f` and `findmnt /`. Require one encrypted root disk before proceeding. Never rerun the installer on resume.

## 2. Join Tailscale

Have the owner restrict tailnet access first. Only approved devices should reach TCP 3284 and only authorized administrators or a temporary runner should reach TCP 22. Review existing broad grants. Never rewrite a shared tailnet policy. The host firewall alone cannot enforce identity.

```bash
sudo apt-get update
sudo apt-get install -y curl ca-certificates jq openssl ufw
curl -q -fsS --proto '=https' https://tailscale.com/install.sh -o tailscale-install.sh
less tailscale-install.sh
```

After reviewing the [official Linux installer](https://tailscale.com/download/linux), run the following. Omit the port 22 rule for console-only access.

```bash
sudo sh tailscale-install.sh
sudo ufw default deny incoming
sudo ufw allow in on tailscale0 to any port 22 proto tcp
sudo ufw allow in on tailscale0 to any port 3284 proto tcp
sudo ufw enable
sudo tailscale up --hostname=ai-brain --ssh=false
tailscale ip -4
sudo ufw status
```

The owner opens the displayed sign-in URL privately and approves the correct machine. Verify the address in the tailnet device list. Keep Tailscale SSH disabled. For retries check `tailscale status` privately first. Reuse a healthy connection.

## 3. Deliver the archive

Use the route agreed before purchase. Transfer only `assets/brain-v1.tar.gz`. Keep the Hetzner project token on the runner.

### OpenSSH over the tailnet

In the console verify the authorized runner's **public** key fingerprint with the owner. If needed, append only that public key to `~/.ssh/authorized_keys` for the administrator with directory mode 700 and file mode 600. Obtain the server fingerprint with `ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub`.

**Remote runner** — set `BRAIN_IP` to the verified Tailscale IPv4 address. Unlock the temporary identity in the owner's private runner session if needed. Compare the first connection prompt to the console fingerprint before accepting. Stop on a mismatch. Use an approved key already available to the runner. Never disable host checking or forward an SSH agent.

```bash
(
  set -eu
  target="brainadmin@$BRAIN_IP"
  name=$(ssh -o HostKeyAlgorithms=ssh-ed25519 -o ForwardAgent=no \
    -o PreferredAuthentications=publickey "$target" hostname) || exit 1
  [[ "$name" == ai-brain ]] || exit 1
  scp -o PreferredAuthentications=publickey -o ForwardAgent=no \
    -o HostKeyAlgorithms=ssh-ed25519 -o StrictHostKeyChecking=yes \
    assets/brain-v1.tar.gz "$target:brain-v1.tar.gz"
)
```

After verifying a second key-only login, use the console to harden this fresh host. Stop if the target file already exists and compare it privately.

```bash
printf '%s\n' 'PasswordAuthentication no' 'KbdInteractiveAuthentication no' 'PermitRootLogin no' |
  sudo tee /etc/ssh/sshd_config.d/00-brain.conf >/dev/null
sudo sshd -t && sudo systemctl reload ssh
```

### Console-only delivery

The owner needs a trusted, already hosted HTTPS copy of the exact archive. Set `BUNDLE_URL` to that verified public artifact URL. Never upload files, invent a release URL or open public SSH. If no copy exists, use an authorized tailnet runner.

```bash
cd "$HOME" && curl -q -fsSL --proto '=https' --proto-redir '=https' "$BUNDLE_URL" -o brain-v1.tar.gz
```

### Verify before extraction

Run this block together **on the brain**. A mismatch or an existing setup directory stops extraction. For a retry, inspect the existing directory and reuse only the previously verified installation.

```bash
(
  set -eu
  cd "$HOME"
  echo '7445ff446a1e67571c2e48d333de5305d3bd0fa4955618992cc1d876fb693cf1  brain-v1.tar.gz' | sha256sum --check -
  mkdir -m 700 personal-ai-setup
  tar --no-same-owner -xzf brain-v1.tar.gz -C personal-ai-setup
)
```

## 4. Install Goose

The owner runs this in the **private console**, outside agent recordings. Use the hidden prompt for the Together project key. Stop on a failed storage check. Never recreate a missing pairing file on an existing installation.

```bash
cd "$HOME/personal-ai-setup" &&
  sudo bash scripts/check-storage.sh &&
  sudo bash scripts/setup-brain.sh
```

Installation includes the authenticated server check. Share only the private URL, certificate fingerprint and check results. After an interruption, check `sudo bash scripts/check-brain.sh` from that directory first. Repeat setup only for this verified target when needed, with the owner's agreement to restart Goose.

## 5. Verify the private connection

On the authorized **Mac or Linux host** with permission for TCP 3284, set `BRAIN_IP` to the verified tailnet address and `FINGERPRINT` to the exact colon-separated SHA-256 hex value printed after `=` on the console. This check sends no credentials. A mismatch or timeout blocks remote verification. If the runner only has permission for SSH, report this check as skipped and keep the policy unchanged.

```bash
(
  set -euo pipefail
  observed=$(python3 -c 'import subprocess,sys
sys.exit(subprocess.run(sys.argv[1:], timeout=12).returncode)' openssl s_client -connect "$BRAIN_IP:3284" </dev/null 2>/dev/null |
    openssl x509 -noout -fingerprint -sha256) || exit 1
  [[ -n "$FINGERPRINT" && "$observed" == *"=$FINGERPRINT" ]] || exit 1
  echo 'Private TLS certificate matched.'
)
```

If SSH was temporary, remove only the added runner key and revoke its temporary tailnet access after handoff. Keep the owner's recovery access intact.
