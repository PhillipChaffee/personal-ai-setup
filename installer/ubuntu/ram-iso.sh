#!/bin/sh
# Casper 1.498 sources these functions in mountroot's shell. A failed child
# must never return control to stock media discovery.
stop_brain_media() {
    echo 'BRAIN-NETBOOT stopped before media handoff' >/dev/console
    poweroff -f || true
    while :; do sleep 10; done
}

release_brain_source() {
    observed=1
    # A signal can arrive after mount(8) returns but before the shell records
    # success. Inspect the actual mount table before restoring write access.
    if [ "$brain_mounted" = yes ] || grep -Fq " $brain_point " /proc/self/mounts; then
        observed=$(blockdev --getro "$brain_partition") || observed=unknown
        umount "$brain_point" || return 1
        brain_mounted=no
    elif [ "$?" -gt 1 ]; then
        return 1
    fi
    if [ "$brain_changed" = yes ]; then
        blockdev --setrw "$brain_partition" || return 1
    fi
    trap - EXIT HUP INT TERM
    [ "$observed" = 1 ] && [ "$(blockdev --getro "$brain_partition")" = "$brain_initial_ro" ]
}

mount_brain_source() {
    brain_partition=$1
    brain_point=$2
    brain_mounted=no
    brain_changed=no
    brain_initial_ro=$(blockdev --getro "$brain_partition") || return 1
    case "$brain_initial_ro" in 0|1) ;; *) return 1 ;; esac
    trap release_brain_source EXIT
    trap 'exit 1' HUP INT TERM
    if [ "$brain_initial_ro" = 0 ]; then
        brain_changed=yes
        blockdev --setro "$brain_partition" || return 1
    fi
    [ "$(blockdev --getro "$brain_partition")" = 1 ] || return 1
    mount -t ext4 -o ro,noload,nodev,nosuid,noexec "$brain_partition" "$brain_point" || return 1
    brain_mounted=yes
    [ "$(blockdev --getro "$brain_partition")" = 1 ]
}

# Casper calls the three replacement functions after this function returns.
# shellcheck disable=SC2329
select_brain_media() {
    unset NETBOOT URL TORAM TODISK live_dest PERSISTENT
    export LIVEMEDIA=/run/brain-media/ubuntu.iso LIVEMEDIA_OFFSET=0 NOPERSISTENT=Yes
    selected_brain_mount=
    # mountroot consults these functions after premount. It may use only the
    # completed mount below; stock local scanning and URL prompts are excluded.
    find_livefs() { [ -n "$selected_brain_mount" ] && echo "$selected_brain_mount"; }
    do_netmount() { return 1; }
    do_interactive_netmount() { return 1; }
    mounted=$(check_dev null "$LIVEMEDIA" skip_uuid_check) || return 1
    [ "$mounted" = /cdrom ] || return 1
    selected_brain_mount=$mounted
}

if [ "${1:-}" = --copy ]; then
    set -eu
    # shellcheck source=/dev/null
    . /conf/brain-source
    : "${bytes:?}" "${uuid:?}" "${run:?}" "${digest:?}"
    [ "$(( $(awk '/^MemAvailable:/ {print $2}' /proc/meminfo) * 1024 ))" -ge "$((bytes + 3221225472))" ]
    udevadm settle
    part=/dev/disk/by-uuid/$uuid
    for _ in 1 2 3 4 5; do
        [ ! -b "$part" ] || break
        sleep 1
    done
    mkdir /brain-source /run/brain-media
    mount_brain_source "$part" /brain-source
    echo "BRAIN-NETBOOT initramfs source block ro=$(blockdev --getro "$part")" >/dev/console
    [ "$(cat /brain-source/var/lib/brain-netboot/run-id)" = "$run" ]
    mount -t tmpfs -o "size=$((bytes + 1048576)),mode=0700,nodev,nosuid,noexec" tmpfs /run/brain-media
    cp /brain-source/var/lib/brain-netboot/ubuntu.iso /run/brain-media/ubuntu.iso
    release_brain_source
    rmdir /brain-source
    [ "$(openssl dgst -sha256 -r /run/brain-media/ubuntu.iso | cut -d' ' -f1)" = "$digest" ]
    mount -o remount,ro /run/brain-media
    echo 'BRAIN-NETBOOT verified RAM copy' >/dev/console
fi
