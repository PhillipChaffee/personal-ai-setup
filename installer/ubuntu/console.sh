#!/usr/bin/env bash
# Sourced only on keyed netboot installs.
clear_console() {
  printf '\033[2J\033[H'
}
show_console_qr() {
  clear_console
  qrencode -t ANSI -l L -m 2 "BRAIN-$1/1 $binding $2"
}
join_tailnet() {
  mask=$(umask)
  umask 077
  work=$(mktemp -d /run/brain-XXXXXXXX)
  trap 'rm -rf -- "$work"; clear_console' EXIT
  trap 'exit 1' HUP INT TERM
  age-keygen -o "$work/id" 2>/dev/null
  recipient=$(age-keygen -y "$work/id")
  show_console_qr JOIN "$recipient"
  IFS= read -rsn 2048 -t 600 -p 'Use Mac enroll or Return for browser. ' sealed
  clear_console
  [[ $(tailscale status --json | jq -r .BackendState) == NeedsLogin ]]
  if [[ -n $sealed ]]; then
    [[ $sealed =~ ^[a-f0-9]+$ && ${#sealed} -lt 2048 ]]
    {
      python3 -c 'import sys; sys.stdout.buffer.write(bytes.fromhex(input()))' <<<"$sealed" |
        age -d -i "$work/id" >"$work/auth"
      tailscale up --hostname=ai-brain --ssh=false --timeout=2m --auth-key="file:$work/auth" >/dev/null
    } 2>/dev/null
  fi
  rm -rf -- "$work"
  trap - EXIT HUP INT TERM
  umask "$mask"
  if [[ -z $sealed ]]; then
    browser
  fi
}

show_ssh() {
  id=$(tailscale status --json | jq -er .Self.ID)
  [[ $id =~ ^[a-zA-Z0-9]{1,32}$ ]]
  ip=$(tailscale ip -4)
  pin=$(ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub | cut -d' ' -f2)
  boot=$(sha256sum /proc/sys/kernel/random/boot_id | cut -c1-16)
  show_console_qr SSH "$boot $id $ip ${pin#SHA256:}"
  trap clear_console EXIT
  read -rt 600 -p "$ip $pin | Mac verify-guest or Return. " _
  exit 0
}

binding=$(sha256sum /etc/brain-netboot.json | cut -c1-32)
if ! joined; then
  [[ $(tailscale status --json | jq -r .BackendState) == NeedsLogin ]]
  join_tailnet
fi
