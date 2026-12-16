#!/usr/bin/env bash
# On the brain, verify the installed default provider independently of Goose.
set +x
set -euo pipefail
if [[ $# != 1 || $1 != --allow-charge ]]; then
  echo "Requires explicit approval for one billed Together request (--allow-charge)." >&2
  exit 2
fi

config=/data/goose/config
model=$(awk '$1 == "GOOSE_MODEL:" {print $2}' "$config/config.yaml")
url=https://api.together.xyz/v1/chat/completions
if ! grep -qx 'GOOSE_PROVIDER: together' "$config/config.yaml" ||
  [[ $model != zai-org/GLM-5.3-Flash ]] ||
  ! jq -e --arg url "$url" --arg model "$model" \
    '.base_url == $url and .models[0].name == $model' \
    "$config/custom_providers/together.json" >/dev/null; then
  echo "Provider differs from this release. Skip the default probe." >&2
  exit 1
fi

IFS= read -r row < /etc/personal-ai/provider.env
[[ $row =~ ^TOGETHER_API_KEY=[a-zA-Z0-9._=-]+$ ]] || exit 1
body=$(jq -cn --arg model "$model" \
  '{model:$model,max_tokens:1,messages:[{role:"user",content:"Say hi."}]}')
# No redirects, retries, proxy, response logging or key on the command line.
if ! printf 'Authorization: Bearer %s\n' "${row#*=}" |
  curl -q -fs --max-time 45 --noproxy '*' -H @- -H 'Content-Type: application/json' \
    --data "$body" "$url" |
  jq -e '.choices[0].message.role == "assistant"' >/dev/null 2>&1; then
  echo "Together check failed. Check the key, credit, model and network before retrying." >&2
  exit 1
fi
echo "Together accepted one request for $model."
