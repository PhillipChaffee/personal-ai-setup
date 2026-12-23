#!/usr/bin/env bash
# Read-only preflight for the single-disk Ubuntu layout. Also run by systemd.
set -euo pipefail
export LC_ALL=C
fail() { echo "Storage check failed: $*" >&2; exit 1; }

# Accept ext4 on LUKS or on an LV inside LUKS. Reject ambiguous device stacks.
require_luks() {
  local chain
  chain=$(lsblk --inverse --noheadings --raw --output TYPE,FSTYPE "$1") ||
    fail "cannot inspect $1"
  awk '
    $1 == "disk" { disks++ }
    $1 == "crypt" { maps++ }
    prev == "crypt" && $2 == "crypto_LUKS" { luks++ }
    { prev = $1 }
    END { exit !(disks == 1 && maps == 1 && luks == 1) }
  ' <<<"$chain" || fail "$1 must have a single LUKS-encrypted backing device"
}

root=$(findmnt -nro MAJ:MIN --target /)
[[ $root =~ ^[0-9]+:[0-9]+$ ]] || fail "cannot identify the root disk"
require_luks "/dev/block/$root"

# Inspect the host mount table. systemd adds a private self-bind for
# ReadWritePaths=/data/goose even when it lives directly on encrypted root.
mounts=$(findmnt --task 1 -rn -o TARGET,FSTYPE,MAJ:MIN)
while read -r path fs device; do
  case "$path" in
    /data|/data/*) fail "/data must be a directory on the encrypted root disk" ;;
    /home|/home/*|/etc|/etc/*|/root|/root/*|/var|/var/*|/tmp|/tmp/*|/usr|/usr/*|/opt|/opt/*)
      [[ $device == "$root" || $fs == tmpfs || $fs == ramfs || $fs == binfmt_misc ]] ||
        fail "unexpected filesystem at $path"
      ;;
  esac
done <<<"$mounts"

# A service can see extra mounts. Its writable self-bind must still be on root.
local_mounts=$(findmnt -rn -o TARGET,FSTYPE,MAJ:MIN)
while read -r path fs device; do
  case "$path" in
    /data|/data/*|/etc/personal-ai|/etc/personal-ai/*)
      [[ $device == "$root" ]] && continue
      # InaccessiblePaths can mask the other account's directory with mode 000.
      if [[ $path == /data/goose || $path == /data/herdr ]]; then
        [[ $fs == tmpfs && $(stat -c %a "$path") == 0 ]] && continue
      fi
      fail "unexpected service filesystem at $path" ;;
  esac
done <<<"$local_mounts"

swaps=$(swapon --show=NAME,TYPE --noheadings --raw)
while read -r name kind; do
  case "$kind" in
    "") continue ;;
    file) [[ $(findmnt -nro MAJ:MIN --target "$name") == "$root" ]] || fail "unsafe swap file $name" ;;
    partition) require_luks "$name" ;;
    *) fail "unknown swap type $kind" ;;
  esac
done <<<"$swaps"

for dir in /data /data/goose /data/herdr /etc/personal-ai; do
  [[ ! -L $dir ]] || fail "$dir is a symbolic link"
done
echo "Encrypted root, application paths and swap checked."
