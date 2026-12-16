#!/usr/bin/env bash
# Maintainer tool. Run from a reviewed checkout with GNU tar and gzip.
set -euo pipefail
set -C
[[ $# == 1 ]] || { echo "Supply a new output .tar.gz path." >&2; exit 2; }
skill=$(cd "$(dirname "$0")/.." && pwd)
tar --create --format=ustar --mtime=@0 --owner=0 --group=0 --numeric-owner \
  --mode='u=rwX,go=' -C "$skill/../.." \
  LICENSE scripts/common.sh scripts/check-storage.sh scripts/check-brain.sh \
  scripts/setup-brain.sh scripts/vps/systemd/goose-serve.service \
  config/goose/config.yaml config/goose/custom_providers/together.json \
  -C "$skill" scripts/check-together.sh |
  gzip -n > "$1"
