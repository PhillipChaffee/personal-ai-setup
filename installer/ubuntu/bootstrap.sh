#!/bin/bash
set -euo pipefail
umask 077
assets=/run/brain-netboot
state=/var/lib/brain-netboot

system_disk() {
    local part=$1 disk
    [[ $(lsblk -ndo TYPE "$part") == part ]] || return 1
    disk=/dev/$(lsblk -ndo PKNAME "$part")
    [[ -b $disk && $(lsblk -ndo TYPE "$disk") == disk ]] || return 1
    printf '%s\n' "$disk"
}

if [[ ${1:-} == source-released ]]; then
    run=$2
    uuid=$(sed -n 's/.* brain.source=\([a-f0-9-]*\).*/\1/p' /proc/cmdline)
    [[ $uuid =~ ^[a-f0-9-]{36}$ ]]
    part=$(readlink -e "/dev/disk/by-uuid/$uuid")
    disk=$(system_disk "$part")
    [[ $(findmnt -nro FSTYPE -M /run/brain-media) == tmpfs ]]
    loop=$(findmnt -nro SOURCE -M /cdrom)
    [[ $loop == /dev/loop* && $(losetup -lnO BACK-FILE "$loop") == /run/brain-media/ubuntu.iso ]]
    [[ $(losetup -lnO BACK-MAJ:MIN "$loop" | tr -d ' ') == "$(findmnt -nro MAJ:MIN -M /run/brain-media)" ]]
    point=$(mktemp -d /run/brain-source.XXXXXX)
    # shellcheck source=/dev/null
    . "$assets/ram-iso.sh"
    mount_brain_source "$part" "$point"
    echo "BRAIN-NETBOOT installer source block ro=$(blockdev --getro "$part")" >/dev/console
    [[ $(cat "$point$state/run-id") == "$run" ]]
    cmp "$point$state/instance-id" /var/lib/cloud/data/instance-id
    cmp "$point$state/recipient" "$assets/recipient"
    if ! python3 "$assets/installer.py" layout-marker "$disk" | cmp -s - "$point$state/disk-layout"; then
        echo 'Unrecognized Debian bootstrap partitions.' >&2
        exit 1
    fi
    saved=$(grub-editenv "$point/boot/grub/grubenv" list)
    if grep -q '^next_entry=.' <<< "$saved"; then exit 1; fi
    release_brain_source
    rmdir "$point"
    # The kernel refuses exclusive opens of the whole disk if any child is in use,
    # including a filesystem kept alive by a loop after a lazy unmount.
    python3 -c 'import os,sys; os.close(os.open(sys.argv[1], os.O_RDONLY | os.O_EXCL))' "$disk"
    echo 'BRAIN-NETBOOT source released' >/dev/console
    exit
fi

# shellcheck source=/dev/null
. /etc/os-release
[[ ${ID:-} == debian && ${VERSION_CODENAME:-} == trixie ]] || exit 0
[[ $EUID == 0 && $(dpkg --print-architecture) == amd64 ]]
[[ $1 == stage ]]
run=$2
[[ $run =~ ^[a-z0-9][a-z0-9-]{0,47}$ ]]
# shellcheck source=/dev/null
. "$assets/release"
: "${bytes:?}" "${signer:?}" "${digest:?}" "${base_url:?}" "${filename:?}"
[[ $(findmnt -nro FSTYPE -M /) == ext4 ]]
uuid=$(findmnt -nro UUID -M /)
[[ $uuid =~ ^[a-f0-9-]{36}$ && -b /dev/disk/by-uuid/$uuid ]]
disk=$(system_disk "/dev/disk/by-uuid/$uuid")
[[ $(findmnt -nro TARGET -T /boot/grub) == / ]]
(( $(awk '/^MemAvailable:/ {print $2}' /proc/meminfo) * 1024 >= bytes + 3221225472 ))
(( $(df -B1 --output=avail /var/lib | tail -1) >= bytes + 536870912 ))
# An interrupted or consumed attempt requires inspection; cloud-init never rearms it.
mkdir -m 0700 "$state"
cd "$state"
printf '%s\n' "$run" > run-id
cp /var/lib/cloud/data/instance-id instance-id
cp "$assets/recipient" recipient
python3 "$assets/installer.py" layout-marker "$disk" > disk-layout
[[ -s instance-id ]]
download() {
    curl -q -fSs --proto '=https' --proto-redir '=https' --location \
        --connect-timeout 15 --max-time 1800 --output "$2" "$base_url/$1"
}
download SHA256SUMS SHA256SUMS
download SHA256SUMS.gpg SHA256SUMS.gpg
verified_by=$(sqv --keyring="$assets/ubuntu-cdimage-2012.gpg" --signature-file=SHA256SUMS.gpg SHA256SUMS)
[[ $verified_by == "$signer" ]]
grep -Fxq "$digest *$filename" SHA256SUMS
download "$filename" ubuntu.partial
printf '%s  %s\n' "$digest" ubuntu.partial | sha256sum --strict --check -
[[ $(stat -c %s ubuntu.partial) == "$bytes" ]]
mv ubuntu.partial ubuntu.iso
mkdir iso initrd-overlay
mount -o loop,ro,nodev,nosuid,noexec ubuntu.iso iso
trap 'umount iso' EXIT
install -m 0600 iso/casper/vmlinuz vmlinuz
install -m 0600 iso/casper/initrd initrd
umount iso
trap - EXIT
mkdir -p initrd-overlay/scripts/casper-premount initrd-overlay/conf
install -m 0755 "$assets/ram-iso.sh" initrd-overlay/scripts/brain-media
cat > initrd-overlay/scripts/casper-premount/ORDER <<'ORDER'
. /scripts/brain-media
/bin/sh /scripts/brain-media --copy || stop_brain_media
select_brain_media || stop_brain_media
ORDER
printf 'uuid=%s\nrun=%s\nbytes=%s\ndigest=%s\n' "$uuid" "$run" "$bytes" "$digest" > initrd-overlay/conf/brain-source
(cd initrd-overlay && find . -mindepth 1 -print0 | cpio --null -o -H newc --quiet) > brain.cpio
entry=brain-netboot-$run
cat > /etc/grub.d/41_brain_netboot <<EOF
#!/bin/sh
cat <<'ENTRY'
if [ "\$boot_once" = true -a "\$default" = '$entry' ]; then
menuentry 'Verified Ubuntu installer' --id '$entry' {
    search --no-floppy --fs-uuid --set=root $uuid
    linux $state/vmlinuz boot=casper toram ip=dhcp ci.ds=Hetzner autoinstall subiquity-storage-version=2 subiquity.autoinstallpath=$assets/restart-stop.yaml nopersistent noprompt panic=0 brain.source=$uuid
    initrd $state/initrd $state/brain.cpio
}
fi
ENTRY
EOF
chmod 0755 /etc/grub.d/41_brain_netboot
update-grub
grub-script-check /boot/grub/grub.cfg
grep -Fq "menuentry 'Verified Ubuntu installer' --id '$entry'" /boot/grub/grub.cfg
saved=$(grub-editenv - list)
if grep -q '^next_entry=.' <<< "$saved"; then exit 1; fi
sync
grub-reboot "$entry"
grub-editenv - list | grep -Fxq "next_entry=$entry"
sync
echo 'BRAIN-NETBOOT selected verified media' >/dev/console
systemctl reboot
