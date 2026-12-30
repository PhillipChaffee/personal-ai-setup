# Acceptance tests

The [one-apply preservation checklist](single-apply.md) defines the server installation tests. A successful assisted install ends with `setup-verified` and a successful launcher exit. Verify the current boot, encrypted root, private listeners, TLS fingerprint, invalid-key rejection and authenticated ACP. No local Goose application is required.

A1–A5 cover the owner's separate Desktop and chat experience. These results are historical until someone repeats them with that client and server. Only the owner launches or configures the app. Coding is a separate opt-in. Run B1–B5 for both OpenCode and Pi only when that option is selected.

Use synthetic prompts and a disposable GitHub repo. Record the commit, client and service versions, test results and PR links. Keep credentials out of the record. Live model tests require separate, bounded billing approval. One Desktop message can trigger several requests. Skip sends if the limit cannot be enforced.

## Base · Goose Desktop on my Mac

Both [optical Trial 8](hetzner-trials.md#trial-8) and the [Terraform installation on a Helsinki CPX42](hetzner-trials.md#successful-hetzner-run) passed A1–A5. For new installations there, [network boot is the default](setup.md) when the owner's Mac meets the prerequisites. Keep the original method on resume.

- [x] **A1 · Start clean.** Install on a fresh encrypted brain. Connect Desktop over Tailscale with the printed certificate fingerprint. No coding agent, local model key or GitHub account is required.
- [x] **A2 · Prove the remote session.** Send “Our test project is Maple 47. Reply with its name.” Confirm a real answer and find the chat in the brain's session history. A successful health check alone is insufficient.
- [x] **A3 · Resume.** Quit Desktop, reopen the same chat and ask “What is the test project?” It answers “Maple 47” and each turn appears once.
- [x] **A4 · Reject unauthorized access.** A wrong pairing key, mismatched fingerprint and disconnected Tailscale each fail visibly. No silent local fallback. Public access to SSH and Goose is blocked.
- [x] **A5 · Maintain.** Rerun base setup, reboot, unlock once in the web console and repeat A3. The same pairing still works. There is no prompt to erase a disk. No coding service is installed by the base.

In Trial 8 the owner reported warnings on Desktop 1.50.1 for a wrong key, a changed fingerprint and a disconnected server. Verification stopped in each case. The disconnect was on the brain, leaving the Mac's other Tailscale connections intact. The external backend stayed enabled. Choose **Quit** on warnings. The default retry can switch to local mode. Run verification after reopening Desktop and before sending.

## Optional · Remote coding

Create a test repo with a passing test for `greet("Sam")`. Ask OpenCode to return `Hello, guest!` for blank names. In a separate worktree, ask Pi to trim surrounding whitespace from names while preserving internal spaces. Each change needs a new test and a local commit.

- [ ] **B1 · Attach.** Connect from the Mac with `herdr --remote herdr@ai-brain`. Verify the coding process and worktree are on the brain. Desktop retains its pairing.
- [ ] **B2 · Reconnect.** Disconnect during a task. On reconnect, the same remote session and worktree remain. Saved files and commits also survive a reboot and unlock.
- [ ] **B3 · Review.** Confirm each new test fails on the original implementation and passes after the change. The original test stays green. Review the diff, commits and destination on the Mac.
- [ ] **B4 · Approve.** Decline once and verify no push or PR. Then approve. Each approved branch gets one PR containing the reviewed change. A retry returns its link. No merge.
- [ ] **B5 · Isolate.** Verify the coding account cannot read the chat database or pairing file. Stop herdr and confirm Desktop can continue A3.

## Before personal use

- [ ] Restore a separate encrypted backup and check a saved conversation, pairing and any saved coding work. See [Storage and recovery](security.md).
