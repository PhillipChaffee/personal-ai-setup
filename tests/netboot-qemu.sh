#!/usr/bin/env bash
# Linux dependencies: qemu-system-x86_64, qemu-img, xorriso and Python 3.
# NETBOOT_MEDIA holds the Debian 13 amd64 genericcloud qcow2, the pinned
# Ubuntu ISO, SHA256SUMS and SHA256SUMS.gpg. Each run gets its own overlay.
set -euo pipefail
: "${NETBOOT_MEDIA:?Set NETBOOT_MEDIA to the local Ubuntu and Debian fixture directory}"
: "${NETBOOT_RESULTS:?Set NETBOOT_RESULTS to a new private results directory}"
root=$(cd "$(dirname "$0")/.." && pwd)
exec python3 "$root/tests/netboot_qemu.py" "$1" "$NETBOOT_MEDIA" "$NETBOOT_RESULTS"
