# Set up the brain

Install [Tailscale](https://tailscale.com/download/mac) on your Mac. You can install Goose Desktop later. The server runs Goose 1.51.0.

**Already started?** Resume the original installation method. For [Terraform recovery](../skills/setup-hetzner-brain/references/netboot.md#start-with-the-original-run), keep the original private run directory, ledger, pinned runtime, Terraform state and both encrypted recovery copies. For an [optical install](../skills/setup-hetzner-brain/references/autoinstall.md#resume-after-an-interruption), use the recorded server. On an installed brain, skip installation and follow [reboot recovery](security.md#after-a-reboot) or [optional coding](coding-agents.md).

For a new Helsinki CPX42, use the [setup skill](../skills/setup-hetzner-brain/SKILL.md) and [prepare the keys](../skills/setup-hetzner-brain/references/netboot.md#fresh-purchase). The launcher uses one Terraform apply. Run the [approved command](../skills/setup-hetzner-brain/references/netboot.md#one-apply-through-server-verification) yourself in a private foreground terminal. If a Tailscale or Together key is missing, `--ask-keys` prompts for it there before purchase.

Check the price and approve the purchase and one post-install unlock. Terraform requests the deny-inbound firewall at creation. Debian starts immediately. The launcher checks the applied firewall before showing the disk. **Review the server ID, disk serial and size. Press Return once to approve erasure.** Keep the terminal open until the command finishes.

A successful exit at `setup-verified` confirms the encrypted installation and authenticated private server. It sends no model request. When ready, [pair Desktop yourself](#5-pair-goose-desktop). Before personal use, [test a separate encrypted backup](security.md#backups-and-updates).

For inspection before first power-on, other supported x86 shapes or locations, or a Linux runner, use the [powered-off optical guide](../skills/setup-hetzner-brain/references/autoinstall.md#before-spending-on-an-optical-install).

Follow steps 1–4 below only for a **fresh manual install**.

## 1. Prepare your Mac

1. Sign in to Tailscale. Enable MagicDNS and limit access to the brain to your own devices in the tailnet policy.
2. Have an SSH key ready. Copy only its public key to the server.
3. Create a [Together AI](https://api.together.ai/) API key. Keep it and a separate strong disk passphrase in a password manager accessible while the brain is offline.

## 2. Install Ubuntu with encryption

**Use an empty machine. The Ubuntu installer erases the selected disk.** Never select a disk from an earlier installation.

1. Create a Hetzner Cloud firewall with no inbound rules and unrestricted outbound access. Attach it when creating the brain. Choose an x86-64 server with public IPv4 for outbound access. Four vCPUs and 8 GB RAM leave room for optional coding. Use only the built-in disk.
2. Attach the **Ubuntu Server 24.04 LTS amd64 installer ISO** in the Hetzner console, open the web console and boot from the ISO. The standard preinstalled cloud image skips the disk encryption step.
3. In **Guided storage configuration**, choose the entire empty disk, **Set up this disk as an LVM group**, then **Encrypt the LVM group with LUKS**. Use a passphrase you can type with the console's boot keyboard layout. Review the proposed partitions before confirming. The root filesystem should be inside LUKS. Leave the small boot partitions as the installer requires.
4. Set the hostname to `ai-brain` and create an administrator named `brainadmin`. Select **Install OpenSSH server**. Authorize your SSH public key. Disable SSH password login. Keep the cloud firewall in place.
5. Finish, eject the ISO and reboot. Enter the passphrase in the web console, then log in as `brainadmin`. Keep the console open until SSH works.

## 3. Join the tailnet

Run these in the Ubuntu console. The installer URL is Tailscale's official Linux installer. Inspect it before running it with sudo.

```bash
sudo apt-get update
sudo apt-get install -y curl ca-certificates git jq openssl ufw
curl -fsSL https://tailscale.com/install.sh -o tailscale-install.sh
less tailscale-install.sh
sudo sh tailscale-install.sh
sudo ufw default deny incoming
sudo ufw allow in on tailscale0 to any port 22 proto tcp
sudo ufw allow in on tailscale0 to any port 3284 proto tcp
sudo ufw enable
sudo tailscale up --hostname=ai-brain --ssh=false
ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub
```

Approve only the new brain in the Mac browser. Keep the sign-in link private. Confirm that the administrator has your SSH public key.

Enforce key-only SSH on Ubuntu from the console before connecting. Keep the web console available as a recovery path.

```bash
printf 'PasswordAuthentication no\nKbdInteractiveAuthentication no\nPermitRootLogin no\n' |
  sudo tee /etc/ssh/sshd_config.d/00-brain.conf
sudo sshd -t && sudo systemctl reload ssh
```

## Copy the setup files

Use this section for a manual install or to add coding after either install. Start in a trusted checkout on the Mac. Confirm that MagicDNS resolves `ai-brain` to the brain's Tailscale address.

In the Hetzner console, run `ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub`. The skill pins SSH per connection. The Mac may still need to save the host key. Run the following command on the Mac. At the first prompt, compare the entire fingerprint with the console. Accept only an exact match. Stop on any mismatch or unexpected hostname.

```bash
ssh -o ForwardAgent=no -o HostKeyAlgorithms=ssh-ed25519 -o StrictHostKeyChecking=ask brainadmin@ai-brain hostname
```

After SSH prints `ai-brain`, copy the scripts and public templates. This step updates the copy in the administrator's home directory. It leaves the installed services and `/opt/brain-setup` alone.

```bash
(
  set -eo pipefail
  COPYFILE_DISABLE=1 tar -czf - \
    scripts/common.sh scripts/check-{brain,storage}.sh scripts/setup-{brain,coding}.sh \
    scripts/vps/systemd/{goose-serve,herdr}.service \
    config/goose/config.yaml config/goose/custom_providers/together.json \
    config/coding/{models,opencode,settings}.json config/herdr/config.toml |
    ssh -o ForwardAgent=no -o StrictHostKeyChecking=yes brainadmin@ai-brain \
      'mkdir -p ~/personal-ai-setup && tar -xzf - -C ~/personal-ai-setup'
)
```

**If the brain already runs Goose, stop here.** Return to [enable coding](coding-agents.md#enable-coding).

## 4. Install the hub

Connect from the Mac.

```bash
ssh -o ForwardAgent=no -o StrictHostKeyChecking=yes brainadmin@ai-brain
```

On the brain, run the base script. It checks encryption before creating accounts or writing keys. Paste the Together key at the hidden prompt. The script downloads a checksum-verified Goose build, starts it and verifies an authenticated connection without making a paid model call.

```bash
cd ~/personal-ai-setup
sudo ./scripts/setup-brain.sh
```

## 5. Pair Goose Desktop

Install [Goose Desktop 1.50.1](https://github.com/aaif-goose/goose/releases/tag/v1.50.1) on your Mac. Choose `Goose.zip` for Apple silicon or `Goose_intel_mac.zip` for Intel. The skill never opens the app or edits its settings.

- **Current Terraform install.** In your private [launcher terminal](../skills/setup-hetzner-brain/references/netboot.md#run-the-pinned-launcher), run `brain resume "$RUN" --step pairing`. Verify the server ID and enter `SHOW` followed by a space and that number. Save the details privately and press Return to clear the display.
- **Optical or manual install.** [Verify the certificate](../skills/setup-hetzner-brain/references/console.md#5-verify-the-private-connection) and follow [manual pairing](../skills/setup-hetzner-brain/references/console.md#manual-pairing) on your verified machine.

In Goose, use [all four external backend fields](../skills/setup-hetzner-brain/references/console.md#desktop-reconnect). Use the server's private HTTPS address on port 3284, the colon-separated TLS fingerprint, `/data/goose` and the 64-character **Secret Key**. Keep the Together API key on the server. Restart Goose yourself and [verify the connection](../skills/setup-hetzner-brain/references/console.md#before-sending-and-after-reconnecting). Model requests incur charges.

Only with separate billing approval and an enforceable limit, ask Goose to remember a made-up project name in this conversation. Quit Desktop, reopen the same conversation and ask for the name. On the brain, confirm the chat appears in the five most recent server sessions.

```bash
sudo -Hu goosehub env GOOSE_PATH_ROOT=/data/goose GOOSE_DISABLE_KEYRING=1 \
  /usr/local/bin/goose session list --limit 5
```

Confirm the [base acceptance checks](acceptance.md) before adding [optional coding](coding-agents.md).

For startup errors or a lost connection, follow [recovery after reboot](security.md#after-a-reboot).

## Standalone Terraform

For infrastructure only, use the [Hetzner module](../terraform/hetzner/main.tf) in a separate private directory outside Git. Leave `setup_server` off. Never run raw Terraform against a launcher-managed run.

1. Copy `main.tf`, `outputs.tf` and `.terraform.lock.hcl` into the empty directory. Use Terraform 1.16.2 and supply the dedicated project’s `HCLOUD_TOKEN` through the environment.
2. In `terraform.tfvars.json`, set a unique `run_id`, `server_type` to `cpx42`, `location` to `hel1`, a fresh Ed25519 `owner_ssh_public_key` without a comment and **public** `user_data`. Debian starts immediately and runs that cloud-init configuration. Keep credentials out of these files.
3. Check the project and price. Run `terraform init -lockfile=readonly` and `terraform plan`. Expect one firewall, one SSH key and one server. With purchase approval, run `terraform apply` and review the displayed plan before confirming. Keep the private state for future plans and separately authorized destruction.
