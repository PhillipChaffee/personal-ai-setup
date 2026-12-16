# personal-ai-setup

**Brain** means the private Hetzner machine running Ubuntu on an encrypted root disk. Reach it over Tailscale.

**Hub** means Goose running on the brain. Goose Desktop on the Mac is its client. The hub owns the conversation history.

**Base** means the hub and the Mac client. It is usable without GitHub or coding agents.

**Coding** is an explicit opt-in. OpenCode and Pi run under the herdr account on the brain. Attach from the Mac with `herdr --remote` over Tailscale. Worktrees and coding sessions stay separate from hub conversations.

**Publication** means a user-approved branch push and pull request from the Mac. The brain receives no GitHub write credentials from setup.

See [acceptance tests](docs/acceptance.md) and [ADR 0002](docs/adr/0002-encrypted-brain-and-optional-coding.md).
