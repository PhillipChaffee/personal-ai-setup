#!/usr/bin/env bash
# Explicit opt-in. Run after setup-brain.sh with one Mac public key.
set -euo pipefail
# shellcheck source=scripts/common.sh
source "$(dirname "$0")/common.sh"
[[ $# == 1 ]] || fail "usage: sudo scripts/setup-coding.sh path/to/mac.pub"
prepare
systemctl is-active --quiet goose-serve.service || fail "start the base first"
[[ -s $secrets/provider.env ]] || fail "missing provider configuration"
[[ -f $1 ]] || fail "expected an SSH public key file"
cp -- "$1" "$work/mac.pub"
if ! ssh-keygen -lf "$work/mac.pub" >/dev/null || [[ $(awk 'END{print NR}' "$work/mac.pub") != 1 ]] ||
   ! grep -Eq '^(ssh-ed25519|ssh-rsa|ecdsa-sha2-nistp[0-9]+) ' "$work/mac.pub"; then
  fail "expected one SSH public key"
fi

unit=/etc/systemd/system/brain-ssh.service
original=/opt/brain-setup/brain-ssh.service
override=$unit.d/coding.conf
if [[ -e $unit || -e $original ]]; then
  cmp -s "$unit" "$original" || fail "unexpected private SSH service, review it before enabling coding"
  systemctl is-active --quiet brain-ssh.service || fail "private SSH is inactive"
  # The keyed installer runs sshd with -f /dev/null, so sshd_config.d has no effect.
  if [[ $(grep -c '^ExecStart=' "$unit") != 1 ]] ||
      ! grep -q '^ExecStart=.* -o AllowUsers=brainadmin ' "$unit"; then
    fail "unknown private SSH policy"
  fi
  {
    printf '[Service]\nExecStart=\n'
    sed -n 's/^\(ExecStart=.* -o \)AllowUsers=brainadmin /\1"AllowUsers=brainadmin herdr" /p' "$unit"
  } > "$work/coding.conf"
  systemctl daemon-reload
  overrides=$(systemctl show brain-ssh.service -p DropInPaths --value)
  [[ -z $overrides || $overrides == "$override" ]] || fail "review existing private SSH overrides"
  if [[ -e $override || -L $override ]]; then
    cmp -s "$override" "$work/coding.conf" || fail "existing coding SSH policy differs"
  fi
fi

download https://github.com/herdrdev/herdr/releases/download/v0.9.1/herdr-linux-x86_64 \
  herdr 2a02fed16beb651ef006e1d43f048f652ca4dc58ad053cd2d44450563d5c54b7
opencode_version=1.18.32
download "https://github.com/anomalyco/opencode/releases/download/v${opencode_version}/opencode-linux-x64.tar.gz" \
  opencode.tar.gz 3046e0404fdc60fb80307e7a47824ba07477364178a4d09baa8548496dd6d43b
download https://github.com/earendil-works/pi/releases/download/v0.87.1/pi-linux-x64.tar.gz \
  pi.tar.gz 80d78dd62d50049a006b981d994c61255bcc10e730b0c278d4ea0a755909764c
# Ubuntu 24.04's Node 18 is too old for some OpenCode plugin dependencies.
download https://nodejs.org/dist/v24.22.3/node-v24.22.3-linux-x64.tar.gz \
  node.tar.gz 061ec3e3062115705b56b51fa9cc330ab50d34b6969387d4e4b1a50c6809acc2
tar --no-same-owner -xzf "$work/opencode.tar.gz" -C "$work" opencode
tar --no-same-owner -xzf "$work/pi.tar.gz" -C "$work"
install -m 0755 "$work/herdr" "$work/opencode" /usr/local/bin/
# Pi ships native modules and resources alongside the binary.
install -d -m 0755 /opt/pi-0.87.1
cp -R "$work/pi/." /opt/pi-0.87.1/
chmod -R u=rwX,go=rX /opt/pi-0.87.1
ln -sfn /opt/pi-0.87.1/pi /usr/local/bin/pi

home=/data/herdr
account herdr "$home" /bin/bash
as_herdr() {
  runuser -u herdr -- env -i HOME="$home" USER=herdr PATH=/usr/local/bin:/usr/bin:/bin "$@"
}
as_herdr mkdir -p "$home"/{.ssh,repos,worktrees}
if [[ -e $home/.ssh/authorized_keys ]] && ! cmp -s "$work/mac.pub" "$home/.ssh/authorized_keys"; then
  fail "existing coding SSH key differs, review it before changing access"
fi
seed herdr herdr/config.toml "$home/.config/herdr/config.toml"
seed herdr coding/opencode.json "$home/.config/opencode/opencode.json"
seed herdr coding/models.json "$home/.pi/agent/models.json"
seed herdr coding/settings.json "$home/.pi/agent/settings.json"
cd "$home"
as_herdr herdr config check
as_herdr herdr integration install opencode
as_herdr herdr integration install pi

# Prepare plugins before first launch. Keep Node and npm local to this install.
(
  runtime=$(as_herdr mktemp -d "$home/.node-setup.XXXXXXXX")
  trap 'as_herdr rm -rf -- "$runtime"' EXIT
  as_herdr tar --no-same-owner -xzf - --strip-components=1 -C "$runtime" < "$work/node.tar.gz"
  echo "Installing OpenCode $opencode_version plugin dependencies..."
  as_herdr "$runtime/bin/node" "$runtime/bin/npm" install --prefix "$home/.config/opencode" \
    --ignore-scripts --no-audit --no-fund --prefer-offline --package-lock=true \
    --save-exact "@opencode-ai/plugin@$opencode_version" ||
    fail "OpenCode plugin installation failed. Check npm registry access and rerun setup-coding.sh."
)

as_herdr opencode --version
as_herdr pi --version
start_service herdr.service
for _ in {1..15}; do
  [[ -S $home/.config/herdr/herdr.sock ]] && break
  sleep 1
done
as_herdr herdr status server | grep -Fx "status: running" || fail "herdr is not ready"
if [[ ! -e $home/.ssh/authorized_keys ]]; then
  # shellcheck disable=SC2016  # Run the write with the coding account's permissions.
  as_herdr sh -c 'set -C; cat > "$HOME/.ssh/authorized_keys"' < "$work/mac.pub"
fi
if [[ -f $work/coding.conf ]]; then
  install -d -m 0755 "$unit.d"
  install -m 0644 "$work/coding.conf" "$override"
  systemctl daemon-reload
  echo "To activate coding access, run sudo systemctl restart brain-ssh.service in the Hetzner console."
fi
echo "Attach from the Mac with herdr --remote herdr@$(tailscale ip -4 | head -n1)"
echo "Verify one coding task with each agent before using a private project."
