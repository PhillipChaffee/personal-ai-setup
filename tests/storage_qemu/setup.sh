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
        mkdir -p /etc/systemd/resolved.conf.d
        printf '[Resolve]\nDNS=169.254.169.254\nDomains=~.\n' >/etc/systemd/resolved.conf.d/90-brain-offline-qa.conf
        systemctl restart systemd-resolved.service
        curl -qfsS --noproxy '*' http://169.254.169.254/fixture/observer -o observer.py
        if [ "$1" = same-live-restart ]; then
            curl -qfsS --noproxy '*' http://169.254.169.254/fixture/restart.py -o restart.py
        fi
        if [ "$1" = stale-receipt ]; then
            for module in installed.py scan.py; do
                curl -qfsS --noproxy '*' "http://169.254.169.254/fixture/$module" -o "$module"
            done
        fi
        systemd-run --no-block -p DefaultDependencies=no --unit=brain-qa-observe python3 /run/brain-qa/observer.py "$1"
        hosts='169.254.169.254 archive.ubuntu.com security.ubuntu.com'
        ;;
    *) exit 1 ;;
esac
printf '\n%s\n' "$hosts" >>/etc/hosts
template=/etc/cloud/templates/hosts.debian.tmpl
if [ -f "$template" ]; then printf '\n%s\n' "$hosts" >>"$template"; fi
if [ "${ID:-}" = ubuntu ]; then
    curl -qfsS --noproxy '*' http://169.254.169.254/fixture/network.py -o network.py
    python3 network.py
fi
