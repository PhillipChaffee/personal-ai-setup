#!/usr/bin/env bash
# Test the actual Desktop endpoint locally without a paid inference call.
set -euo pipefail
fail() { echo "Goose check failed: $*" >&2; exit 1; }
ip=$(tailscale ip -4 | head -n1)
[[ -n $ip ]] || fail "no Tailscale address"
url="https://$ip:3284"
cert=/data/goose/config/tls/server.pem
ready=no
for _ in {1..30}; do
  if [[ -s $cert ]] && curl -q -kfs --noproxy '*' --max-time 2 "$url/status" >/dev/null; then
    ready=yes
    break
  fi
  sleep 1
done
[[ $ready == yes ]] || fail "no healthy TLS endpoint, check journalctl -u goose-serve"

# Goose has a self-signed certificate. Pin its local public key before sending
# the pairing key, and send the header over stdin so it stays out of argv.
pin=$(openssl x509 -in "$cert" -pubkey -noout | openssl pkey -pubin -outform DER |
  openssl dgst -sha256 -binary | openssl base64 -A)
request() {
  curl -q -ksS --pinnedpubkey "sha256//$pin" --max-time 10 --noproxy '*' \
    -H 'Accept: application/json, text/event-stream' -H 'Content-Type: application/json' \
    -H @- -d '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":1,"clientCapabilities":{}}}' \
    "$@" "$url/acp"
}
status=$(printf 'X-Secret-Key: invalid\n' | request -o /dev/null -w '%{http_code}')
[[ $status == 401 || $status == 403 ]] || fail "invalid key returned $status"
key=$(cut -d= -f2- /etc/personal-ai/pairing.env)
[[ $key =~ ^[0-9a-f]{64}$ ]] || fail "invalid pairing file"
printf 'X-Secret-Key: %s\n' "$key" | request --fail |
  jq -e '.result.protocolVersion == 1 and .result.agentCapabilities.loadSession == true' >/dev/null ||
  fail "authenticated ACP initialization failed"
echo "Goose accepted an authenticated Desktop connection at $url"
openssl x509 -in "$cert" -noout -fingerprint -sha256
echo "Next, send a message from Desktop and reopen that chat to verify the model and history."
