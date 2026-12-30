---
name: setup-hetzner-brain
description: Use when setting up an encrypted Goose server on Hetzner Cloud from a Mac or Linux machine, running a single Terraform apply, recovering a pending disk receipt, resolving Tailscale sign-in errors, or verifying a private Goose connection.
---

# Set up a Hetzner brain

For a new Helsinki CPX42 on a Mac, start with [Terraform network boot](references/netboot.md#fresh-purchase). The owner runs the launcher in a private foreground terminal and presses **Return once** after checking the exact disk. The launcher handles the Hetzner server console protocol. Stop after verifying the private server.

**Leave local apps to the owner.** Never automate the desktop, send local keystrokes, open windows or links, inspect or change Goose settings, use the clipboard, or send chat messages. Give the owner the command to run. Never simulate their Return, even with blanket purchase or test approval. Disable tracing and recording. Keep secrets, sign-in links, console images and raw logs private.

## Choose the installation method

For an interrupted run, find the original private run directory and provisioning method first. A server visible in Hetzner can belong to another run. If the ledger or Terraform state is missing, recover the owner's private records and reconcile ownership before any write.

| Situation | Where to start |
| --- | --- |
| Existing Terraform run or pending receipt | [Check status first](references/netboot.md#start-with-the-original-run). Keep the original pin, state, identity and both encrypted copies. |
| Existing optical or manual install | Resume with the recorded `brain-install` label and IDs in the [optical guide](references/autoinstall.md#interrupted-provisioning) or follow the [original manual path](references/console.md). |
| New CPX42 in Helsinki (`hel1`) on a Mac | [Use one apply](references/netboot.md#review-and-apply) by default. Set `--through-server` on the first plan. Skip the optical instructions. |
| Inspection before first power-on, another supported x86 shape or location, or a Linux runner | Use the [powered-off optical route](references/autoinstall.md#before-spending-on-an-optical-install) or the [manual console route](references/console.md). |

## Approve a new Terraform installation

Review the saved plan and price before purchase. Terraform attaches the deny-inbound firewall at creation. Debian starts immediately. The launcher verifies the applied firewall before disk approval. Guide the owner through [missing keys](references/netboot.md#fresh-purchase) before spending.

For an approved fresh plan, give the owner the [apply command](references/netboot.md#one-apply-through-server-verification) with `--backup` and `--unlock-once`. The owner authorizes one power-on and unlock at launch. Erasure is a separate decision at the displayed disk. Require a successful exit and `setup-verified`. If interrupted, wait for exit and reconcile that run.

## Finish at the server

Report the server ID, private URL, checks performed, any skipped checks and how to test a separate encrypted data backup. Give the owner [manual pairing instructions](references/console.md#manual-pairing) on request. The **Remote Working Directory** is `/data/goose`.

Authenticated ACP proves the service accepts the pairing key. It does not establish Desktop connectivity or model access. A Desktop message can trigger multiple provider requests. Leave any paid test to the owner with separate approval. Skip it if a strict request limit cannot be enforced.

## Common mistakes

| Situation | Safe action |
| --- | --- |
| No terminal, or someone offers a pipe or pop-up | Hand the owner the foreground command. Never inject local input. |
| A purchase times out or a disk receipt is uncertain | [Reconcile the original run](references/netboot.md#start-with-the-original-run). Never repeat the purchase or resend blindly. |
| Tailscale returns 403 | [Check the initial enrollment](references/netboot.md#first-enrollment-and-http-403) before retrying. |
| The installer ignores metadata | Use the guarded optical loader. Keep public SSH closed. |
| Goose warns or the certificate changes | Tell the owner to choose **Quit**, preserve pairing and verify the server. |
