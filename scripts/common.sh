#!/usr/bin/env bash
# Helpers shared by the two Ubuntu setup scripts.
set -euo pipefail
umask 077
repo=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
# shellcheck disable=SC2034  # Both callers use this directory.
readonly secrets=/etc/personal-ai
fail() { echo "Error: $*" >&2; exit 1; }

prepare() {
  [[ $EUID == 0 && $(uname -m) == x86_64 && $(uname -s) == Linux ]] ||
    fail "run with sudo on the x86-64 Ubuntu brain"
  "$repo/scripts/check-storage.sh"
  [[ -n $(tailscale ip -4) ]] || fail "sign in to Tailscale first"
  # A previous installation may own these paths. Never guess how to migrate it.
  [[ ! -e /data/secrets.env ]] || fail "legacy brain detected, preserve its data and use a fresh host"
  install -d -m 0755 /usr/local/libexec
  install -m 0755 "$repo/scripts/check-storage.sh" /usr/local/libexec/personal-ai-storage
  work=$(mktemp -d /tmp/brain-setup.XXXXXXXX)
  trap 'rm -rf -- "$work"' EXIT
}

download() {
  local url=$1 name=$2 digest=$3
  curl -q -fsSL --proto '=https' --proto-redir '=https' --retry 2 "$url" -o "$work/$name"
  printf '%s  %s\n' "$digest" "$work/$name" | sha256sum --check -
}

account() {
  local user=$1 home=$2 shell=$3
  if ! id "$user" >/dev/null 2>&1; then
    [[ ! -e $home ]] || fail "refusing to adopt existing $home"
    useradd --system --user-group --home-dir "$home" --no-create-home --shell "$shell" "$user"
  fi
  [[ $(getent passwd "$user" | cut -d: -f6,7) == "$home:$shell" &&
     $(id -Gn "$user") == "$user" ]] || fail "unexpected account settings for $user"
  install -d -o "$user" -g "$user" -m 0700 "$home"
}

# Create defaults as the service user and preserve later edits, including on retry.
seed() {
  local user=$1 src=$2 dest=$3
  runuser -u "$user" -- mkdir -p "$(dirname "$dest")"
  if [[ ! -e $dest ]]; then
    # shellcheck disable=SC2016  # The target shell receives the destination as $1.
    runuser -u "$user" -- sh -c 'set -C; cat > "$1"' sh "$dest" < "$repo/config/$src"
  elif ! cmp -s "$repo/config/$src" "$dest"; then
    echo "Kept customized $dest"
  fi
}

start_service() {
  local unit=$1
  install -m 0644 "$repo/scripts/vps/systemd/$unit" "/etc/systemd/system/$unit"
  systemctl daemon-reload
  systemctl enable "$unit"
  systemctl restart "$unit"
  systemctl is-active --quiet "$unit" || fail "$unit failed to start"
}
