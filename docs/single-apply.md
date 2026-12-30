# One Terraform apply for an encrypted brain

The goal is one `terraform apply` for a fresh Helsinki CPX42. It must finish with Goose Desktop connected to the verified Ubuntu installation on the owner's Mac. Use this checklist to decide whether to change the default in the [setup skill](../skills/setup-hetzner-brain/SKILL.md).

## What counts as one apply

The skill can prepare the Mac, initialize Terraform, render public inputs and present a saved plan for review. The one apply must cover creation through authenticated Desktop verification. Count actual Terraform processes. A command that starts another apply, leaves work running after success or needs a sequence of setup commands fails this test.

- Keep purchase, exact disk erasure, private unlock, paid messages and deletion separately authorized. Use existing consent only within its scope. The disk identity arrives after purchase. The same apply can wait for that decision.
- With prerequisites and authority in place, require no Terminal pop-ups, password copying, web login, manual console input or routine interaction. Offer private guidance only for a missing prerequisite. Keep manual recovery available.
- Treat a verified connection and a paid model reply as separate outcomes. Never send a message as a side effect of apply.
- Keep plan, status, recovery and destruction available. They do not count as extra setup steps after a healthy fresh apply. A no-op plan describes infrastructure. It cannot establish a fresh Desktop connection.

## Running Terraform yourself

The [Hetzner module](../terraform/hetzner/main.tf) also works as a standalone Terraform root. Leave `setup_desktop` at its default of `false` for infrastructure only. Use a **separate** private workspace and state outside Git. Never run raw apply, import or destroy in a skill-managed run.

1. Copy `main.tf`, `outputs.tf` and `.terraform.lock.hcl` to the empty workspace. Use Terraform 1.16.2 with the dedicated project's `HCLOUD_TOKEN` in the environment. Use private permissions for the plan, state and backup.
2. In `terraform.tfvars.json`, set a unique `run_id`, `server_type` to `cpx42`, `location` to `hel1`, a new `owner_ssh_public_key` without a comment and the intended **public** `user_data`. Debian starts immediately. The supplied cloud-init configuration determines what it runs. Keep every private key, password and service credential out of these inputs.
3. Check the project inventory and price independently. In that workspace run `terraform init -lockfile=readonly` and `terraform plan`. Review exactly one firewall, SSH key and server. For an authorized purchase, run `terraform apply` and confirm its displayed plan. Retain that workspace for future plans and separately authorized destruction.

Direct Terraform manages infrastructure only. The skill's [one-apply route](../skills/setup-hetzner-brain/references/netboot.md#one-apply-through-desktop) also supervises installation, handles private approvals and verifies Desktop. Its launch command runs one saved-plan apply with a local completion check. Terraform owns the three cloud resources. The local check waits for the Mac. Its public state contains the run and resource IDs. A failed check leaves the VM available for recovery.

## Reference installation

