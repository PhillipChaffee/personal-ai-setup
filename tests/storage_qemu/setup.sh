#!/bin/sh
set -eu
# shellcheck source=/dev/null
. /etc/os-release
cd /run/brain-qa
case "${ID:-}" in
    debian)
        printf 'brain sentinel %s\n' "$2" >/brain-lab-sentinel
        curl -qfsS --noproxy '*' http://169.254.169.254/fixture/ca -o /usr/local/share/ca-certificates/brain-qa.crt
        update-ca-certificates >/dev/null
        hosts='169.254.169.254 releases.ubuntu.com'
        ;;
    ubuntu)
        grep -qw 'boot=casper' /proc/cmdline || exit 0
        curl -qfsS --noproxy '*' http://169.254.169.254/fixture/observer -o observer.py
        systemd-run --no-block -p DefaultDependencies=no --unit=brain-qa-observe python3 /run/brain-qa/observer.py "$1"
        hosts='169.254.169.254 archive.ubuntu.com security.ubuntu.com'
        ;;
    *) exit 1 ;;
esac
printf '\n%s\n' "$hosts" >>/etc/hosts
template=/etc/cloud/templates/hosts.debian.tmpl
if [ -f "$template" ]; then printf '\n%s\n' "$hosts" >>"$template"; fi
