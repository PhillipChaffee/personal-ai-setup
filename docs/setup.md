# Set up the brain

Use a fresh x86-64 Hetzner Cloud machine. The only Mac apps needed for chat are [Tailscale](https://tailscale.com/download/mac) and [Goose Desktop](https://github.com/aaif-goose/goose/releases/tag/v1.51.0) (`Goose.zip` for Apple silicon, `Goose_intel_mac.zip` for Intel). Terminal is needed during installation.

For assisted provisioning use the [setup skill](../skills/setup-hetzner-brain/SKILL.md) from your Mac. It delivers the profile through Hetzner, verifies it in the installer and uses /opt/brain-setup on the brain. Follow the manual steps below only for a separate fresh installation.

## 1. Prepare your Mac

1. Sign in to Tailscale. Enable MagicDNS and limit access to the brain to your own devices in the tailnet policy.
2. Have an SSH key ready. The examples use `~/.ssh/id_ed25519.pub`. Only the public file ending in `.pub` belongs on the brain.
3. Create a [Together AI](https://api.together.ai/) API key. Keep it and a separate strong disk passphrase in a password manager accessible while the brain is offline.

## 2. Install Ubuntu with encryption

**Use an empty machine. The Ubuntu installer erases the selected disk.** Never select a disk from an earlier installation.

1. Create a Hetzner Cloud firewall with no inbound rules and unrestricted outbound access. Attach it when creating the brain. Choose an x86-64 server with public IPv4 for outbound access. Four vCPUs and 8 GB RAM leave room for optional coding. Use only the built-in disk.
2. Attach the **Ubuntu Server 24.04 LTS amd64 installer ISO** in the Hetzner console, open the web console and boot from the ISO. The standard preinstalled cloud image skips the disk encryption step.
3. In **Guided storage configuration**, choose the entire empty disk, **Set up this disk as an LVM group**, then **Encrypt the LVM group with LUKS**. Use a passphrase you can type with the console's boot keyboard layout. Review the proposed partitions before confirming. The root filesystem should be inside LUKS. Leave the small boot partitions as the installer requires.
4. Set the hostname to `ai-brain` and create an administrator named `brainadmin`. If you already have an administrator, use that username in place of `brainadmin` throughout the guides. Select **Install OpenSSH server**. Use your SSH public key if available. Disable SSH password login. Keep the cloud firewall in place.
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

Open the Tailscale sign-in URL on your Mac. This setup uses ordinary OpenSSH over Tailscale. Confirm the SSH host fingerprint against the console output on first connection. If you still need to add your public key, do so in the private console. Keep password authentication disabled. Verify the host key with the console, then use only the verified tailnet address with agent forwarding disabled.

Enforce key-only SSH on Ubuntu from the console before connecting. Keep the web console available as a recovery path.

```bash
printf 'PasswordAuthentication no\nKbdInteractiveAuthentication no\nPermitRootLogin no\n' |
  sudo tee /etc/ssh/sshd_config.d/00-brain.conf
sudo sshd -t && sudo systemctl reload ssh
```

## 4. Install the hub

From this checkout on your Mac, copy only the setup code and public templates. This works with local revisions and leaves your Git history and local settings on the Mac.

```bash
ssh -o ForwardAgent=no -o StrictHostKeyChecking=yes brainadmin@ai-brain 'mkdir -p ~/personal-ai-setup'
COPYFILE_DISABLE=1 tar -czf - \
  scripts/common.sh scripts/check-{brain,storage}.sh scripts/setup-{brain,coding}.sh \
  scripts/vps/systemd/{goose-serve,herdr}.service \
  config/goose/config.yaml config/goose/custom_providers/together.json \
  config/coding/{models,opencode,settings}.json config/herdr/config.toml |
  ssh -o ForwardAgent=no -o StrictHostKeyChecking=yes brainadmin@ai-brain 'tar -xzf - -C ~/personal-ai-setup'
ssh -o ForwardAgent=no -o StrictHostKeyChecking=yes brainadmin@ai-brain
```

On the brain, run the base script. It checks encryption before creating accounts or writing keys. Paste the Together key at the hidden prompt. The script downloads a checksum-verified Goose build, starts it and verifies an authenticated connection without making a paid model call.

```bash
cd ~/personal-ai-setup
sudo ./scripts/setup-brain.sh
```

Record the private URL and SHA-256 fingerprint from the output. In a **private** terminal, retrieve the pairing key below, save it in your password manager and close the terminal. Do not paste it into a chat or issue.

```bash
sudo cut -d= -f2- /etc/personal-ai/pairing.env
```

## 5. Pair Goose Desktop

On your Mac, open [Settings → Agent → External Backend (ACP)](https://goose-docs.ai/docs/guides/remote-goose-server/). Enable **Use external backend** on 1.50.1. Enter the printed HTTPS URL, pairing key and certificate fingerprint. Set **Remote Working Directory (optional)** to `/data/goose`. A blank field can send a Mac directory that does not exist on the server. For **Invalid directory path**, check this field and restart Desktop.

Use the Tailscale base URL `https://<Tailscale IPv4>:3284` without `/acp`. Enter the Goose pairing key and the verified TLS certificate fingerprint. Restart Desktop after saving. Quit Desktop before rebooting the server. Reopen it after unlock and a matching Mac TLS check.

On Desktop 1.50.1, choose **Quit** if the external backend is unreachable. **Disable External Backend & Retry** switches to a local backend. If already clicked, re-enable **Use external backend**, verify all three fields and restart Desktop. A new trial has a new address, certificate and pairing key. Check for a connection to the correct private address before sending. Confirm the conversation actually appears on the server.

Ask Goose to remember a made-up project name in this conversation. Quit Desktop, reopen the same conversation and ask for the name. On the brain, confirm the chat appears in the five most recent server sessions.

```bash
sudo -Hu goosehub env GOOSE_PATH_ROOT=/data/goose GOOSE_DISABLE_KEYRING=1 \
  /usr/local/bin/goose session list --limit 5
```

Confirm the [base acceptance checks](acceptance.md) before adding [optional coding](coding-agents.md).

If connection fails, run `sudo ./scripts/check-brain.sh` on the brain. After a reboot, [unlock the disk](security.md) first. If authentication works but the model fails, check your Together balance, key and model availability.
