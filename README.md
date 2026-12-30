<img src="./assets/logo.svg" width="64" alt="" />

# Personal AI setup

**Private AI for everyday use without relying on the ChatGPT or Claude apps.**

- **Chat** in [Goose Desktop](https://goose-docs.ai/), an open-source app for your Mac.
- **Keep your history** on your private Hetzner server (the **brain**), where Goose saves chats on an encrypted disk.
- **Choose your model.** The default is GLM-5.3-Flash through Together AI. You can also configure Goose to use Claude or GPT with separate API keys.

```text
Goose Desktop ── Tailscale ──► Goose on the brain ── HTTPS ──► Together AI
```

Your model provider receives the messages and code included in each request.

## Get started

Guided setup on your Mac requires both the [setup skill](skills/setup-hetzner-brain/SKILL.md) and a private terminal. Server and model charges apply.

### 1. Install the skill in Terminal

With [Node.js](https://nodejs.org/) installed, run this in your project folder. Select your agent and **Project**.

```sh
npx skills add PhillipChaffee/personal-ai-setup --skill setup-hetzner-brain
```

### 2. Plan with your agent

Sign in to [Tailscale](https://tailscale.com/download/mac) and [prepare your keys](skills/setup-hetzner-brain/references/netboot.md#fresh-purchase). Send this prompt to your agent in the same project.

```text
Use the setup-hetzner-brain skill to show me the plan and price for a new CPX42 in Helsinki.
```

### 3. Apply the plan in your private terminal

If you approve the quote, use the [`brain` launcher](skills/setup-hetzner-brain/references/netboot.md#run-the-pinned-launcher) and variables from your agent.

```sh
brain apply "$RUN" --approve "$PURCHASE_CODE" --backup "$BACKUP" --unlock-once --ask-keys
```

Check the disk before pressing **Return** once to erase it.

### 4. Pair Goose Desktop

After `setup-verified`, run this in the same terminal.

```sh
brain resume "$RUN" --step pairing
```

[Configure Goose Desktop](docs/setup.md#5-pair-goose-desktop) with the four private values, then restart it.

[After a reboot](docs/security.md#after-a-reboot) · [Manual install](docs/setup.md#1-prepare-your-mac) · [Terraform for infrastructure only](docs/setup.md#standalone-terraform)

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
