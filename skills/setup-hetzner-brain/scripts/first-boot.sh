#!/usr/bin/env bash
set +x
set -euo pipefail
[[ $EUID == 0 && -t 0 ]] || { echo "Use the private root console." >&2; exit 1; }
cd "$(dirname "$0")/.."

finish() {
  if (( $1 != 0 )); then
    echo "Setup stopped. After login retry with sudo bash /opt/brain-setup/scripts/first-boot.sh"
  fi
  read -rt 120 -p 'Press Enter to return to login. ' _ || true
}
trap 'finish $?' EXIT

bash scripts/check-storage.sh
[[ ! -f .complete ]] || exec bash scripts/check-brain.sh
[[ ! -e /data/secrets.env ]] || { echo 'Legacy installation detected.' >&2; exit 1; }
export DEBIAN_FRONTEND=noninteractive
apt=(apt-get -o DPkg::Lock::Timeout=120 -o Acquire::Retries=3)
"${apt[@]}" update --error-on=any
"${apt[@]}" install -y ca-certificates curl jq openssl ufw python3-yaml

ufw default deny incoming
ufw allow in on tailscale0 to any port 3284 proto tcp
ufw --force enable
if ! command -v tailscale >/dev/null; then
  key=/usr/share/keyrings/tailscale-archive-keyring.gpg
  source_list=/etc/apt/sources.list.d/tailscale.list
  curl -q -fsS --proto '=https' --max-time 60 --retry 2 \
    https://pkgs.tailscale.com/stable/ubuntu/noble.noarmor.gpg -o .tailscale-key
  install -m 0644 .tailscale-key "$key"
  printf 'deb [signed-by=%s] https://pkgs.tailscale.com/stable/ubuntu noble main\n' "$key" > "$source_list"
  chmod 0644 "$source_list"
  "${apt[@]}" update --error-on=any
  "${apt[@]}" install -y tailscale tailscale-archive-keyring
fi
systemctl enable --now tailscaled.service
joined() {
  tailscale status --json | jq -e '.BackendState == "Running"' >/dev/null
}
browser() {
  echo "Authorize ai-brain privately using the Tailscale link below."
  tailscale up --hostname=ai-brain --ssh=false --timeout=10m --qr --qr-format=large
}
# Keyed netboot delegates setup to the verified Mac.
netboot=0
if [[ -f /etc/brain-netboot.json && -f brain-ssh.service && ${1-} != --manual ]]; then
  netboot=1
  "${apt[@]}" install -y qrencode age
  # shellcheck source=/dev/null
  source scripts/console.sh
elif ! joined; then
  browser
fi
joined
[[ -n $(tailscale ip -4) ]] || exit 1

if [[ -f brain-ssh.service ]]; then
  install -m 0644 brain-ssh.service /etc/systemd/system/brain-ssh.service
  ufw allow in on tailscale0 to any port 22 proto tcp
  systemctl daemon-reload
  systemctl enable --now brain-ssh.service
  systemctl is-active --quiet brain-ssh.service
  if (( netboot )); then
    show_ssh
  fi
  echo "Compare this SSH host fingerprint on the Mac before connecting:"
  ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub
  tailscale ip -4
fi

bash scripts/setup-brain.sh
systemctl is-active --quiet goose-serve.service
touch .complete
echo 'Goose server checks passed. Model billing and Desktop pairing were not tested.'
echo 'To repeat the checks after login run sudo bash /opt/brain-setup/scripts/check-brain.sh'
