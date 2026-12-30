# CLI access

## Provision from a Mac or Linux

Check Python 3.10+, `hcloud version`, `hcloud api --help`, `ssh`, `ssh-keyscan`, `openssl` and Tailscale before installing anything. Use `tailscale status --json` privately to check BackendState is Running. Goose Desktop is optional and stays under the owner's control. The Mac may be Apple silicon. Only the brain must be x86-64. FileVault is optional.

Check the Python environment used by the launcher. The console needs `websockets>=15,<18`. Terraform and Mac QR enrollment also need `Pillow>=11` and `zxing-cpp>=3,<4`. With installation approval, use an isolated environment and `python3 -m pip install 'websockets>=15,<18' 'Pillow>=11' 'zxing-cpp>=3,<4'`. If authorized, install a missing CLI with `brew install hcloud` on the Mac.

**For Terraform**, use [Fresh purchase](netboot.md#fresh-purchase). It requires `HCLOUD_TOKEN` with `HCLOUD_CONTEXT` unset. Follow that guide for credentials, enrollment, server verification and retirement.

## Optical CLI access

In [Hetzner Console](https://console.hetzner.com/) use a dedicated project and a [read/write token](https://docs.hetzner.com/cloud/api/getting-started/generating-api-token/). Choose exactly one method.

- In private Mac Terminal, the owner runs `hcloud context create brain-test` and enters the token at the prompt. This saves a credential locally. Set `export HCLOUD_CONTEXT=brain-test` explicitly for every command, including direct hcloud calls. Confirm the selected project. Changes to the local config invalidate the approval.
- Inject `HCLOUD_TOKEN` through a trusted secret facility. Leave HCLOUD_CONTEXT unset. Keep credentials off the command line.

Set `BRAIN_SSH_PUB` to the absolute path of a single approved Ed25519 .pub file and export it. If key files are protected, have the owner export only the public key from their SSH agent or provide a separate .pub copy privately. Keep private keys on the Mac. Use the same key and environment for quote, create and load. Omitting BRAIN_SSH_PUB deliberately selects console-only mode. Use a key for the Mac workflow.

## Disposable trials

For an optical trial use an empty dedicated project. Before purchase set `export BRAIN_RUN=trial-$(openssl rand -hex 12)` and save the value. Record the preflight IDs, label and every new ID in a mode-600 local file in a private directory. Keep the ledger across interruptions. Never log raw credential or console responses.

After success, failure or interruption, re-list the project. Reconcile even if create timed out. Check numeric IDs, exact label and name against the ledger. Confirm both primary IPs belong to this server and have auto_delete enabled. Confirm no volumes, backups or unexpected dependencies. Remove only the trial Tailscale machine by verified ID and any trial-only grants. Leave unrelated policy intact.

Only with deletion authorization for the identified disposable resources, run `hcloud server delete "$SERVER_ID"`, confirm deletion, then verify the recorded empty firewall has no attachments before `hcloud firewall delete "$FIREWALL_ID"`. Recheck all inventory including IPs, snapshots, backups, keys, volumes and load balancers. Resolve any leftovers by verified ownership. Remove temporary identities and revoke temporary credentials after final checks. Never delete a durable brain or adopt resources by name alone.

## Optional Linux CLI installation

Use an existing current `hcloud` if `hcloud version` and `hcloud api --help` work. Otherwise choose a stable [official release](https://github.com/hetznercloud/cli/releases) and set `VERSION` to its tag including the leading `v`. Use a disposable runner shell. Check the downloaded archive against the release checksum before loading any credentials.

```bash
set -eu
case "$(uname -m)" in
  x86_64) arch=amd64 ;;
  aarch64) arch=arm64 ;;
  *) echo "Choose an amd64 or arm64 remote Linux runner" >&2; exit 1 ;;
esac
tools=$(mktemp -d)
base="https://github.com/hetznercloud/cli/releases/download/$VERSION"
archive="hcloud-linux-$arch.tar.gz"
(
  cd "$tools"
  for file in checksums.txt "$archive"; do
    curl -q -fsSL --proto '=https' --proto-redir '=https' "$base/$file" -o "$file"
  done
  awk -v name="$archive" '$2 == name' checksums.txt | sha256sum --check -
  tar -xzf "$archive" hcloud
)
export PATH="$tools:$PATH"
hcloud version
hcloud api --help
```

## Together on the brain

Confirm billing and model availability in the [serverless catalog](https://docs.together.ai/docs/serverless/models) for `zai-org/GLM-5.3-Flash`. Use a project API key. The [Terraform route](netboot.md#fresh-purchase) uses the Mac environment or a hidden prompt in the owner's terminal. For optical or manual setup use the hidden provider prompt.

For an optional account check on encrypted Ubuntu, the owner can install the [official CLI](https://github.com/togethercomputer/together-py) in a dedicated environment. Run privately after the encrypted installation. Skip this if the project is already known.

```bash
sudo apt-get install -y python3-venv
python3 -m venv "$HOME/together-cli"
"$HOME/together-cli/bin/python" -m pip install 'together[cli]>=3,<4'
"$HOME/together-cli/bin/tg" login --no-browser
"$HOME/together-cli/bin/tg" whoami
"$HOME/together-cli/bin/tg" logout
```

Use a fresh account session for this check. The login is separate from Goose's key. Only the approved provider probe tests the installed key and model.
