# Terraform Network Boot Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Create a fresh Hetzner brain with Terraform, automate the encrypted Ubuntu install and reach the existing verified Mac Desktop setup.

**Architecture:** Terraform creates a deny-inbound firewall and a Debian VM. The repository’s Ubuntu installer renders the public cloud-init configuration that Terraform delivers. The Skill verifies recovery and disk identity before erasure, then handles unlock, pairing and end-to-end verification.

**Tech Stack:** Terraform 1.16.2, hetznercloud/hcloud 1.72.0, cloud-init, GRUB, Ubuntu Subiquity/curtin, LUKS/LVM, age, Python and the existing Hetzner console and Mac helpers.

**Spec:** [Terraform network boot for the encrypted Hetzner brain](../specs/2026-12-24-terraform-netboot.md)

## Global Constraints

- Start with `debian-13`, Ubuntu 24.04.5 amd64, `cpx42` and `hel1`. Keep the public seed at or below 32,768 bytes.
- Accept one fresh system disk and zero attached data volumes. Require positive disk confirmation and recoverable credentials before erasure. Keep one private unlock per reboot.
- Only public material crosses the Terraform boundary. Consume `HCLOUD_TOKEN` from the environment. Keep local state private and persistent, outside Git.
- Keep public ingress closed from creation. Run no Terraform provisioners. Preserve existing machines and pairings. Keep the optical path available.
- Live gates require scoped purchase approval and separate approval for billed Desktop tests. Use Superpowers writing-skills for every edit to the setup skill, including its packaged helpers and references.

## Review Focus

1. A valid kernel boots an unverified ISO, or Casper keeps the installation disk mounted. Task 2 must stop before storage.
2. The wrong Mac identity, a truncated QR or an interrupted backup leaves the owner unable to unlock. Task 1 must withhold the erase receipt.
3. An extra disk, a reused server or a stale receipt could select the wrong target. Tasks 1 and 4 must reject it before writing.
4. A lost apply response or a changed seed could purchase a duplicate or replace an installed brain. Task 3 must recover by ID and reject replacement.
5. An installer power-off or local Goose fallback could look like success. Tasks 5 and 6 must verify the actual encrypted root and remote conversation after reboot.

---

## File map

Paths are relative to the repository root. `skill/` abbreviates `skills/setup-hetzner-brain/` in the task lists. You can run Terraform from `terraform/hetzner/` with a rendered public seed, or exercise the installer in QEMU. The Skill brings these steps together for assisted setup.

| Files | Responsibility |
| --- | --- |
| `terraform/hetzner/{main.tf,outputs.tf,.terraform.lock.hcl,tests/fresh.tftest.hcl}` | Cloud resources, stable outputs and provider contract tests |
| `installer/ubuntu/{render.py,release.json,bootstrap.sh,installer.py}` | Render the public seed on the host, pin Ubuntu media, boot once and gate disk writes in the guest |
| `scripts/netboot.py` | Run Terraform, check plans and reconcile interrupted runs from a checkout |
| `skills/setup-hetzner-brain/scripts/{installer_console.py,mac_prompt.py}` | Private console and Mac recovery prompts |
| `tests/{test_netboot_recovery.py,test_netboot_seed.py,test_netboot_lifecycle.py,netboot-qemu.sh}` | Credential and lifecycle cases, installer-profile checks and real x86 guest tests |
| `skills/setup-hetzner-brain/{SKILL.md,references/netboot.md,runtime.rev}`, `docs/{setup.md,acceptance.md,hetzner-trials.md}`, `.github/workflows/quality.yml` | Owner workflow, CI and release evidence |

### Task 1. Prove recoverability before authorizing erasure

**Files:** `installer/ubuntu/installer.py`, `skill/scripts/{installer_console.py,mac_prompt.py}`, `tests/test_netboot_recovery.py`.

**Interface:** The installer emits an age-encrypted QR. Its versioned payload has `run_id`, `server_id`, `disk_serial`, `disk_bytes`, `luks_password`, `admin_password` and `receipt`. The private Mac command `mac_prompt.py recover-netboot RUN_DIR SERVER_ID` returns success only after readback, confirmation and accepted receipt. The ledger stores the stage and IDs.

