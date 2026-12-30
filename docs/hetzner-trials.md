# Base brain installation trials

December 15–16, 2026, from an Apple silicon Mac with hcloud 1.69.0 and Goose Desktop 1.50.1. Started at fdbdc8b. The installer pins Goose 1.51.0. No coding agents requested.

## Installer verification

Hetzner reported CPX32 available in hel1, with 4 shared x86 CPUs, 8 GB RAM and 160 GB disk. Public ISO 122900 was Ubuntu Server 24.04.3 amd64. Gross prices were USD 35.49/month plus 0.60 for IPv4, or 0.0579/hour combined. All five trials started with all 14 hcloud inventory categories empty. Each server was off with exactly one applied, empty firewall before ISO attachment and boot. IDs stay in the private ledger.

1. The original 13,578-byte profile produced the language menu. The installer reported NoCloud. Fetching Hetzner metadata returned SHA-256 `4cd7a792ee1ca9785f6c0d7d1c44b452de33e24a7a07a3655262bd32f5b1e229`. The live root lacked /autoinstall.yaml. Copying the matching profile there and restarting Subiquity reached guided storage. The server, its two primary IPs and firewall were removed and empty inventory confirmed.
2. A fresh server used an Ed25519 test identity and the earlier bundle. Profile SHA-256 was `25aa98ae6ff0c634c736ec0247d5cfd8747d562f2b44d8b3be466d0c54802d84`. Initial console typing lost Shift. Cancelling the line and retrying with explicit Shift events reached guided storage. A repeat detected that screen and sent no input. After approval for this disk only, the operator used synthetic credentials. The installer showed ext4 on LVM over dm-crypt backed by crypto_LUKS, plus boot and EFI partitions. Both TCP 22 and 3284 timed out from the Mac via public IPv4 and IPv6 during installation. Ubuntu completed installation. The helper detached the ISO at the media removal prompt and confirmed ISO None. Disk unlock succeeded, then first boot passed the storage guard and reached Tailscale sign-in. The Mac session was interrupted before authorization. The server ran for about 9.5 hours. After resuming, the in-memory test credentials were gone and no new matching peer appeared on the Mac. Cleanup removed the server, firewall and both IPs. The full inventory was empty.
3. The rebuilt bundle SHA-256 was `7be59e0f3ac0028063a2aa7ccd5f4626df5bd20f85991f3fa70cfb4b19ef87a2` on both Mac and Linux. The 15,344-byte profile with the owner's public key had SHA-256 `e8306314a86753757d5b541c24719a5bd6ca55460d1edc19e94e0a6b9010b01e`. A temporary Mac timer guarded cleanup for this unique label. The loader declined an early attempt during boot. After the language menu appeared the committed command reached guided storage with no manual profile transfer. The sole 152.589 GiB disk matched the plan. After owner approval, the installer configured dm-crypt, LVM and the encrypted root. The four public port checks timed out again during installation. Before staging, curtin stopped at apt-get update with exit code 100. The noble-security universe English translation index had a different size from its signed metadata. Cleanup returned the project to empty. The next profile skips optional translations and requests three retries for transient downloads.
4. On commit 6290a01, the 15,420-byte profile had SHA-256 `6c15ffabae0bd1bbf6fd16040033dd5cf1d593c522cc9b9ec7871c5f6f749351`. Both independent archive rebuilds matched the committed bytes. The guarded load command reached guided storage from the language screen. With standing approval for disposable test disks, the operator confirmed the only disk, selected encrypted LVM and used fresh synthetic credentials. The installer shell confirmed ext4 on LVM inside crypto_LUKS and the target APT settings (translations disabled, three retries). A trial-only systemd override disabled [automatic Goose session naming](https://goose-docs.ai/docs/guides/sessions/session-management/) to avoid a separate model call. Ubuntu finished security updates and reported installation complete. At the media prompt, eject and status both verified ISO None. Unlock succeeded, first boot passed its storage check and the private Tailscale sign-in prompt appeared.

### Trial 4 after unlock

The first Tailscale sign-in timed out. From the installed console the operator verified the original process had stopped, ran the storage check again (including /swap.img) and resumed first-boot.sh. The owner approved the second prompt. The peer's machine ID matched on both ends. The normal SSH service and socket were masked. Mac OpenSSH 10.3 printed a banner comment on stdout before the key, so the original parser stopped. The revised helper accepted the single Ed25519 record matching the console, with strict checking. The automation shell lacked the user's agent socket. Using the authorized Mac session's agent succeeded as brainadmin on ai-brain without forwarding. The hostname check worked directly from the documented Mac recovery snippet.

Pasting through the web console yielded an empty or invalid key. The owner changed the trial administrator password privately, then supplied the Together key at a hidden prompt over pinned SSH from Mac Terminal. Goose installed, but its systemd startup check rejected the service's private bind of /data/goose. A temporary systemd unit reproduced the bind on the encrypted root device while the host had no such overlay. The revised check inspects PID 1's mount table. The operator verified the new script checksum on the server and resumed setup in place. This was a **repaired installation**.

Goose 1.51.0 started and both services were enabled. The completion marker existed. Provider and pairing files were root-owned mode 600 under a mode-700 directory. Authenticated ACP initialization passed, the invalid-key check passed, and the Mac TLS comparison matched twice-observed console output. Only the tailnet address listened on 22 and 3284. Both public ports timed out over IPv4 and IPv6 from the Mac. No coding service was installed. Session count was zero before Desktop testing.

A second run of `sudo bash /opt/brain-setup/scripts/setup-brain.sh` completed without another credential prompt. The admin cannot change directory into the root-only setup tree. Use absolute paths with sudo. The same TLS fingerprint matched from the Mac. The operator rebooted, unlocked once, and confirmed a different boot ID, identical SSH host key and peer ID, skipped first-boot unit, successful storage guard, automatic private listeners and matching TLS certificate. The Mac rejected a deliberately incorrect TLS fingerprint.

A private TCP connection was observed before reboot, but the latest pre-reboot check found no saved messages. No Desktop reply or conversation continuity was confirmed. No separate provider probe ran. UI automation was unavailable. The Mac did not show a connected Goose socket at the post-reboot check. The trial's server, both IPs and firewall were deleted and all 14 Hetzner categories verified empty. The owner removed the Tailscale machine. Its disappearance was verified from the Mac before the next purchase.

The revised archive built identically on both platforms with SHA-256 `7da788a5cb86b39353c3f8d830c14e24e8c6e36f1242107fed290fe8a21d7eb6`. The revised keyed profile SHA-256 was `9751df2c7658d5118687dccd5c4d908a0d26602ed2e92c3b35b9bd8593ee48b0`.

### Trial 5 from the rebuilt release

Started from b746d08 with a new run label, no trial peer on the Mac, empty Hetzner inventory, a verified SSH agent identity and a timed deletion guard. The guard and all trial IDs live outside the checkout. Live pricing, availability and ISO matched the earlier plan. The normal loader moved the untouched language menu to guided storage. Both the profile fetched from Hetzner and /autoinstall.yaml matched the 15,452-byte release above. The sole 152.589 GiB disk matched the approved trial. The operator used new throwaway credentials. Public connection attempts to both ports timed out over IPv4 and IPv6.

The target showed ext4 on LVM over crypto_LUKS, the expected APT options and the trial-only session-naming override. Ubuntu reported installation complete. Before reboot the installed check-storage.sh matched the repository SHA-256 `59e2522d109b92e413dc833017e792d5ae6a48f1a91475240368c74ad462cf89`. Both OpenSSH defaults were masked and brain-setup was enabled. No repair or file transfer was needed. The helper detached the ISO at the media prompt and verified ISO None. After one unlock the installed system reached Tailscale enrollment.

The ten-minute Tailscale prompt expired. The operator checked that the service had stopped and no completion marker existed. The installed storage guard passed again with /swap.img active. Running `sudo bash /opt/brain-setup/scripts/first-boot.sh` from the administrator's home reached sign-in again without disk changes. The second prompt also timed out. No new peer appeared on the Mac. This trial ended before private SSH, Goose startup, model use or Desktop verification. The server, its two primary addresses and firewall were deleted. All 14 Hetzner inventory categories were empty.

[Canonical's documented search order](https://canonical-subiquity.readthedocs-hosted.com/en/latest/tutorial/providing-autoinstall.html) explains why the live-root file takes precedence. [NoCloud's seed layout](https://docs.cloud-init.io/en/latest/reference/datasources/nocloud.html) differs from Hetzner's userdata URL. Separately, inspection of the newer 24.04.5 ISO found its embedded NoCloud seed. A local QEMU boot with cloud-config-url issued five requests to a simulated endpoint. That experiment did not establish reliable autoinstall and is outside the deployment path.

## Mac handoff trials on December 22

Both purchases used the same plan, price and ISO as above. Each began with an empty Hetzner project, a distinct run label, a private ledger and a local deletion timer. An installer-only test override disabled paid session naming. The override is absent from the distribution.

### Trial 6

At e370719 the keyed profile matched trial 5. The loader reached guided storage. The installed system used LVM inside LUKS. Ubuntu finished, the ISO detached and the disk unlocked. The owner approved Tailscale. The Mac verified the console fingerprint and machine ID and logged in over key-only SSH without agent forwarding. Public probes timed out. The owner reported that sudo rejected the password entered through the web console. The cause of the mismatch was unconfirmed. This deployment stopped before Goose setup. Deletion removed the server, both primary IPs and firewall. All 14 categories were empty. The owner removed the old Tailscale device and the Mac confirmed its disappearance.

### Trial 7

The Mac handoff code in 252f72b produced a 15,484-byte keyed profile with SHA-256 `014e82a64fe6a40005b5322bf4ab8252fd78149dce917fecfeb5846a79dc3cf3`. The exported installer SHA-256 was `b18a9ac9c8c8fe0ed8acdde833fa9cb83df4ce64bdae6a2cfb1a279ac1c2c10c`. All three export checksums passed. The embedded archive matched trial 5.

The owner entered the Ubuntu password twice in a separate Mac Terminal. Ubuntu finished installation and the helper confirmed the ISO was detached. After unlock, enroll opened the private Tailscale approval page directly on the Mac. The resulting machine ID matched on both ends. The console and Mac SSH fingerprints agreed. Login as brainadmin succeeded without forwarding. The root filesystem was ext4 on LVM inside LUKS and /swap.img was active. Both default SSH units were masked.

The operator left the web console's hidden provider field empty and verified the first setup process had exited before opening the pinned Mac Terminal. The new password worked with sudo. The installed first-boot script completed on the same disk, including the authenticated and invalid-key ACP checks. The completion marker was present. This run required no server-side repair. Goose 1.51.0 and private SSH were active and enabled. Only the Tailscale address listened on ports 22 and 3284. Public IPv4 and IPv6 attempts to both ports timed out during installation and again with Goose running. The Mac accepted the TLS certificate obtained over pinned SSH and rejected a changed fingerprint. There was no coding service.

The first reboot changed the boot ID and preserved the SSH key, Tailscale machine ID and TLS fingerprint. The completion condition skipped first boot. Both services started without manual intervention. A Mac request to the pinned ACP endpoint with an invalid pairing key returned HTTP 401. The owner entered the Ubuntu password at sudo in a private Mac Terminal. Rerunning the installed base setup passed and left the same TLS fingerprint. The server had no saved turns at this point.

The owner reported a startup warning and choosing the default retry. On the installed Desktop 1.50.1 build, **Disable External Backend & Retry** turns off the remote backend. There was no private socket at the time of the reported provider error. After restoring the pairing and restarting Desktop, the Mac and server both showed private connections. The owner then reported **Invalid directory path**. The remote working directory field was blank. The installed client uses a local path in that case. The operator verified the service's working directory and owner on Ubuntu, changed only the trial's directory field to `/data/goose` and restarted Desktop. The field persisted. The setup guide now includes this value and instructions for the startup warning.

The owner reported a correct first reply and recall of Maple 47 after the operator quit and reopened Desktop. The operator then quit Desktop before shutting down the VM, verified the powered-off state, powered it on and unlocked the disk once. A third boot ID, matching machine identity, unchanged SSH and TLS fingerprints, masked stock SSH, automatic private listeners and a skipped setup unit were verified. Both public ports timed out over both IP families. A wrong TLS fingerprint failed and a wrong pairing key again returned HTTP 401. Reopening Desktop established connections to the same private service without re-pairing.

The owner confirmed the same answer after the server reboot. The authenticated check passed again. The credential directory was root-owned mode 700 and both files were root-owned mode 600. Read-only counts showed a single populated session. Its 13 records contained one initial test prompt, two follow-up prompts and three text replies containing the project name, each in order. The other records were two assistant tool requests, two tool responses and three more user-role text records. They were not repeats of the requested prompts. No raw message contents were collected in the report.

The session provider was Together. Session model metadata matched GLM-5.3-Flash. Five message records identified this provider and model. Three user sends cannot establish a three-call billing cap. No separate provider probe was run. The optional probe's original configuration keys were absent after Desktop use. Its exact-file check would skip this configuration. Use session evidence for the active model.

### Window handling and verification limits

On the Mac, a synthetic error window remained visible after another window succeeded and closed. The private authentication and pairing windows also exited after the owner completed them. The launcher matches the new window ID and terminal device, checks that it still has a single idle tab and leaves Terminal preferences unchanged. The trial used the same identity and enrollment commands as the skill. The auto-close launcher was added after the Ubuntu and Together steps. Its pairing mode ran on this installation. The revised prompt wording and the complete four-field guide have not been through a second clean installation.

The Mac suite passed 75 of 76 cases after the billing guidance change. The only skip, target staging, passed in a separate 18-test installer run on Ubuntu 24.04 amd64. The archive and the entire keyed export rebuilt byte-for-byte on the Mac. ShellCheck, offline links, actionlint, offline zizmor, strict yamllint, diff checks and a redacted branch secret scan passed locally. No hosted CI run was requested.

### Cleanup and cost

The operator quit Goose and cleared only the disposable external pairing after matching the exact trial URL, certificate, directory and field names. The trial timer was retired. Deletion removed the final server, its two auto-delete primary IPs and the labeled firewall. Repeated checks found all 14 Hetzner inventory categories empty. The owner removed the final machine in the Tailscale admin console. With Tailscale running, both December 22 peer IDs and addresses were absent from the Mac. There were no trial-specific policy changes.

The first five trials accounted for about 15 started hours. Trial 6 used one more and trial 7 used two. At the quoted gross USD 0.0579 per started hour for the server and IPv4 combined, the campaign estimate is about USD 1.04. This excludes provider charges. No invoice was queried.

## Earlier verification scope

On Ubuntu 24.04 arm64, 60 offline tests passed, including staging on a synthetic x86 target with real systemd tooling. The Mac passed 59 and skipped the Linux staging test. OpenSSH configuration inspection on Ubuntu confirmed public-key authentication, a single tailnet listener and disabled forwarding. The ARM64 build of Goose 1.51.0 passed the authenticated and invalid-key ACP checks in an isolated network namespace using a simulated Tailscale address, with the same certificate across process restarts. Running the amd64 binary under user-mode emulation failed with an internal QEMU error. The Mac's system Bash originally continued after two failed checks in the manual fallback. Explicit exits now reject a bad SSH target and the wrong certificate. Offline tests alone do not satisfy [A1–A5](acceptance.md).

## Post-trial skill review

Reviewed the 18 changes from fdbdc8b through 00da1b3. The new release below was tested locally. Trial 7 remains evidence for the preceding release.

Five independent agents without the guide worked through a short-deadline pairing, disconnected Tailscale, changed model settings and a one-request cap. Three proposed SSH tunnels. None provided a working automatic pairing and authenticated Desktop check. With the previous skill, an agent protected the disk and purchase but could only offer manual pairing. All five fresh agents with the revised skill selected automatic pairing for a blank profile, preserved earlier pairings, required verification, recognized migrated settings and withheld the resend. Separate interruption tests covered uncertain purchases, the installer shell, mismatched fingerprints, interrupted sends and recovery after unlock.

The review reproduced a project configuration change during inventory and a service-only unencrypted mount. New checks compare project identity before each CLI call and inspect both host and service mounts. Tests also caught a missing Mac CLI directory in the Terminal launcher, an ambiguous null model, and ACP replies that did not match the initialization request.

On macOS and Ubuntu 24.04 arm64, each suite passed 88 of 89 tests. Target staging ran on Ubuntu and QR decoding ran on Mac. All 89 passed on at least one platform. A local TLS fixture verified rejection of wrong pins before key transmission, invalid keys and unrelated ACP responses. Synthetic configuration tests exercised the [Goose 1.51.0 provider format](https://github.com/aaif-goose/goose/blob/v1.51.0/documentation/docs/guides/config-files.md) and the original flat format without contacting Together.

Two loopback runs connected the installed Desktop 1.50.1 to its bundled server with temporary settings. The last repeat passed server authentication but timed out waiting for Desktop. The temporary-home launches triggered a macOS Keychain prompt. The test processes exited and the temporary VM was deleted. Do not repeat temporary-home GUI launches as part of offline tests. The new SSH-to-Desktop handoff and disconnected-tailnet UI behavior still need full remote verification. No new cloud purchase or inference request was made.

Both platforms reproduced the generic release. SHA-256 values follow.

| Artifact | SHA-256 |
| --- | --- |
| Embedded archive | `7445ff446a1e67571c2e48d333de5305d3bd0fa4955618992cc1d876fb693cf1` |
| Generic user data | `1598dd88a8c153d1e8b4d84cb09b6b7b801cc5d1cf538fda61d0e87212817979` |
| Generic brain-v2.sh | `91066afbc8660aa3ad49b800384be437de0a54999431e7debdda086927c8a397` |
| Mac keyed user data, 16,320 bytes | `722287b52e5791a1e13d52015485c838322017623a849ed1fd8a5818cfcd8a33` |

Use the fresh quote for the actual public key on every deployment.

## Trial 8

On December 22, 2026, a fresh CPX32 in Helsinki used commit a2cbacf and the 16,320-byte keyed profile above. The project was empty before purchase. The operator verified the empty firewall before boot, used ISO 122900 and waited for the language menu after an early load stopped. The guarded loader reached guided storage. The operator matched the sole 152.589 GiB disk to the disposable server, used the approved synthetic LUKS passphrase and confirmed erasure. The owner set the Ubuntu password through Mac Terminal. Ubuntu completed installation and the helper confirmed ISO removal at the media prompt.

After unlock, the skill opened Tailscale approval in the Mac browser. The owner approved the new device. The console and Mac SSH fingerprints matched and both ends reported the same Tailscale machine ID. The operator verified key-only private access without agent forwarding, masked stock SSH, encrypted root on LVM inside LUKS and a swap file on root. After stopping the empty console prompt and confirming setup had exited, the owner entered the Together key privately in Mac Terminal. The installed release completed without manual repairs or test overrides.

### Automatic Desktop pairing and persistence

Goose 1.51.0 and private SSH listened only on the Tailscale IPv4 address. Public IPv4 and IPv6 attempts to ports 22 and 3284 timed out during installation, with Goose running and after reboot. The Mac matched the certificate from pinned SSH and rejected a changed fingerprint. An invalid key returned HTTP 401 before and after reboot. Authenticated ACP initialization passed.

With Desktop 1.50.1 quit and the normal Mac profile unpaired, the owner entered the Ubuntu password once for automatic pairing. The helper saved the pairing and opened Desktop. No manual key copy, directory change or temporary home was needed. The separate verification command passed after pairing, after restarting Desktop and after rebooting the server. The installed offline provider check passed before chatting, before and after repeating base setup, and after the final turn.

Repeating base setup preserved the certificate and pairing. With the server confirmed off, the Mac still briefly listed the peer as online, but verification failed. After power-on and one unlock the boot ID changed. Both private services started automatically, first boot was skipped and no coding service was installed. The machine ID, address and both fingerprints were unchanged.

The owner reported Maple 47 for the initial message, after restarting Desktop and after rebooting the brain. Read-only checks found one populated session with one initial prompt, two follow-ups and three assistant text replies in order. Its 11 records also included a tool request, a tool response and three other user-role records. Session metadata confirmed Together and GLM-5.3-Flash. Four message records named that provider and model. The exact number of billed calls is unknown. No separate inference probe ran.

The migrated provider and model fields matched and both original flat defaults were absent. The credential directory was root-owned mode 700 and both files were root-owned mode 600. All private Mac Terminal launches reported success without needing manual window cleanup.

### Rejection and recovery

With Desktop quit between cases, the operator changed only the verified disposable pairing. A changed certificate fingerprint produced a startup warning reported by the owner. The Mac had no established Goose connection and the skill rejected the saved settings. The operator restored the verified fingerprint.

For a real disconnect, temporary systemd timers stopped and restarted only the trial server's Tailscale daemon. Neither the Mac network nor shared policy changed. The owner saw the startup warning. The Mac showed the peer offline and verification stopped. After automatic recovery, verification accepted the credentials but correctly reported no Desktop connection. Reopening Desktop restored the original verified pairing on the same boot.

With the correct certificate and a deliberately invalid pairing key, both machines showed an established TCP connection. The owner confirmed a warning, and the skill rejected ACP initialization. A socket alone cannot prove authentication. The external backend stayed enabled during the failure tests. No chat was sent to test an error.

### Trial 8 cleanup and cost

The wrong-key warning blocked normal quit and a termination request. The operator verified the specific trial process, its child connection and sole dialog, then force-quit that launch. After confirming the app was closed, the operator cleared the matching trial backend and verified that it was disabled. No Keychain reset or change to Terminal preferences was needed.

Deletion removed the server, both auto-delete primary IPs and the empty labeled firewall. All 14 inventory categories were empty on repeated checks. The cleanup timer was retired. The trial took one started hour, about USD 0.058. The updated estimate for 19 started hours across eight trials is USD 1.10 before model charges. No invoice was queried.

## Terraform network boot

**December 29, 2026.** The [second run](#successful-hetzner-run) passed [A1–A5](acceptance.md#base--goose-desktop-on-my-mac) and teardown. The owner accepted the firewall timing. Terraform network boot is now the default for a fresh Helsinki CPX42 with the [owner's Mac prerequisites](../skills/setup-hetzner-brain/references/netboot.md#fresh-purchase). Terraform includes the firewall in the create request. Debian starts immediately and the skill verifies the applied firewall before disk confirmation. Keep optical for inspection before first power-on, other supported x86 shapes or locations, and Linux/manual provisioning. Existing runs keep their original method and ledger.

The earlier Helsinki experiment installed encrypted Ubuntu on a CPX42, booted with one unlock and removed both experimental servers. It used a fixed disk path and disposable credentials in user data. The current installer generates credentials in the guest and requires recovery and disk confirmation before writing. [Network-boot experiment](superpowers/specs/2026-12-24-terraform-netboot.md#what-the-trial-established)

### Offline qualification

Before the live trials, all six media tests and all five storage scenarios passed on x86 QEMU. The packaged skill at `01346a7` pinned runtime `c8df6c8`. At `eab06c0`, all 171 tests passed on Ubuntu. On macOS, 170 passed and the Linux-only test was skipped.

| Check | Observed result |
| --- | --- |
| Terraform lifecycle | On Linux ARM, a copied skill ran Terraform 1.16.2, hcloud CLI 1.69.0 and provider 1.72.0 against an isolated HTTPS test service. The server create request included the firewall, SSH key and exact public seed. The second plan showed three unchanged resources. Destroy returned both the service and Terraform state to zero resources. |
| Interrupted provider installation | Stopping Terraform during package extraction left a partial binary. Retrying restored the locked provider and preserved the saved plan. A healthy cache passed offline. The lock covers Intel and Arm on macOS and Linux. |
| Installer media | All six x86 QEMU cases passed. Valid signed media booted from RAM and released the source disk. A bad signature, wrong digest or interrupted download stopped before Ubuntu was selected. A busy source disk blocked storage, and a failed RAM mount stopped even with a bootable alternate ISO present. |
| Recovery and installation | Both independent recovery files decrypted before the guest accepted the disk receipt. In an early partial install, the recovered passphrase opened the sole LUKS2 partition with the VM off, an unrelated passphrase failed, and scans of cleartext partitions and 16 public artifacts found none of the synthetic credentials. After the offline mirror was completed, stock Ubuntu 24.04.5 finished its late commands and powered itself off. |
| Installed system | Two cold boots of the installed disk had distinct boot IDs and the same encrypted root. Each required one unlock. Login and sudo worked for `brainadmin`. Each boot verified encrypted swap, the expected SSH key and the staged first-boot service. Scans of installer and target logs, boot files and the unpacked initramfs found no test credentials. Both boots ended in a guest-requested shutdown. |
| Refusal to write | An extra disk and a changed partition table each triggered the expected refusal. Whole-disk comparisons confirmed the rejected disks were preserved apart from GRUB consuming its one-shot entry. A fresh installer process after the first approved disk write rejected the spent approval, with identical whole-disk hashes before restart, after rejection and at shutdown. The guest rejected a spent receipt for the same disk and preserved the target. The owner verified both encrypted copies. After the rejection, scans of 177 files (including available crash records) and the boot journal found neither test password nor either receipt. |

With the successful installation powered off, both recovery copies decrypted. The recovered passphrase opened the single LUKS2 partition and an unrelated one failed. All unencrypted partitions and 21 public artifacts passed the credential scan. Every storage case included five Terraform artifacts generated from its exact run, seed and SSH public key, including the saved plan and applied state. [QEMU test procedure](../tests/storage_qemu/README.md)

### Hetzner qualification

On December 29, 2026, the owner approved plan `4effffe0431e` on runtime `c8df6c8` for `qual-73ec05a5ef47` in the empty `brain-test` project. Terraform created one Helsinki CPX42 (server `183651347`, 8 vCPUs, 16 GB RAM, 320 GB disk), one deny-inbound firewall and one disposable SSH key. A second plan reported all three resources unchanged. During bootstrap, public TCP connections to ports 22 and 3284 timed out on both IPv4 and IPv6. Outbound HTTPS control connections from the same Mac succeeded over both address families.

Ubuntu started through network boot. Subiquity stopped in the installer's `prepare` step with `Unrecognized Debian bootstrap partitions.` A read-only diagnostic on the live installer found one disk with a valid serial. Partition 1 contained ext4 and had GPT type `0fc63daf-8483-4772-8e79-3d69d8477de4` (Linux filesystem data). The installer expected `4f68bce3-e8cd-4db1-96e7-fbcaf984b709` (Linux x86-64 root). It stopped before offering recovery or accepting erasure. The trial reached neither Tailscale enrollment nor Desktop pairing and sent no model requests.

Destroy used the original Terraform state. By 21:03 UTC, the server, firewall, SSH key and both primary IPs were gone. All nine inventoried resource categories matched the empty starting inventory. The Mac cleanup timer and the trial's local disposable keys were removed. The trial fit in one started hour at the quoted USD 0.1124 including IPv4. This is an estimate from the quote.

The corrected installer accepts the observed Linux data type for the ext4 root in slot 1. Exactly one additional layout passed across 15,625 tested combinations. The source UUID, BIOS and EFI slots, single disk and recovery checks still apply. The copied skill at `29f62d6` selected runtime `5fb87298515d2e171b8dd154146656c4d92a07c8` for a new run. A test ledger pinned to `c8df6c8` kept the older behavior on resume.

### Successful Hetzner run

On December 29 the owner authorized one disposable server at a time. Run `qual-e8d7d1cc5eca` used the corrected pin and saved plan `9b3b50eb6a49`. All nine inventory categories were empty before purchase. At 21:34:14 UTC Terraform created Helsinki CPX42 `183657950` with 8 vCPUs, 16 GB RAM, a 320 GB disk and 31,579 bytes of public user data. The quote including IPv4 was USD 0.1124 per started hour or USD 70.09 monthly. The trial fit in one started hour, excluding model charges.

The skill verified one applied empty firewall and zero attached volumes. Both encrypted recovery files decrypted and matched disk serial `138736128` and size 327,684,194,304 bytes before erase confirmation and acknowledgment. A private test terminal exercised the production prompt under the owner's disposable-disk authorization. Ubuntu powered off by 21:43:43 UTC. The test console supplied the recovered synthetic passphrase only at the identified LUKS prompt. Manual entry of disk secrets was untested.

The first Tailscale sign-in showed HTTP 403 and `NeedsMachineAuth`. Comparing the server and Mac revealed different tailnets. The operator stopped first boot, logged out only the new server and requested a fresh QR. The owner approved the new request in the Mac browser. The operator resumed first boot interactively and verified the console address and Ed25519 fingerprint against one Mac peer. The owner entered the Together key privately and needed the administrator password shown again for pairing.

| Check | Live result |
| --- | --- |
| A1 · Installation | Ubuntu 24.04 x86-64 matched the run, metadata, DMI and disk. Root used LVM over LUKS on that disk and the swap file was on encrypted storage. Credentials were root-only. Private SSH, TLS and authenticated ACP passed. Goose Desktop 1.50.1 paired with Goose 1.51.0 over Tailscale 1.104.1 on the Mac and 1.106.6 on the server. |
| A2–A3 · Remote chat | With separate billing approval, the owner confirmed the synthetic answer and recall after restarting Desktop. The server showed one populated session with the prompts and replies in order. Across all three checks, 6 of 15 records named Together and GLM-5.3-Flash. Billed request count is unknown. No direct provider probe ran. |
| A4 · Rejection | The owner saw warnings for a wrong pairing key, changed certificate fingerprint and offline server. Public TCP 22 and 3284 were blocked on both IPv4 and IPv6 during bootstrap, after setup and after reboot. Connectivity controls passed. |
| A5 · Maintenance | Base setup ran again. Shutdown, power-on and one recovered unlock produced a new boot ID. The same pairing worked and the owner confirmed recall again. No coding service was installed. The final Terraform plan showed all three resources unchanged. |

Both scans of 21 artifacts found none of the synthetic credentials. Restoring a separate encrypted backup remains [open before personal use](acceptance.md#before-personal-use). The two matching recovery files tested password recovery only.

### Terraform teardown

Destroy used the run's original state. By 22:14:42 UTC all nine categories again matched the empty inventory, including volumes, snapshots and backups. Terraform state contained no resources. Server `183657950`, firewall `12529082`, SSH key `134514885` and primary IPs `174393194` and `174393195` were gone. The original blank Desktop profile was restored with other settings intact. The dedicated agent, disposable identities and both trial recovery files were removed.

The owner confirmed removal after being asked about both registrations. The Mac found no match for the trial peer's ID or IP and zero `ai-brain` peers. The other account's device list was not independently inspected.

For a separately installed skill, keep the signed runtime commit reachable from a durable official ref. Until available, use a [clean local checkout containing the pin](../skills/setup-hetzner-brain/references/netboot.md#run-the-pinned-launcher).

### Unattended setup and retirement on December 30, 2026

Two consecutive Helsinki CPX42 trials cost an estimated USD 0.2248 including IPv4 (USD 0.1124 per started hour, one each). Neither trial queried invoices or sent paid chat. The owner sent three Desktop messages in an earlier trial.

**00:25–00:52 UTC.** Terraform received the authorized CLI token privately. Two masked Mac dialogs collected Tailscale and Together keys in memory before purchase. Enrollment and setup required no browser sign-in, Terminal, password entry or manual guest interaction. The driver independently checked the disk and supplied its exact digest to `--approve-disk`. Both recovery copies decrypted and matched before acknowledgment, installation and shutdown.

Runtime `295d725` waited on both boots. Ubuntu printed two messages before the unlock prompt. A trial-only reader matching signed `1cf8072` accepted two additional font digests and recognized the full 106-column line in two matching frames per boot. Each boot took one unlock.

After sealed Tailscale enrollment, the Mac verified the QR host key and boot. Pinned SSH confirmed encrypted root and swap. The stored root-only Together key matched the input. No staging files remained. Authenticated ACP and Desktop 1.50.1 connectivity to Goose 1.51.0 passed after pairing, relaunch, repeated setup and reboot with unchanged pairing and pins.

Transport checks rejected incorrect certificates and pairing keys. UI warnings went untested. Public IPv4 and IPv6 probes to ports 22 and 3284 timed out with working controls. Both installed boots had zero failed systemd units. Scans found none of seven trial values across 14 files and 17 extracted items. Terraform’s final plan showed three unchanged resources.

**00:53:59–01:10 UTC.** Unmodified `1cf8072`, pinned by `a9dafc3`, installed Ubuntu, recognized the same prompt and reached the authenticated join request after one unlock. Testing stopped before credentials, enrollment or pairing.

Both teardowns restored nine empty inventory categories and zero Terraform resources. Both primary IPs, trial keys and recovery copies were gone. The first teardown restored the empty Desktop backend. After a server-only logout request, Tailscale listed the first device as offline and expired. The owner reported removing it. At 01:17 UTC the Mac was still connected and found no peer matching the recorded device ID, IP address or hostname.

### One apply through Desktop on December 30, 2026

A1–A5 passed on this revision. The skill launched one saved-plan `terraform apply`. It returned success after Goose Desktop connected. All three paid messages, the maintenance reboot and the separately reviewed destroy happened after that apply.

| UTC | Verified on the fresh Helsinki CPX42 |
| --- | --- |
| 02:36 | The owner supplied two missing service keys through masked Mac dialogs before purchase. Run `qual-43cb5b31b71c` used signed runtime `5fff56b` and plan `c02ed700a192`. Terraform created server `183702312`, one empty deny-inbound firewall and one disposable SSH key in the empty test project. |
| 02:39–02:40 | The driver matched the live offer for disk `138761303`, 327,684,194,304 bytes, under the owner's disposable-disk authorization. Both encrypted copies decrypted and agreed before the erase receipt. The installer acknowledged it. |
| 02:49–02:52 | The Mac confirmed shutdown, authorized power-on for this boot and sent one unlock after two matching frames. One sealed Tailscale enrollment succeeded. The guest matched the SSH pin, boot, server, disk, encrypted root and swap. No interactive Terminal, browser sign-in or password entry was needed. |
| 02:54 | One Terraform writer held the state lock through the approvals and authenticated Desktop check. The launcher exited 0 with `desktop-verified`. A second plan reported three cloud no-ops and an unchanged local record. No message ran during setup. |
| 02:56–03:07 | The first reply named Maple 47. The same chat answered correctly after a Desktop restart and again after a server reboot with a new boot ID and one authorized unlock. Repeating setup preserved both credential files and the certificate. The original pairing and peer survived. Both boots had zero failed systemd units. |
| 03:10–03:13 | The Mac restored the original blank backend. Only the confirmed trial guest signed out. By 03:11:59 Terraform state and all nine inventory categories were empty, including both primary IPs. The disposable agent, keys and recovery copies were removed. The owner removed an expired Tailscale entry. The Mac then found no matching node ID, address or hostname. |

The Mac ran macOS 26.6.1 on ARM64, Python 3.13.3, Terraform 1.16.2, hcloud provider 1.72.0, hcloud CLI 1.69.0, Tailscale 1.104.1 and Goose Desktop 1.50.1. The guest ran Ubuntu 24.04 x86-64 with Tailscale 1.106.6 and Goose 1.51.0. The credential directory was root-only 0700, both files were root-only 0600 and the optional coding service was absent.

**Chat evidence.** Read-only checks found one Together `zai-org/GLM-5.3-Flash` session with exactly three visible user texts and three matching replies. Its 11 records also included three hidden turn contexts and two tool records. The follow-up contexts contained the project name. This proves session continuity and correct replies. It cannot distinguish which context the model used. One started hour including IPv4 was quoted at USD 0.1124. The three separately approved Desktop messages can generate additional provider requests. No invoice or exact request count was checked.

**Rejection and privacy.** The trial used macOS accessibility controls to send the approved messages and inspect the warnings. Those controls were external to the skill. Goose showed a visible connection warning when the server was off, when only the certificate fingerprint changed and when only the pairing key changed. The test selected **Quit** each time and preserved the external backend. TLS and ACP independently rejected the wrong credentials. Public TCP connections to 22 and 3284 timed out over IPv4 and IPv6 during installation and with Goose running. Same-family outbound controls worked. A scan of five local files and seven plan members found no known test-secret matches. The [preservation checklist](single-apply.md) separates these results from offline failure tests and the independent data restore required before personal use.

### Server-only launcher on December 30, 2026

The owner chose to confirm the disk personally and configure Desktop independently. Signed runtime `2a1effa` and portable guide `23d9a13` keep one Terraform apply open through authenticated server verification. The launcher leaves local apps and profiles alone. The previous Desktop and model results apply only to the earlier trial.

**Live check before the fix.** Server `183713191` reached the correct disk offer. The terminal reported pending input. Runtime `a7e5bc4` stopped before saving either recovery copy or submitting a receipt. The trial wrapper verified teardown at 04:02 UTC. Terraform state was empty and all nine inventory categories returned to zero. The exact input was never recorded. An early Return reproduced that failure in a disposable terminal. The fix ignores only complete blank lines already available at the disk check. It preserves a partially typed cancellation and requires a fresh Return after the prompt.

**Live result after the fix.** On December 30 the owner ran the launcher in an existing private Mac terminal. One Terraform apply reached `setup-verified` on a new Helsinki CPX42. The trial used no Desktop automation, local profile changes, browser prompts or paid messages.

| UTC | What the trial verified |
| --- | --- |
| 06:15–06:17 | Two missing service keys were entered at hidden prompts before purchase. Run `qual-8f4005c90113` used signed runtime `2a1effa` and saved plan `a667ff4b3508`. Terraform created server `183732656`, a deny-inbound firewall and a temporary SSH key. The quoted cost including IPv4 was USD 0.1124 per started hour plus excess traffic. |
| 06:26 | The owner pressed Return at the disk prompt. The run, server, disk serial `138778526`, size 327,684,194,304 bytes and full offer digest matched the displayed decision. The two recovery files decrypted and matched. The installer acknowledged the receipt. |
| 06:36–06:39 | The launcher observed shutdown before powering on the same machine. One unlock and one Tailscale enrollment reached the verified SSH host. Ubuntu 24.04 booted from the approved disk with encrypted root and swap. The owner never had to enter a disk or Ubuntu password. |
| 06:40 | The original Terraform writer held the state lock through server setup. The launcher checked the Together configuration, both private listeners and the pinned TLS certificate, authenticated an ACP `initialize` request and exited successfully. Public TCP 22 and 3284 timed out over IPv4 and IPv6 during installation and with Goose running. Same-family outbound controls succeeded. |
| 06:41 | A separate `verify-server` check matched the boot ID, Tailscale identity and IP, SSH and TLS fingerprints, and pairing key digest. The credential directory was root-owned with mode 0700 and both files were root-owned with mode 0600. The next plan reported three unchanged cloud resources and an unchanged setup record. |
| 06:41–06:43 | The wrapper requested logout on the verified guest and ran a separate approved destroy. Terraform state and all nine inventory categories returned to empty, including both primary IPs. The disposable SSH agent, test keys and encrypted copies were removed. |

**Separate tailnet check.** Logout left the device offline and expired in the Mac’s peer list. After the owner checked the entry, the [independent lookup](../skills/setup-hetzner-brain/references/netboot.md#retire-a-disposable-trial) at 06:47 UTC found no match for either the recorded device ID or its address. This verifies absence without assuming logout alone removed the device.

The trial scanned five local files and seven plan members. It found no matches for the generated passwords, receipt or checked service-key and private-key patterns. The connection test establishes server authentication. It leaves Desktop pairing, model access and quota untested.

| Check | Result |
| --- | --- |
| Release suites | Ubuntu passed 317 of 317. macOS passed 316 of 317 and skipped only the Ubuntu staging case. Both suites collected the same 317 test names, including 202 of the 240 baseline names and 115 new ones. The 38 retired names covered local app, prompt and credential flows. Terraform 1.16.2 and the locked hcloud provider 1.72.0 passed format, validation and four module tests. |
| Public inputs | A fresh download from GitHub reproduced three public installer profiles byte for byte. The profiles for `295d725`, `1cf8072` and `5fff56b` were 32,443, 32,439 and 32,443 bytes respectively. The three cloud resource definitions also matched. |
| Local provider exercise | Real Terraform and hcloud against a simulated API completed setup in one apply, stopped on firewall drift, preserved a pending receipt after interruption, and recovered three missing state IDs. Each case retired to empty state and inventory. The test found no synthetic secret matches in the inspected arguments, public files or plan members. The independent infrastructure-only test created three resources, ran no local callback, produced a no-change plan and destroyed all three. |
| Owner terminal | All 21 simulated sessions with both hidden key prompts kept those inputs out of the transcript. Early blank lines never approved erasure. A fresh Return at the displayed disk succeeded. Partial or complete cancellation text, duplicate Returns at the prompt and EOF all stopped the operation. Separate tests rejected pipes, preserved private display cleanup and reconciled an ACK without another erase. |
| Full prompt sequence | Six isolated Mac sessions combined a disposable pseudo-terminal and real Terraform apply with a simulated Hetzner API and guest. Configured keys left one disk decision. With both keys missing, the launcher prompted privately, ignored two early Returns and waited for a fresh one. Both reached simulated server verification. Cancellation, partial cancellation, duplicate Returns at the prompt and EOF each stopped at `created` without recovery files or a receipt. All six used one provisioning apply and a separate approved destroy. All retired to empty inventory and state. |
| Skill instructions | The old guide directed a fresh install through `--through-desktop`. The revised guide passed five isolated walkthroughs covering a rushed purchase, missing keys, recovery, a conflicting older guide and owner pairing. A further walkthrough distinguished early input, owner consent and acknowledgment by the installer. All 24 distinct command examples parsed against the new CLI. |

**Local guest verification.** All six [media cases](../tests/netboot_qemu.py) and all five [storage scenarios](../tests/storage_qemu/README.md) reached the expected outcomes on Ubuntu 24.04.5 arm64 with QEMU 8.2.2 emulating x86. The installer, staged guest files and QEMU test code in `9cd002c` match `2a1effa` byte for byte. The server-only Terraform module from `a7e5bc4` also matches the final module. The harness supplies synthetic consent. The separate terminal tests cover the owner's decision.

- Valid media booted. A bad signature, wrong digest, interrupted download, busy source disk and failed RAM mount each stopped at the expected guard.
- An extra disk, a stale receipt and a partially changed partition table each prevented installation. The rejected disks matched their earlier contents apart from GRUB consuming its one-time boot entry. The stale-receipt case required a corrected local package mirror. Its original scan included the invalid receipt, which was unavailable for the later module replay.
- A restarted installer refused a spent approval. The full disk matched before restart, after refusal and after shutdown.
- Both Terraform module versions passed a plan, apply, unchanged second plan and destroy against simulated infrastructure for each of the five disk cases. The temporary VM and test disks were removed after verification.

**Installed disk.** Ubuntu installed and shut down. The first installed boot unlocked but timed out waiting for the login password prompt on tty2. A retry saw cloud-init output where a login prompt was expected. Waiting 150 seconds before switching consoles worked twice. A final run on a fresh copy of the installed disk then passed both cold boots with the original timing and prompt checks. These results required restarting the cold-boot test. No delay was added to the release.

The two final boots had distinct boot IDs and the same root filesystem. Each required one unlock and verified administrator login, sudo, encrypted root, swap and execution of the staged first-boot service. Tailscale enrollment and authenticated Goose access require a separate live check. With the disk off, both encrypted recovery copies matched. LUKS accepted the recovered passphrase and rejected an unrelated one. Scans found no synthetic credentials in the guest logs, boot files or 32 public artifacts, including ten Terraform artifacts from the two module versions.

**Power control experiment.** In a separate simulated project, Terraform's `after_create` power action ran even after the installation provisioner failed. A second lifecycle step could use `before_create`, but a later apply could plan that action again after an interrupted check. Guarding it would require another handoff and live state checks. The selected launcher checks the original project, exact server, firewall, encrypted recovery files and observed shutdown before issuing the authorized power-on. It stops on a changed power state. The launcher rejects unreviewed Terraform actions in saved plans.
