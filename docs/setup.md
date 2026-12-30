# Set up the brain

On your Mac, install [Tailscale](https://tailscale.com/download/mac) and [Goose Desktop 1.50.1](https://github.com/aaif-goose/goose/releases/tag/v1.50.1). Choose `Goose.zip` for Apple silicon or `Goose_intel_mac.zip` for Intel. The server runs Goose 1.51.0.

**Already started?** Resume the original installation method. For [Terraform recovery](../skills/setup-hetzner-brain/references/netboot.md#start-with-the-original-run), keep the original private run directory, ledger, pinned runtime, Terraform state and both encrypted recovery copies. For an [optical install](../skills/setup-hetzner-brain/references/autoinstall.md#resume-after-an-interruption), use the recorded server. On an installed brain, skip installation and follow [reboot recovery](security.md#after-a-reboot) or [optional coding](coding-agents.md).

For a fresh server, start with the [setup skill](../skills/setup-hetzner-brain/SKILL.md). **Terraform network boot is the default for a fresh Helsinki CPX42** on a supported Mac. The [Mac checklist and key guide](../skills/setup-hetzner-brain/references/netboot.md#fresh-purchase) show where to get missing keys. With the keys ready and private unlock authorized, the skill runs the steps through Desktop verification without asking you for passwords. See the [earlier installation trials](hetzner-trials.md#terraform-network-boot).

Before approving the purchase, check the quote and firewall timing. Terraform includes the deny-inbound firewall when creating the server. Debian starts immediately. The skill checks the applied firewall after boot and before you separately approve erasing the identified disk. Choose the [powered-off optical install](../skills/setup-hetzner-brain/SKILL.md#before-spending-on-an-optical-install) for inspection before first power-on, other supported x86 shapes or locations, or a Linux runner.

Open Desktop once, then quit it. The skill can pair an empty external backend automatically on Desktop 1.50.1. Keep an existing pairing. For other versions use [manual pairing](../skills/setup-hetzner-brain/references/console.md#manual-pairing). Give separate, bounded approval for paid model tests. Before personal use, [restore a separate encrypted backup](security.md#backups-and-updates).

The numbered steps below cover a **fresh manual install** only.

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

Record the private URL and TLS fingerprint. For Mac verification, use Python 3.10 or later and the Tailscale CLI. On your Mac, from the checkout, run `cd skills/setup-hetzner-brain`. Set `BRAIN_IP` to the Tailscale IPv4 address and `FINGERPRINT` to the colon-separated TLS fingerprint. [Verify the certificate](../skills/setup-hetzner-brain/references/console.md#5-verify-the-private-connection) before entering the pairing key.

In the private Ubuntu terminal, run `sudo cut -d= -f2- /etc/personal-ai/pairing.env`. Keep the key out of chat. Paste the key only into **Secret Key**. Check [all four external backend fields](../skills/setup-hetzner-brain/references/console.md#desktop-reconnect) and close the terminal. [Verify the connection](../skills/setup-hetzner-brain/references/console.md#before-sending-and-after-reconnecting) before sending. Model requests incur charges.

Only with separate billing approval and an enforceable limit, ask Goose to remember a made-up project name in this conversation. Quit Desktop, reopen the same conversation and ask for the name. On the brain, confirm the chat appears in the five most recent server sessions.

```bash
sudo -Hu goosehub env GOOSE_PATH_ROOT=/data/goose GOOSE_DISABLE_KEYRING=1 \
  /usr/local/bin/goose session list --limit 5
```

Confirm the [base acceptance checks](acceptance.md) before adding [optional coding](coding-agents.md).

For startup errors or a lost connection, follow [recovery after reboot](security.md#after-a-reboot).
