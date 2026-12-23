#!/usr/bin/env bash
# Validate the on-disk default independently of any session overrides.
set +x
set -euo pipefail
if [[ $# != 1 || ($1 != --allow-charge && $1 != --check-config) ]]; then
  echo "Use --check-config offline or --allow-charge for one approved billed request." >&2
  exit 2
fi

config=/data/goose/config
model=zai-org/GLM-5.3-Flash
url=https://api.together.xyz/v1/chat/completions
# Parse as data. A malformed or ambiguous config must never authorize spending.
if ! python3 -I - "$config/config.yaml" "$model" 2>/dev/null <<'PY'
import sys
import yaml

class Unique(yaml.SafeLoader):
    def construct_mapping(self, node, deep=False):
        result = super().construct_mapping(node, deep)
        if len(result) != len(node.value):
            raise ValueError("duplicate key")
        return result

with open(sys.argv[1]) as source:
    data = yaml.load(source, Loader=Unique)
provider = data.get("active_provider", data.get("GOOSE_PROVIDER"))
entry = data.get("providers", {}).get(provider, {})
model = entry.get("model", data.get("GOOSE_MODEL"))
if (provider != "together" or model != sys.argv[2] or
        entry.get("enabled", True) is not True or entry.get("configured", True) is not True):
    sys.exit(1)
PY
then
  echo "Cannot confirm Together defaults. Check config.yaml and python3-yaml. No request sent." >&2
  exit 1
fi
if ! jq -e --arg url "$url" --arg model "$model" \
    '.name == "together" and .api_key_env == "TOGETHER_API_KEY" and
     .base_url == $url and .models[0].name == $model' \
    "$config/custom_providers/together.json" >/dev/null 2>&1; then
  echo "Provider differs from this release. Skip the default probe." >&2
  exit 1
fi
if [[ $1 == --check-config ]]; then
  echo "Configured default matches Together $model. No request sent."
  exit 0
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
