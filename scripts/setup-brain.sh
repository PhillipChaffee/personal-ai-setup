#!/usr/bin/env bash
# One Goose hub on an already encrypted, private Ubuntu host.
set -euo pipefail
# shellcheck source=scripts/common.sh
source "$(dirname "$0")/common.sh"
[[ $# == 0 ]] || fail "setup-brain.sh takes no arguments"
prepare

install -d -m 0711 /data
install -d -m 0700 "$secrets"
if [[ ! -e $secrets/provider.env ]]; then
  read -rs -p 'Together API key (hidden): ' api_key
  echo
  [[ $api_key =~ ^[a-zA-Z0-9._=-]+$ ]] || fail "empty or invalid API key"
  printf 'TOGETHER_API_KEY=%s\n' "$api_key" > "$work/provider"
  unset api_key
  install -m 0600 "$work/provider" "$secrets/provider.env"
fi
if [[ ! -e $secrets/pairing.env ]]; then
  [[ ! -e /etc/systemd/system/goose-serve.service && ! -d /data/goose/data ]] ||
    fail "pairing file missing on an existing brain, restore it from backup"
  key=$(openssl rand -hex 32)
  printf 'GOOSE_SERVER__SECRET_KEY=%s\n' "$key" > "$work/pairing"
  unset key
  install -m 0600 "$work/pairing" "$secrets/pairing.env"
fi
grep -Eq '^TOGETHER_API_KEY=[a-zA-Z0-9._=-]+$' "$secrets/provider.env" || fail "invalid provider file"
grep -Eq '^GOOSE_SERVER__SECRET_KEY=[0-9a-f]{64}$' "$secrets/pairing.env" || fail "invalid pairing file"
chmod 0600 "$secrets/provider.env" "$secrets/pairing.env"

download https://github.com/aaif-goose/goose/releases/download/v1.51.0/goose-x86_64-unknown-linux-gnu.tar.gz \
  goose.tar.gz fc53761f5b907499d5fe21ef940c2bc57b2d93b4c8b858be24261cc136c6108e
tar --no-same-owner -xzf "$work/goose.tar.gz" -C "$work" ./goose
install -m 0755 "$work/goose" /usr/local/bin/goose
account goosehub /data/goose /usr/sbin/nologin
seed goosehub goose/config.yaml /data/goose/config/config.yaml
seed goosehub goose/custom_providers/together.json /data/goose/config/custom_providers/together.json
start_service goose-serve.service
"$repo/scripts/check-brain.sh"
