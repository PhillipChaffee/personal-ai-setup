# Acceptance tests

The **base** is complete when A1–A5 pass. Coding is a separate opt-in. Run B1–B5 for both OpenCode and Pi only when that option is selected.

Use synthetic prompts and a disposable GitHub repo. Record the commit, client and service versions, test results and PR links. Keep credentials out of the record. Live model tests incur usage charges.

## Base · Goose Desktop on my Mac

- [x] **A1 · Start clean.** Install on a fresh encrypted brain. Connect Desktop over Tailscale with the printed certificate fingerprint. No coding agent, local model key or GitHub account is required.
- [x] **A2 · Prove the remote session.** Send “Our test project is Maple 47. Reply with its name.” Confirm a real answer and find the chat in the brain's session history. A successful health check alone is insufficient.
- [x] **A3 · Resume.** Quit Desktop, reopen the same chat and ask “What is the test project?” It answers “Maple 47” and each turn appears once.
- [ ] **A4 · Reject unauthorized access.** A wrong pairing key, mismatched fingerprint and disconnected Tailscale each fail visibly. No silent local fallback. Public access to SSH and Goose is blocked.
- [x] **A5 · Maintain.** Rerun base setup, reboot, unlock once in the web console and repeat A3. The same pairing still works. There is no prompt to erase a disk. No coding service is installed by the base.

[Trial 7 evidence](hetzner-trials.md#trial-7) covers A1, A2, A3 and A5. The Mac rejected a changed TLS fingerprint and the private endpoint rejected a wrong key. Public probes timed out. A4 remains open for direct Desktop errors under each failure and a deliberate Tailscale disconnect. Desktop's default retry can switch to local mode. Choose Quit if the private server is unavailable.

## Optional · Remote coding

Create a test repo with a passing test for `greet("Sam")`. Ask OpenCode to return `Hello, guest!` for blank names. In a separate worktree, ask Pi to trim surrounding whitespace from names while preserving internal spaces. Each change needs a new test and a local commit.

- [ ] **B1 · Attach.** Connect from the Mac with `herdr --remote herdr@ai-brain`. Verify the coding process and worktree are on the brain. Desktop retains its pairing.
- [ ] **B2 · Reconnect.** Disconnect during a task. On reconnect, the same remote session and worktree remain. Saved files and commits also survive a reboot and unlock.
- [ ] **B3 · Review.** Confirm each new test fails on the original implementation and passes after the change. The original test stays green. Review the diff, commits and destination on the Mac.
- [ ] **B4 · Approve.** Decline once and verify no push or PR. Then approve. Each approved branch gets one PR containing the reviewed change. A retry returns its link. No merge.
- [ ] **B5 · Isolate.** Verify the coding account cannot read the chat database or pairing file. Stop herdr and confirm Desktop can continue A3.

## Before personal use

- [ ] Restore a separate encrypted backup and check a saved conversation, pairing and any saved coding work. See [Storage and recovery](security.md).