- [ ] Write `test_receipt_requires_recovery_and_matching_disk`. Exercise a real age round trip. Assert zero console writes with a wrong identity, truncated frame, failed backup readback, mismatched ID/serial/size or declined erase. A new installer session rejects a receipt from the preceding session.
- [ ] Run `python3 -m unittest discover -s tests -p test_netboot_recovery.py` and observe a failure at the missing recovery implementation.
- [ ] Generate independent printable random credentials and a single-use receipt in installer RAM. Ship the age and QR tools from authenticated packages in the verified installer environment. Bind the receipt to the current inventory and session. Reuse the authenticated console transport and QR decoder. On the Mac, save only ciphertext with private permissions, validate the saved recovery copy in the owner's private foreground process, then confirm the exact disk. Keep private keys in an owner-chosen identity location. Ensure an absent or unreadable recovery identity stops preflight before purchase.
- [ ] Repeat the test command. Verify correct credentials can be recovered offline, a harmless interrupted handoff resumes on the same live session, and neither secrets nor the receipt appear in stdout, exceptions, arguments or ledger. Run the QR through the actual supported console frame dimensions.
- [ ] Bind a dedicated installer virtual terminal to the expected API server ID for the QR and receipt. Show the live disk serial and capacity before consent. Create the encrypted recovery file exclusively with mode 0600 and verify a separately saved copy. Verify that repeating recovery preserves the earlier copy.
- [ ] Commit as `feat: verify netboot recovery before disk approval`.

### Task 2. Boot authenticated media into RAM

**Files:** `installer/ubuntu/{release.json,bootstrap.sh,render.py}`, `tests/{test_netboot_seed.py,netboot-qemu.sh}`.

**Interface:** From the repository root, `python3 installer/ubuntu/render.py --base-profile BASE/user-data --run-id ID --recipient PUBLIC_RECIPIENT --out DIRECTORY` produces public `user-data`. The assisted workflow supplies the existing public profile from `autoinstall.py export BASE`. The renderer consumes its SSH settings and late staging command and constructs the network-boot storage and identity configuration. Read installer assets relative to `render.py`. The manifest pins the architecture, point release, signer fingerprint and digest of the exact ISO. Test this interface with a public profile fixture from an unrelated working directory.

