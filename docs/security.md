# Storage and recovery

## What stays encrypted

Both Terraform network boot and the guided optical install put Ubuntu's system filesystem inside LUKS. It includes user homes, Tailscale state, secrets, application logs and both services' working files. The installer needs small unencrypted boot partitions for boot code. Do not store personal files or unlock keys there.

| Location on the brain | Contents |
| --- | --- |
| `/data/goose` | Goose configuration, server certificate, chat databases and logs |
| `/data/herdr` | Optional coding sessions, clones, branches and worktrees |
| `/etc/personal-ai` | Root-only model key and Desktop pairing key |

Each setup and service start checks the backing device, application mounts and active swap. Use the single encrypted Ubuntu disk layout. Attaching a second data volume or mounting storage over these paths is unsupported. A failed check stops the service. Inspect `lsblk -f`, `findmnt` and `swapon --show` from the console. Preserve the original disk if you need to correct a layout.

Encryption protects a powered-off disk. While the brain is unlocked, administrators and the hosting platform can potentially access memory and files. Together processes model requests over HTTPS. GitHub receives approved publications. Review those services' retention policies. The two agents share a coding account and the same provider budget as Goose.

**FileVault is optional on your Mac.** It adds protection for local Goose data, SSH keys and temporary Git files if your Mac is lost or stolen.

## After a reboot

For **Terraform network boot**, resume [the original private run](../skills/setup-hetzner-brain/references/netboot.md#start-with-the-original-run) with its ledger, state and pinned runtime. Follow [private unlock and guest verification](../skills/setup-hetzner-brain/references/netboot.md#private-unlock-and-installed-proof). Unlock the recorded disk once, verify the current boot and encrypted storage, then [verify the server](../skills/setup-hetzner-brain/references/netboot.md#server-verification-and-reboot) with `brain resume "$RUN" --step verify-server` on current releases. Once the server passes, reconnect Desktop yourself. Preserve the original pairing.

For **optical or manual installs**, follow these steps.

1. Open Hetzner Cloud, select the brain and open its web console.
2. Enter the disk passphrase at the Ubuntu unlock prompt. Neither SSH nor Tailscale is available before this step.
3. Wait for the machine to reappear on Tailscale. Follow [Desktop reconnect and verification](../skills/setup-hetzner-brain/references/console.md#desktop-reconnect) before sending. Reattach with `herdr --remote herdr@ai-brain` if coding is enabled.
4. For a skill installation, sign in as `brainadmin` and run `sudo bash /opt/brain-setup/scripts/check-brain.sh` if needed. For the manual installation use `cd ~/personal-ai-setup && sudo ./scripts/check-brain.sh`. Check `sudo journalctl -u goose-serve -n 30` locally. Logs may contain private material.

For optical and manual installs keep the disk passphrase and a second recovery copy offline, separate from the server. For Terraform preserve both original encrypted recovery files and independent access to the owner's age identity. The skill can use those files directly for an authorized unlock after it powers on the server. Losing all unlock credentials can make the disk unrecoverable. Keep access to Hetzner and its second factor independent of the brain.

## Backups and updates

Before using real data, test an independent encrypted backup. Shut down active agent work and stop the installed services to capture consistent databases. Back up the full encrypted system or use an encrypted backup tool such as restic for `/data` and `/etc/personal-ai`. Preserve file ownership, hidden files, Git objects and the TLS key. Store the backup and its password separately. Restart the services afterward.

Restore into an isolated, encrypted test machine before relying on the backup. Verify the chat from Desktop and a saved commit from each coding worktree. Keep the original until the test passes. A provider snapshot alone leaves recovery dependent on that provider and account.

For updates, transfer the reviewed scripts and config again. Re-run the relevant setup when idle. Existing pairing and user configuration are preserved. Compare any customized files mentioned during setup. To replace a provider key, use `sudoedit /etc/personal-ai/provider.env`, then restart Goose and any installed coding service. To change pairing deliberately, replace the value in `pairing.env` with a new 64-character random hex value, restart Goose and re-pair Desktop.

The installer erases only the fresh system disk the owner explicitly approves. Migration and reformatting of existing installations are unsupported. If you have an earlier installation, keep its separate encrypted data volume, keys and infrastructure state until a migration and restore have been verified.
