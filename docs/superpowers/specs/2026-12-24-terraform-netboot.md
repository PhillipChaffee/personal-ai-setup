# Terraform network boot for the encrypted Hetzner brain

Proposed for fresh installations. The existing [encrypted-brain decision](../../adr/0002-encrypted-brain-and-optional-coding.md) defines the target. The [base acceptance tests](../../acceptance.md) define success on the Mac.

## What the trial established

In Helsinki, Terraform 1.16.2 and `hetznercloud/hcloud` 1.72.0 created a CPX42 with 16 GB RAM, a Debian 13 image and a deny-inbound firewall. Debian cloud-init staged an Ubuntu kernel and initrd. GRUB supplied `ip=dhcp`, `iso-url`, `ci.ds=Hetzner` and `autoinstall`. Ubuntu 24.04.5 amd64 fetched the live ISO into RAM, installed encrypted LVM and powered off. The next boot required one unlock. The administrator had sudo and the running root filesystem had LUKS in its device ancestry. Both experimental servers and their resources were destroyed.

That run used disposable credentials in user data. It tested published HTTPS artifact URLs, a fixed disk path and a synthetic account. It did not test production credential recovery, media verification or Goose on this route. The earlier [Desktop trial](../../hetzner-trials.md#trial-8) used the optical installer.

## From purchase to a usable brain

| Step | Owner | Result |
| --- | --- | --- |
| 1. Prepare | Skill | Select the project and owner public keys, prove local recovery works, record the initial inventory, quote the supported machine and obtain purchase approval. |
| 2. Create | Terraform | Create the firewall and fresh VM with the firewall referenced in the create request. Supply public boot data. Record resource IDs. |
| 3. Boot | Terraform | The supplied Debian cloud-init stages verified Ubuntu media and starts the RAM-resident installer once. Apply returns while Ubuntu continues. |
| 4. Confirm recovery and disk | Skill | Check the live server and firewall. Recover fresh credentials privately on the Mac, verify the backup and confirm the identified disk with the owner. Return one receipt automatically. |
| 5. Install | Terraform | The supplied Ubuntu profile partitions the confirmed disk, configures LUKS, creates `brainadmin`, stages the existing brain bundle and powers off. |
| 6. Unlock and verify | Skill | Power on the same server, guide one private disk unlock, verify the booted OS and storage, and run the existing Tailscale, Together and Goose Desktop flow. |
| 7. Maintain or retire | Skill | Resume by recorded ID, guide one unlock per reboot and check the same pairing. For a disposable run, ask Terraform to destroy its resources and reconcile the inventory. |

Terraform ownership includes declarative resources and the guest boot configuration they deliver. There is no Terraform provisioner or public SSH bootstrap. The provider starts Debian at creation. This changes the optical path's timing guarantee. It permits API verification after Debian starts and before the installer erases a disk. Owners who require inspection before any guest executes can continue to select the powered-off optical path.

## Repository layout

`terraform/hetzner/` owns the Hetzner resources and accepts a rendered public seed. `installer/ubuntu/` owns the Ubuntu media, seed renderer and code that runs during installation. `scripts/netboot.py` runs the cloud lifecycle from a checkout. Tests and operator documentation stay in `tests/` and `docs/`.

`skills/setup-hetzner-brain/` owns the assisted workflow, private prompts and Desktop pairing. A separately installed copy can obtain the reviewed repository revision recorded in `runtime.rev` before it starts a network installation. The installer reuses the existing public brain staging payload. Terraform and the installer each have one source directory.

## Proposed private handoff

The fresh installer generates independent random LUKS and administrator passwords and a one-time acknowledgment in RAM. It seals them to an owner-supplied public age recipient. An authenticated Hetzner console displays a QR code containing only the ciphertext. Each package includes the run ID, instance ID, disk serial, byte size and a fresh challenge. The Skill uses the existing private console reader. The owner's Mac saves the ciphertext, decrypts the saved copy locally and matches its contents to the guest and the project ledger. The owner keeps a separate recovery copy and the ability to decrypt it with the brain powered off. The Mac can privately present a password when the owner needs it. [age recipient encryption](https://github.com/FiloSottile/age)

Only after those checks and the owner's disk confirmation does the Skill submit the challenge through the private console. The installer then writes the disk. The QR transport, backup readback and installer handling of secrets are proposed engineering work. If they fail on the supported release, keep the optical path as the default. An owner should never have to paste a cloud credential, a console URL or an unlock password into chat.

## Release contract

- Initial target is `debian-13` to Ubuntu 24.04.5 amd64 on `cpx42` in `hel1`. Qualify other shapes and releases separately. Requote at purchase.
- One run owns one new system disk. Preserve existing brains, volumes, projects, credentials and pairings. The bootstrap recognizes its own disposable Debian installation. It never treats a disk name alone as permission to erase.
- Verify the Canonical-signed release manifest and the bytes used to boot and install. Keep owner secrets out of Terraform inputs, plans, state, user data, boot arguments, logs, initramfs and unencrypted boot storage. Only the intended verifier belongs in the installed shadow database. [Ubuntu image verification](https://documentation.ubuntu.com/security/software-integrity/image-verification/)
- Keep Terraform state in a private persistent per-project, per-run directory outside Git. The public seed is at most 32,768 bytes. Expose no inbound public ports. Retain one private unlock per reboot.
- Release requires a fresh live A1–A5 result on this route and verified teardown of trial resources. The independent encrypted backup restore in the existing acceptance guide remains a separate prerequisite before personal use.