- [ ] Write `test_seed_selects_only_debian_for_bootstrap` for Debian, the live Ubuntu installer and installed Ubuntu. Assert no Debian boot action on either Ubuntu stage. Add QEMU cases `valid-media`, `wrong-digest` and `source-disk-busy`, with a disposable disk and a marker before partitioning.
- [ ] Run `python3 -m unittest discover -s tests -p test_netboot_seed.py` and `bash tests/netboot-qemu.sh valid-media`. Observe the missing renderer and boot marker.
- [ ] Download the exact ISO to Debian and verify its signed SHA256SUMS using a pinned Ubuntu signing key. Extract kernel and initrd from those verified bytes. Boot that ISO from disk with GRUB and Casper's RAM-copy mode, retaining `ci.ds=Hetzner autoinstall`. This deliberately changes the trial's second network fetch. Configure a one-shot GRUB entry, reserve RAM for the whole ISO and fail closed on missing media, insufficient memory or a pending boot already consumed.
- [ ] In QEMU, prove the installer runs after releasing every mount and loop backed by the source disk. If stock RAM-copy leaves a dependency, add a release-specific initramfs hook to copy the verified ISO into tmpfs, verify the copy and release the source before Casper mounts it. Keep this task open until all three cases pass. Test a corrupt manifest signature and an interrupted download. Neither may select the installer boot entry. [Ubuntu image verification](https://documentation.ubuntu.com/security/software-integrity/image-verification/)
- [ ] Write a per-run marker on the disposable Debian filesystem before switching boot entries. Verify the installer can inspect that marker read-only and release the mount before evaluating storage.
- [ ] Commit as `feat: boot verified Ubuntu install media from RAM`.

### Task 3. Give Terraform sole ownership of the new resources

**Files:** `terraform/hetzner/{main.tf,outputs.tf,.terraform.lock.hcl,tests/fresh.tftest.hcl}`, `scripts/netboot.py`, `tests/test_netboot_lifecycle.py`, `.github/workflows/quality.yml`.

**Interface:** Module inputs are `run_id`, `server_type`, `location`, `owner_ssh_public_key` and `user_data`. Outputs are `server_id`, `firewall_id`, `ipv4` and `ipv6_network`. From the checkout, run `python3 scripts/netboot.py ACTION RUN_DIR`, where `ACTION` is `plan`, `apply`, `status` or `destroy`. It resolves `terraform/hetzner/` relative to its own location and uses one explicit project and saved state. Normal apply consumes the reviewed saved plan.

- [ ] Write a mocked Terraform plan asserting the firewall reference is in the initial server request, an SSH public key suppresses generated root credentials, no optical media is attached and the seed fits the byte limit. Add lifecycle fixtures for a timed-out create followed by a matching live server, both replacement action orders, a mismatched project and an unexpected attached volume.
- [ ] Run `terraform -chdir=terraform/hetzner test` after init and `python3 -m unittest discover -s tests -p test_netboot_lifecycle.py`. Observe the missing resources or rejected test expectations.
- [ ] Pin the tested provider and commit its lock file. Create the deny-inbound firewall, run-owned SSH key resource and VM with run labels. Track provider-created primary IP IDs in the ledger. Reuse existing inventory and pricing calculations for the exact shape and project. Store state, saved plans and the ledger in a mode-0700 run directory under umask 077. Check UTF-8 byte length in the renderer. Use Terraform locking and saved-plan inspection to reject any normal deletion, replacement or ambiguous existing candidate. Reconcile a timed-out create against live IDs and state before any retry. Require an explicit destroy plan restricted to that run's IDs.
- [ ] Run `terraform fmt -check -recursive terraform/hetzner`, `terraform validate` and the two test suites, with Terraform commands in the module as appropriate. Include fmt, init without a backend, validate and mocked tests in CI without a Hetzner token. Verify a second unchanged plan has zero changes.
- [ ] Exercise the missing-state fixture. Recover a proven run-owned resource into the same state and review the resulting plan before continuing. Ambiguous ownership leaves the run paused.
- [ ] Commit as `feat: manage fresh brain resources with Terraform`.

### Task 4. Install Ubuntu on exactly the approved disk

**Files:** `installer/ubuntu/{installer.py,render.py}`, `tests/{test_netboot_seed.py,netboot-qemu.sh}`. Reuse the staging command and pinned brain bundle embedded in the exported public base profile.

**Interface:** The live profile calls the Task 1 gate from Subiquity early commands. It consumes the verified media, bootstrap marker, matching per-run instance metadata and approved disk serial and size. Only after the gate passes can Subiquity consume the final storage and identity profile. [Subiquity autoinstall reference](https://canonical-subiquity.readthedocs-hosted.com/en/latest/reference/autoinstall-reference.html)

- [ ] Add QEMU cases `encrypted-root`, `extra-disk`, `stale-receipt` and `interrupted-install`. Assert the sentinel partitions on rejected targets survive. For success assert a LUKS parent of the mounted root, sudo for `brainadmin`, the staged service and one unlock after cold boot.
- [ ] Run `bash tests/netboot-qemu.sh encrypted-root` and observe that no installed, unlockable root is produced yet. Include both guest assertions after unlocking.

  ```bash
  lsblk -sno TYPE "/dev/block/$(findmnt -nro MAJ:MIN /)" | grep -Fxq crypt
  id -nG brainadmin | tr ' ' '\n' | grep -Fxq sudo
  ```

- [ ] Match the disposable Debian bootstrap marker, server identity and exactly one eligible system disk, ignoring RAM-backed installer media. Reject existing LUKS, unexplained partitions, ambiguous serials and mounted target devices. Recheck immediately before partitioning. Supply curtin with a root-only tmpfs key file and give Subiquity only the administrator verifier. Use password prompting for installed cryptroot. Disable installer refresh for the pinned release. Reuse the checked late-stage brain bundle, restrict SSH as today and power off on success. [Curtin storage configuration](https://curtin.readthedocs.io/en/latest/topics/storage.html)
- [ ] Run all four cases with unique synthetic credentials. Inspect raw and rendered Terraform artifacts, metadata, boot partitions, unpacked initramfs, installer/autoinstall logs and target logs for the canaries and any embedded key file. Verify offline that the recovered LUKS credential unlocks and another value fails. Boot twice and confirm the installer never runs again. A partial installation requires inspection and a fresh decision.
- [ ] Commit as `feat: install the encrypted brain on the confirmed disk`.

### Task 5. Resume the same brain and reach Desktop

**Files:** `scripts/netboot.py`, `skill/{SKILL.md,references/netboot.md,runtime.rev}`, `docs/setup.md`, `tests/{test_netboot_lifecycle.py,test_brain_skill.py}`.

**Interface:** The ledger records the provisioning method and last observed stage. `python3 scripts/netboot.py status RUN_DIR` reports resource identity and observable progress. An installed brain enters the existing private first-boot and pairing flow. A separately installed skill reads a full repository commit from `runtime.rev`. It reuses a clean checkout at that commit or obtains a detached checkout from the official repository. Resolve and verify that checkout before accessing cloud credentials. Record the revision in the run ledger for resume.

- [ ] Write `test_resume_after_poweroff_requires_guest_proof`, `test_resume_after_unlock_skips_installer` and `test_optical_ledger_stays_on_optical_path`. A saved ID, power state or healthy socket alone must never set the completion stage.
- [ ] Run the lifecycle suite and observe the missing stages. Run the existing skill tests to record the optical baseline.
- [ ] Exercise both entry points from an unrelated directory. With only a copied skill available, obtain the pinned runtime from a local fixture Git remote and render a seed. With a matching checkout, render the same bytes offline. Reject unavailable revisions and altered runtime files before any cloud call. Keep the existing standalone optical tests passing.
- [ ] Add the opt-in route and recovery instructions. Poll by the same project, run and numeric ID. Before disk approval, verify the actual firewall, addresses and zero attached volumes. After power-off, power on that ID and guide the private unlock. Verify the live OS, actual root ancestry and swap via `check-storage.sh`. Continue with existing Tailscale enrollment, pinned SSH, hidden Together entry, `/data/goose` pairing and authenticated Desktop verification. Preserve Linux/manual instructions. Route optical ledgers back to their existing recovery flow.
- [ ] Run `python3 -m unittest discover -s tests`. Verify safe resume after lost status, an unavailable recovery identity, a closed Terminal and a failed unlock. Confirm the helper closes only its own prompt and never silently falls back to local Goose.
- [ ] Commit the runtime changes first. Pin that reachable runtime commit in `runtime.rev` in the subsequent skill integration commit. When updating the pin, test that an interrupted run still uses the revision in its ledger.
- [ ] Commit the skill integration as `feat: resume Terraform brains through verified Desktop pairing`.

### Task 6. Qualify one disposable installation before changing the default

**Files:** `docs/{hetzner-trials.md,acceptance.md,setup.md}`, `skill/SKILL.md`. Use the unchanged [A1–A5 acceptance definitions](../../acceptance.md).

- [ ] Record commit and versions, untouched project inventory, quoted cost and authorized server count. Start with the new route marked unqualified. Run the full offline suites on Mac and Ubuntu, including the x86 QEMU cases.
- [ ] With purchase approval, run the documented entry point once. Check public IPv4 and IPv6 ingress during bootstrap and after installation. Record only IDs, fingerprints, stage results and timings. Prove recovery readback, disk confirmation, power-off, unlock, actual encrypted root, encrypted swap backing and private SSH on this new server.
- [ ] Complete A1–A5. With separate billing approval, verify the first synthetic answer, recall after Desktop restart and recall after a server reboot with one unlock and the same pairing. Check server-side history. Exercise wrong pairing key, changed certificate fingerprint and offline server. Rerun base setup and confirm an unchanged Terraform plan. If a billed check is skipped, record it as pending.
- [ ] On success, failure or interruption, destroy the disposable resources through their owning Terraform state when the trial is finished. Compare live inventory with the initial snapshot, including both primary IPs, SSH key, firewall and any volumes or snapshots. Verify the trial Tailscale device and local trial pairing are removed while preserving previous devices and settings. Record any remaining resource by ID until resolved.
- [ ] Promote network boot to the fresh-install default only after the live tests and teardown pass and the new firewall verification timing is accepted. Keep the optical route for existing installations and owners who need pre-power-on inspection. Commit the evidence and corresponding rollout decision as `docs: record Terraform netboot qualification`.
