# Encrypted netboot QEMU tests

Run one case at a time in an isolated Linux container. SeaBIOS boots the stock Debian image, follows its saved GRUB entry into the verified Ubuntu live image, and runs the production SSH-enabled profile. Each test creates a new 12 GiB disk, age identity, SSH fixture, server identity and installer session. Allow 10 GiB of RAM and 45 GiB of free disk space. TCG supports x86 emulation on an Arm host.

Prepare these read-only inputs before starting the guest.

- Put the [Debian 13 amd64 genericcloud image](https://cloud.debian.org/images/cloud/trixie/latest/) named `debian-13-genericcloud-amd64.qcow2` in the media directory. Verify its SHA512 checksum against the Debian cloud manifest.
- Add the Ubuntu Server amd64 ISO named in `installer/ubuntu/release.json`, `SHA256SUMS` and `SHA256SUMS.gpg` from the [pinned Ubuntu release](https://releases.ubuntu.com/24.04/). Debian verifies the signed manifest, pinned signer, ISO length and digest in the guest.
- Provide a signed Ubuntu apt snapshot with `dists/` and `pool/` at its root. Include noble, noble-updates, noble-security and noble-backports for amd64 with the release's enabled components. A full [Ubuntu archive mirror](https://launchpad.net/ubuntu/+archivemirrors) or debmirror snapshot works. A smaller mirror must retain signed InRelease files, authenticated indexes including by-hash paths and every selected package for the live recovery tools, kernel, BIOS GRUB, cryptsetup-initramfs, LVM and SSH-enabled target. Use signed metadata valid on the guest clock.
- The adjacent Dockerfile installs the host tools. The metadata service, owner process and QEMU run in an isolated container. The guest has no mount of the owner directory. During the live boot, the fixture points systemd-resolved at the private gateway. It checks the HTTP origins and signed manifest endpoints selected by apt, then routes apt through the same gateway. Apt verifies archive signatures and package digests during installation.

## Boot media

On an isolated Linux runner with Python 3, QEMU for x86, qemu-img and xorriso, set `NETBOOT_MEDIA` to the verified image directory and `NETBOOT_RESULTS` to an empty private directory. Run `bash tests/netboot-qemu.sh CASE` for each of `valid-media`, `source-disk-busy`, `ram-mount-failure`, `wrong-digest`, `bad-signature` and `interrupted-download`. These checks use a fresh disk overlay and need no apt mirror.

## Encrypted storage

From the repository root, set the two input paths and create a private output directory.

```sh
export NETBOOT_MEDIA=/absolute/path/to/verified-images
export NETBOOT_APT_MIRROR=/absolute/path/to/ubuntu-archive
export NETBOOT_RESULTS="$(mktemp -d)"
printf 'nameserver 127.0.0.1\n' >"$NETBOOT_RESULTS/resolv.conf"
docker build -t brain-storage-qa -f tests/storage_qemu/Dockerfile tests/storage_qemu
set -e
for mode in encrypted-root extra-disk stale-receipt interrupted-install same-live-restart; do
    docker run --rm --network none --read-only --cap-drop ALL --cap-add NET_BIND_SERVICE \
        --security-opt no-new-privileges --tmpfs /tmp --shm-size 128m \
        --mount "type=bind,source=$PWD,target=/repo,readonly" \
        --mount "type=bind,source=$NETBOOT_MEDIA,target=/media,readonly" \
        --mount "type=bind,source=$NETBOOT_APT_MIRROR,target=/mirror,readonly" \
        --mount "type=bind,source=$NETBOOT_RESULTS,target=/results" \
        --mount "type=bind,source=$NETBOOT_RESULTS/resolv.conf,target=/etc/resolv.conf,readonly" \
        -e NETBOOT_MEDIA=/media -e NETBOOT_APT_MIRROR=/mirror -e NETBOOT_RESULTS=/results \
        -w /repo brain-storage-qa bash tests/netboot-qemu.sh "$mode"
done
```

For a single test, use its case name in place of `"$mode"`. To include synthetic Terraform plans, plan JSON and state from the provisioning test, mount their dedicated directory read-only and set `NETBOOT_PUBLIC_ARTIFACTS` to its container path. Every case scans the seed, exported base, metadata, console logs and each supplied artifact for its synthetic private owner key. Cases that reach the recovery offer also scan for all issued test credentials. When supplied, inputs.json must match this case’s run ID, complete seed and SSH key type and bytes. A run without those additional files covers the netboot artifacts only.

The encrypted-root case verifies the QEMU name, target image, serial and capacity, then uses the production QR reader, age decryption, two independent mode-0600 copies, consent callback and receipt acknowledgment. QMP monitors the guest before firmware runs and distinguishes the Debian reset from the installer and installed-system poweroffs. It removes vendor instrumentation before two cold starts of the same disk. The owner recognizes the installed prompt, sends the unlock password once, logs in on tty2 as brainadmin and authenticates sudo. A private virtio port carries the postboot checker in memory. It checks the encrypted root chain, active swap through the staged storage script, first-boot unit enablement and execution, and distinct kernel boot IDs. It scans installer and target logs, cloud-init state, shadow backups, boot partitions and unpacked initramfs. With the VM stopped it verifies the LUKS credential and an independent incorrect credential.

Each negative requires the precise guest rejection and the Subiquity early-command failure event. The stopped-disk check reads the Debian marker and sentinel and compares every byte of the logical disk except the GRUB environment file that consumes its one-shot selection. Extra-disk adds a separately partitioned disk with a random sentinel and verifies its full contents. Stale-receipt submits a challenge from a separate production Session with the same public binding after verifying both current recovery copies. A bounded private channel checks live Subiquity and cloud-init logs, the journal and crash records against both receipts and the actual synthetic credentials. The guest returns a count and result. Interrupted-install commits a non-EFI GPT type for partition 15 on an independent copy, leaving the BIOS and original root bootable so the real live guard must reject the partially repartitioned target. This deterministic fixture models the first persistent GPT change of an interrupted repartition.

Same-live-restart stops the original Subiquity process after it publishes the approved profile and the Debian source identity is consumed. A second invocation must load the production stop profile and fail validation before another storage action. The oracle compares full logical disk hashes before the restart, after the rejection, and after the VM stops.

Retain the private results directory while inspecting the overlays. It contains synthetic encrypted backups and their synthetic owner identity. Installed login, sudo and LUKS interactions use the guest display and a private test port.
