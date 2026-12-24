# Optional coding with OpenCode and Pi

Finish [Goose Desktop setup](setup.md) first. Skip this page for a chat-only brain. Coding runs in a separate account. You use herdr on your Mac and review publications there.

## Enable coding

Install the [herdr Mac client](https://github.com/herdrdev/herdr/releases/tag/v0.9.1). This procedure assumes MagicDNS resolves `ai-brain`. If your hostname differs, create an SSH alias named `ai-brain` for its tailnet name. Keep SSH agent forwarding off.

For both manual and assisted installs, [verify the host and copy the setup files](setup.md#copy-the-setup-files) from the Mac. Stop at the end of that section. The assisted install keeps the chat tools under `/opt/brain-setup` and omits coding tools.

Use the same verified host. Set `BRAIN_SSH_PUB` to the path of the public key for the coding account. On the Mac, run the following commands.

```bash
scp -o ForwardAgent=no -o StrictHostKeyChecking=yes "${BRAIN_SSH_PUB:?Set the public key path}" brainadmin@ai-brain:mac.pub &&
ssh -t -o ForwardAgent=no -o StrictHostKeyChecking=yes brainadmin@ai-brain \
  'cd ~/personal-ai-setup && (command -v git || (sudo apt-get update && sudo apt-get install -y git)) && sudo ./scripts/setup-coding.sh ~/mac.pub'
```

If setup reports a custom SSH policy, stop and review it. On a keyed assisted install, setup adds `herdr` to the private SSH service after the coding service starts. When prompted, run `sudo systemctl restart brain-ssh.service` in the **Hetzner web console**. Restarting SSH can close your remote session. Leave the stock SSH units masked.

The manual install uses Ubuntu's SSH service. Skip the private service restart there. On either install, verify the coding login on the Mac before attaching.

```bash
ssh -o ForwardAgent=no -o StrictHostKeyChecking=yes herdr@ai-brain 'herdr status server'
herdr --remote herdr@ai-brain
```

Setup downloads checksum-verified builds of herdr, OpenCode and Pi. It uses a temporary copy of Node.js and npm to install OpenCode’s plugin dependencies before the first launch.

Agent files, sessions and checkouts live under `/data/herdr`. Both agents use the brain's Together account. The coding user has no sudo privileges or access to the Goose pairing key. Both agents share the coding user and its files.

Open a pane and run `opencode` or `pi`. Detach with **Ctrl+B**, then **Q**. The same remote command reattaches. Closing the Mac leaves the remote processes running. A brain reboot ends processes, so commit work in progress before updates.

## Try a disposable GitHub project

Use a trusted Mac checkout of a test repository with a `main` branch. Substitute your own owner and repo throughout. For publication, use Git and [GitHub CLI](https://cli.github.com/) on the Mac, signed in to GitHub with `gh auth login` and `gh auth setup-git`. The brain needs no GitHub token.

On the Mac, create a bare repository on the brain and send the base branch. This only transfers the branch and its history to the private brain.

```bash
ssh herdr@ai-brain 'git init --bare --initial-branch=main ~/repos/OWNER/REPO.git'
git push herdr@ai-brain:repos/OWNER/REPO.git main
herdr --remote herdr@ai-brain
```

In a remote pane, configure your preferred Git author identity if needed. Create a worktree for the change.

```bash
git --git-dir="$HOME/repos/OWNER/REPO.git" worktree add -b agent/demo "$HOME/worktrees/demo" main
cd ~/worktrees/demo
opencode
```

Ask for a change, tests, a diff and a **local commit**. In another remote pane, use a separate branch and directory for Pi.

```bash
git --git-dir="$HOME/repos/OWNER/REPO.git" worktree add -b agent/pi-demo "$HOME/worktrees/pi-demo" main
cd ~/worktrees/pi-demo
pi
```

Each agent can modify other projects accessible to the same user. Use only trusted code.

## Review and publish

From the **trusted setup checkout on the Mac**, run the following. It uses the site's default branch as the PR base.

```bash
./scripts/publish.sh OWNER/REPO agent/demo
```

For the Pi example, substitute `agent/pi-demo`. Review each commit's patch, the overall change summary and the destination. Type `PUBLISH` only if you approve. The script pushes the exact reviewed commit and opens a pull request. Any other response cancels. Retry the same command after a network failure. No automatic merge or force push occurs.

GitHub receives the branch **and its commit history**. Review every commit for sensitive content, including intermediate changes, before publication. The Mac owns the write credential. Agents never need it in their sessions.

If the connection fails, check `ssh herdr@ai-brain 'herdr status server'` and `sudo systemctl status herdr` as the administrator. Re-running setup restarts herdr, so wait until the agents are idle.
