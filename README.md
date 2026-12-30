<img src="./assets/logo.svg" width="64" alt="" />

# Personal AI setup

**Private AI for everyday use without relying on the ChatGPT or Claude apps.**

- **Chat** in [Goose Desktop](https://github.com/aaif-goose/goose/releases/tag/v1.50.1), an open-source app for your Mac.
- **Keep your history** on your private Hetzner server (the **brain**), where Goose saves chats on an encrypted disk.
- **Choose your model.** The default is GLM-5.3-Flash through Together AI. You can also configure Goose to use Claude or GPT with separate API keys.

```text
Goose Desktop ── Tailscale ──► Goose on the brain ── HTTPS ──► Together AI
```

Your model provider receives the messages and code included in each request.

## Get started

### In Codex on your Mac

```text
$skill-installer install https://github.com/PhillipChaffee/personal-ai-setup/tree/main/skills/setup-hetzner-brain
```

Sign in to [Tailscale](https://tailscale.com/download/mac) and [prepare your keys](skills/setup-hetzner-brain/references/netboot.md#fresh-purchase). Server and model charges apply.

```text
$setup-hetzner-brain Set up a new CPX42 in Helsinki. Show me the plan and price first.
```

### In a private terminal

After approving the quote, use the [`brain` launcher](skills/setup-hetzner-brain/references/netboot.md#run-the-pinned-launcher) and variables from Codex.

```sh
brain apply "$RUN" --approve "$PURCHASE_CODE" --backup "$BACKUP" --unlock-once --ask-keys
```

Check the disk before pressing **Return** once to erase it. Wait for `setup-verified`.

```sh
brain resume "$RUN" --step pairing
```

[Pair Goose Desktop](skills/setup-hetzner-brain/references/console.md#desktop-reconnect) with the four private values.

[Setup skill](skills/setup-hetzner-brain/SKILL.md) · [After a reboot](docs/security.md#after-a-reboot) · [Manual install](docs/setup.md#1-prepare-your-mac) · [Terraform only](docs/setup.md#standalone-terraform)

## Your own cloud coding agents (optional)

The supported harnesses are **OpenCode** and **Pi**. [Set up herdr](docs/coding-agents.md), then connect from your Mac over SSH via Tailscale.

```sh
herdr --remote herdr@ai-brain
```

- `--remote` connects to one session at a time. You can run multiple agents in separate panes.
- Both agents share a Linux account and can edit each other’s files.
- Tasks continue after you disconnect. Rebooting the brain interrupts them.

## Status

Use the [acceptance checks](docs/acceptance.md) to verify the server, Desktop and chat history separately. Remote coding remains unverified.

[MIT license](LICENSE)
