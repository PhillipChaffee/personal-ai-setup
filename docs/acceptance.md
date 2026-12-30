# Acceptance tests

Record the revision, client and service versions, checks run and any skips. Use disposable data and keep secrets out of the record. The owner configures Desktop and authorizes any paid messages separately. Skip sends if the billing limit cannot be enforced.

## Terraform installation

Start with the [setup guide](setup.md) and a fresh Helsinki CPX42. Run the [offline tests](../.github/workflows/install-test.yml) and [QEMU checks](../tests/storage_qemu/README.md) before a live trial.

- **Before purchase**, verify the pinned release, project, quote, public inputs and saved plan. Reject changed inputs or a second writer. Collect missing service keys privately before spending.
- **During one apply**, match the server, SSH key, primary IPs and deny-inbound firewall by ID. Check that public TCP 22 and 3284 are unreachable over IPv4 and IPv6 during installation and after setup.
- **Before erasure**, check the live disk, require a fresh Return from the owner and verify both encrypted recovery copies. Test that an early Return, changed offer or interrupted receipt cannot authorize a write.
- **After shutdown**, allow one approved power-on and unlock. Verify the current boot, encrypted root and swap, expected Tailscale peer, pinned SSH key, private listeners and TLS fingerprint. Reject a wrong pairing key. Require authenticated ACP, `setup-verified` and a successful apply exit without opening apps or sending a chat.
- **On retry**, expect an unchanged plan. [Resume an interrupted run](../skills/setup-hetzner-brain/references/netboot.md#start-with-the-original-run) with its original revision and IDs. Check that no purchase, disk write or enrollment repeats. Inspect logs, plan and state for test credentials.
- **After a disposable trial**, [review destruction separately](../skills/setup-hetzner-brain/references/netboot.md#retire-a-disposable-trial). Verify empty run state, the original project inventory and removal of the exact trial peer.

## Base · Goose Desktop on my Mac

Verify these separately from server setup. A single Desktop message can trigger multiple provider requests.

- [ ] **A1 · Start clean.** Install on a fresh encrypted brain. Connect Desktop over Tailscale with the printed certificate fingerprint. No coding agent, local model key or GitHub account is required.
- [ ] **A2 · Prove the remote session.** Send “Our test project is Maple 47. Reply with its name.” Confirm a real answer and find the chat in the brain's session history. A successful health check alone is insufficient.
- [ ] **A3 · Resume.** Quit Desktop, reopen the same chat and ask “What is the test project?” It answers “Maple 47” and each turn appears once.
- [ ] **A4 · Reject unauthorized access.** A wrong pairing key, mismatched fingerprint and disconnected Tailscale each fail visibly. No silent local fallback. Public access to SSH and Goose is blocked.
- [ ] **A5 · Maintain.** Rerun base setup, reboot, [unlock once](security.md#after-a-reboot) and repeat A3. The same pairing still works. There is no prompt to erase a disk. No coding service is installed by the base.

Disconnect only the brain for A4. On a warning, choose **Quit** to preserve the pairing. The default retry can switch to local mode. Verify the connection before sending again.

## Optional · Remote coding

Run B1–B5 for both OpenCode and Pi. Create a disposable GitHub repo with a passing test for `greet("Sam")`. Ask OpenCode to return `Hello, guest!` for blank names. In a separate worktree, ask Pi to trim surrounding whitespace from names while preserving internal spaces. Each change needs a new test and a local commit.

- [ ] **B1 · Attach.** Connect from the Mac with `herdr --remote herdr@ai-brain`. Verify the coding process and worktree are on the brain. Desktop retains its pairing.
- [ ] **B2 · Reconnect.** Disconnect during a task. On reconnect, the same remote session and worktree remain. Saved files and commits also survive a reboot and unlock.
- [ ] **B3 · Review.** Confirm each new test fails on the original implementation and passes after the change. The original test stays green. Review the diff, commits and destination on the Mac.
- [ ] **B4 · Approve.** Decline once and verify no push or PR. Then approve. Each approved branch gets one PR containing the reviewed change. A retry returns its link. No merge.
- [ ] **B5 · Isolate.** Verify the coding account cannot read the chat database or pairing file. Stop herdr and confirm Desktop can continue A3.

## Before personal use

- [ ] Restore a separate encrypted backup and check a saved conversation, pairing and any saved coding work. See [Storage and recovery](security.md).
