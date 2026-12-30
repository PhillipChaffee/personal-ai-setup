<img src="./assets/logo.svg" width="64" alt="" />

# Personal AI setup

**Private AI for everyday use without relying on the ChatGPT or Claude apps.**

- **Chat** in Goose Desktop, an open-source app for your Mac.
- **Keep your history** on your private Hetzner server (the **brain**), where Goose saves chats on an encrypted disk.
- **Choose your model.** The default is GLM-5.3-Flash through Together AI. You can also configure Goose to use Claude or GPT with separate API keys.

```text
Goose Desktop ── Tailscale ──► Goose on the brain ── HTTPS ──► Together AI
```

Your model provider receives the messages and code included in each request.

## Get started

For a fresh Helsinki CPX42, use the [Hetzner brain skill](skills/setup-hetzner-brain/SKILL.md) on your Mac. [Prepare the keys](skills/setup-hetzner-brain/references/netboot.md#fresh-purchase) and review the purchase. Run the launcher in your private terminal. **Check the displayed disk and press Return once** to authorize erasure.

One [Terraform apply](skills/setup-hetzner-brain/references/netboot.md#one-apply-through-server-verification) stays open through encrypted installation, one authorized unlock and private Goose server verification. The skill leaves your apps and settings alone. When you want to connect, [get the pairing details and configure Desktop yourself](skills/setup-hetzner-brain/references/console.md#manual-pairing).

You can also [install Ubuntu manually](docs/setup.md#1-prepare-your-mac) or [use Terraform for infrastructure only](docs/setup.md#standalone-terraform).

You pay for the server and model usage.

**After a server reboot**, [resume the original installation](docs/security.md#after-a-reboot) to unlock the disk once and verify the server before reconnecting.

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