Compare against [the reviewed implementation](https://github.com/PhillipChaffee/personal-ai-setup/tree/e5fc0abff15494bfc3753feae399328b9d4b8ad6) and its signed runtime `b2a5626`. Keep [ADR 0002](adr/0002-encrypted-brain-and-optional-coding.md), the [installation and recovery guide](../skills/setup-hetzner-brain/references/netboot.md) and [base acceptance tests](acceptance.md) in force.

| Evidence before the change | What it establishes |
| --- | --- |
| [December 29 trials](hetzner-trials.md#hetzner-qualification) | A clean second plan coexisted with an installer refusal. A later installation passed A1 through A5, including billed history checks and visible rejection tests. |
| [December 30 trials](hetzner-trials.md#unattended-setup-and-retirement-on-december-30-2026) | The full run used a corrected console reader. A clean rerun verified that reader through enrollment readiness. Both were destroyed. Neither sent a model message. |
| [Local and Linux tests](https://github.com/PhillipChaffee/personal-ai-setup/actions/runs/52655124486) | On `e5fc0ab`, macOS and Ubuntu each passed 239 of 240 tests. Ubuntu covered staging. The Mac covered Terraform's state lock. All 240 names matched. |
| [Terraform mocks](../terraform/hetzner/tests/fresh.tftest.hcl) | Three checks passed on Terraform 1.16.2 and hcloud 1.72.0. The second plan left the firewall, key and VM unchanged. |

These are baseline observations. Record candidate results separately. Require evidence for every retained behavior, including tests that fail safely.

## Preservation checklist

### Before spending

| Preserve | Test and expected outcome |
| --- | --- |
| Installation choice | A fresh supported Mac can use network boot. Preserve the powered-off optical path for inspection before first boot, other supported hardware and Linux. Never switch an existing or interrupted install to another method. |
| Release integrity | Start from a standalone skill and a clean offline checkout. Fetch the exact reviewed runtime. Resume old runs on their recorded revision. A missing pin, changed cache, changed module or changed public input stops before a write. Keep signed revisions reachable after merge. |
| Owner readiness | Check the SSH signer and fresh owner Ed25519 public key, age encryption and decryption, independent backup location, Tailscale account and access rules, initialized Desktop and private console access. Preserve existing profiles and shared policies. |
| Service credentials | Use the dedicated project's `HCLOUD_TOKEN` privately with no competing context. A missing Tailscale or Together key can use an authorized masked prompt. Reject cancellation, invalid keys, organization keys and keys for the wrong service. Keep one-use enrollment separate from the Together project key and Desktop pairing key. |
| Private state | Use a dedicated owner-only directory outside Git, mode 0700, with private records at 0600. Retain the ledger, local Terraform state, provider lock and original token binding. Reject symlinks, concurrent writers, changed projects, injected CLI settings and altered plans. |
| Purchase scope | Quote the live gross server price and IPv4, separate usage costs, hardware, location and run. Review the saved plan and public input digest. Changed price, approval, project, resource ID or action requires a stop. No implicit replacement, adoption, deletion or additional purchase. |

### Cloud resources and installation

| Preserve | Test and expected outcome |
| --- | --- |
| Resource ownership | Record the paginated inventory before purchase. Match Terraform, the ledger and the API by ID. Expect one new server, one empty deny-inbound firewall and one fresh project SSH key. Check both auto-deleting primary IP IDs and addresses. Reject conflicting labels, extra keys, selectors, volumes, attachments or unrelated inventory changes. |
| Firewall timing | Include the firewall in the create request. Debian starts immediately. Verify the applied firewall and exclusive target before erasure. During bootstrap and after setup, test public TCP 22 and 3284 over IPv4 and IPv6 with working network controls. Keep outbound access available. |
| Boot integrity | Keep the public cloud-init input within 32,768 bytes. Verify the Ubuntu 24.04.5 amd64 image against the pinned signer, signed manifest, size and digest. Boot once, use the verified RAM copy and release the source disk. Stop on corrupted media, interrupted download, failed RAM mount or a busy disk. |
| Disk identity | Match the project, run, server, serial, size, bootstrap layout and exact live offer digest. Inspect without input. Reject an extra disk, a changed offer, stale receipt, reused system or unexpected partition table. Recheck immediately before the first write and restrict subsequent writes to that disk. |
| Recovery before erasure | Generate fresh administrator and LUKS credentials in the guest. Encrypt them for the owner's age identity. Save two independent private copies, one outside the run. Decrypt, compare and recheck both before submitting one receipt. Reject damaged, replaced, linked or missing copies. A declined offer leaves the disk intact. |
| Installer restart | Record pending intent before sending input. A matching acknowledgment settles the original receipt without resending. Preserve uncertainty on power loss or an ambiguous frame. Require fresh consent before any permitted resubmission. A consumed receipt or restarted installer cannot reformat the disk. |
| Installed system | Prove the current server, boot ID, installation marker, Ubuntu version, architecture, `ai-brain`, administrator access and actual root device. Verify LVM over LUKS on the approved disk, encrypted application paths and safe swap. Reject overmounts, unsafe swap and symlinks at setup and service start. Only boot code belongs on readable boot partitions. |

### Private access and Desktop

| Preserve | Test and expected outcome |
| --- | --- |
| Console input | Poll without typing, with bounded waits. Stop on an unknown layout, unstable frame, shared console or expired wait. After observed shutdown and authorized power-on, verify both recovery copies and two complete matching unlock frames. Record the attempt before the first key. Send once per boot. Do not automate an uncertain retry or unattended future reboots. |
| Tailscale | Seal one enrollment key to the exact live guest request. Match the intended tailnet and online peer ID and address. Wrong-account, expired, reused or interrupted enrollment must not send a second key, alter the Mac's login or change policy. Use ephemeral devices only for trials. |
| SSH | Match the console host key and boot to the peer and authenticated guest before dismissing the prompt. Reject stale QR frames and changed pins. Require the expected listener only on the Tailscale address. Never start public SSH for bootstrap. |
| Hub | Preserve the checksum-verified Goose 1.51.0 service, `goosehub` account, Together provider, `zai-org/GLM-5.3-Flash` default and existing owner settings. Verify root ownership of `/etc/personal-ai` at 0700 and its key files at 0600. Never silently regenerate missing pairing material on an existing hub. |
| Desktop | On Desktop 1.50.1 pair a blank profile to the verified peer over HTTPS on port 3284 with `/data/goose`. Verify the saved endpoint, TLS fingerprint, rejection of a wrong secret, authenticated ACP session loading and a live Desktop socket. Reject incomplete socket records, a different backend or a running disconnected app. Preserve unrelated preferences. |
| Failure behavior | Wrong fingerprint, wrong key and an offline brain must each warn visibly. Quit on the warning. No message, local fallback, credential reset or overwrite of an existing profile. A server health check or transport-only failure does not prove this UI behavior. |
| Secret handling | Use synthetic canaries. Scan process arguments, child environments, public inputs, plan and state exports, Terraform output, logs, boot media, initramfs and temporary files. Only the intended process may receive each secret. Check literal and encoded forms. Record counts and outcomes only. Keep passwords, QR frames, URLs and service secrets out of reports. |

### Repeat, recover and retire

| Preserve | Test and expected outcome |
| --- | --- |
| Repeat safely | A second plan has no changes. Repeat setup and reconnect after quitting Desktop. Preserve chat history, keys, fingerprint, peer, configuration and run ID. Do not repeat erasure, enrollment, install or pairing. An old success flag cannot substitute for current verification. |
| Interrupt safely | Interrupt creation, state persistence, recovery, unlock, enrollment, SSH confirmation and Desktop pairing. Reconcile only independently proven IDs. Stop on ambiguous ownership. Never repurchase after a missing response. Preserve partial runs for authorized cleanup. A failure on the Mac must not mark the VM for replacement. |
| Reboot | Require a new boot ID and one authorized unlock. Verify the same encrypted disk, host key, peer, certificate, pairing and saved chat. Reject a stale pre-reboot proof. Leave a reboot outside the supported flow to private recovery. |
| Base scope | Keep coding optional. The base needs no GitHub account, GitHub write credentials on the brain, coding services or scheduled jobs. Preserve existing coding data and approved publication from the Mac. If coding is selected, run [B1 through B5](acceptance.md#optional--remote-coding) for both tools. |
| Retirement | Review a separate destroy plan against the original state and approvals. Restore only the exact disposable Desktop backend. Log out only the verified guest. Verify peer removal, including any mistaken enrollment. A remaining entry requires authorized cleanup. Never change unrelated devices. |
| Zero leftover cost | After success, cancellation or failure of a trial, compare servers, firewalls, SSH keys, primary IPs, volumes, images including backups and snapshots, floating IPs, load balancers and networks against starting IDs. Require empty run state. Verify both IPs are gone. Preserve permanent recovery records. Retire disposable keys and copies only after verification. |
| Independent backup | Before personal use, restore an encrypted data backup in isolation. Check conversations, pairing and any coding work as described in [storage and recovery](security.md#backups-and-updates). The two credential copies alone cannot restore data. |

## Evidence required before switching the default

Run these checks on the exact candidate revision. Record the runtime, operating systems, versions, test counts, skips, failure point and cleanup result. Keep the current installation route available until the candidate passes.

1. Run `python3 -B -m unittest discover -s tests -v` on Mac and Ubuntu. Compare test names and outcomes to the baseline. Resolve each skipped case on a suitable host. Run the [quality checks](../.github/workflows/quality.yml), links, shell, workflow, secret and dependency checks.
2. With Terraform 1.16.2 and the locked hcloud provider, run format, init with `-lockfile=readonly`, validate and `terraform test` in [the module](../terraform/hetzner). Inspect the planned actions. Exercise an actual saved-plan apply against isolated services, including failure and retry. Mocks alone do not prove provisioner execution.
3. Verify actual Terraform process count and ordering. Observe the live disk decision after creation and Desktop proof before successful apply exit. Stop or disconnect each participant during handoff. Check lock release, state durability and absence of secret leaks, duplicate writes or replacements. Verify no setup action runs on destroy.
4. Run the [six media cases](../tests/netboot_qemu.py) and [five disk scenarios](../tests/storage_qemu/README.md) against the candidate installer. Compare public payloads with the qualified version. Report any reused evidence and prove the relevant bytes are unchanged.
5. Run one fresh, authorized disposable server through the supported Mac path and [A1 through A5](acceptance.md#base--goose-desktop-on-my-mac). Count saved user turns on the server. For paid recall checks use only the separately approved synthetic conversation and budget. Mark unsent messages and unobserved UI checks as unverified.
6. Exercise interruption and retirement independently. Verify the Mac profile, tailnet, Terraform state and inventory after every trial. Report any gaps before promoting the candidate. Keep a rollback path to the previous release for new runs. Recover existing runs with their original release.
