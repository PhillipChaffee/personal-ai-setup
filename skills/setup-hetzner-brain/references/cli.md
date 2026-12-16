# CLI access

## Hetzner on the remote Linux runner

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

In [Hetzner Console](https://console.hetzner.com/) have the owner select a dedicated project and [generate a read/write API token](https://docs.hetzner.com/cloud/api/getting-started/generating-api-token/). Restrict it to this setup session. Inject through the runner's masked secret facility as `HCLOUD_TOKEN`. The helper ignores saved contexts and uses that variable. No secure injection available? The owner can run the commands in a private unrecorded remote Bash session with `read -rs -p 'Hetzner token: ' HCLOUD_TOKEN` followed by `export HCLOUD_TOKEN`. Never have them paste it through an agent.

On restricted runners, allow HTTPS to `api.hetzner.cloud`. The helper preserves the runner’s proxy and certificate settings. Verify access with `hcloud location list`. Stop on access errors. After verification, unset the variable, revoke temporary credentials and retire the disposable session.

## Tailscale and optional SSH

On v2 the first-boot job installs the Tailscale CLI from its signed Ubuntu repository. The owner approves the device privately. No Tailscale administration token or SSH setup is needed. Only use the following steps for an explicitly selected manual fallback.

If the owner chooses SSH delivery, first check `tailscale status` privately on the **remote Linux runner**. Use its existing authorized connection. If missing, obtain consent to enroll a disposable runner with narrowly scoped access. The owner can review the same Linux installer from the console guide on that runner, then run `sudo sh tailscale-install.sh` and `sudo tailscale up --hostname=brain-setup-runner --ssh=false` there. Sign in privately and confirm device approval. If the runner cannot run a Tailscale daemon, use the verified HTTPS route.

Use a dedicated, temporary runner SSH identity. If none exists, run `mkdir -m 700 -p "$HOME/.ssh"` and `ssh-keygen -t ed25519 -f "$HOME/.ssh/id_ed25519"` in a fresh remote account with no existing key at that path. Set a passphrase privately. Give the owner only the `.pub` file and the fingerprint from `ssh-keygen -lf "$HOME/.ssh/id_ed25519.pub"`. Never replace a key or copy a private key. Log out with `sudo tailscale logout` only on a runner newly enrolled for this setup.

For manual setup only, use the [console guide](console.md) on the brain.

## Together on the brain

Confirm billing and model availability in the [serverless catalog](https://docs.together.ai/docs/serverless/models) for `zai-org/GLM-5.3-Flash`. The normal installation needs only the project key. Enter it directly into the server installer's hidden prompt.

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
