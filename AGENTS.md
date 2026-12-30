# personal-ai-setup

Read the [project glossary](CONTEXT.md) before exploring the codebase. Use its terms in issues, proposals, tests and documentation.

## GitHub issues

Use `gh` to manage issues and specs in this repository. Read the issue and its comments with `gh issue view <number> --comments`. For a bare number, check `gh pr view <number>` first because pull requests and issues share a number sequence.

**PRs as a request surface: no.** Triage requests in GitHub Issues using the existing labels.

| Label | Meaning |
| --- | --- |
| `needs-triage` | Awaiting maintainer evaluation |
| `needs-info` | Waiting for the reporter |
| `ready-for-agent` | Fully specified for an unattended agent |
| `ready-for-human` | Requires human implementation |
| `wontfix` | Will not be actioned |

## Wayfinder

When using `/wayfinder`, track the work in GitHub Issues.

- Keep one map issue labeled `wayfinder:map` with Notes, Decisions-so-far and Fog sections. Link tickets as sub-issues. If sub-issues are unavailable, add the ticket to the map's task list and put `Part of #<map>` in the ticket.
- Label each ticket `wayfinder:research`, `wayfinder:prototype`, `wayfinder:grilling` or `wayfinder:task`.
- Use GitHub issue dependencies for blockers. Supply the blocker’s database ID and check `issue_dependencies_summary.blocked_by` for open blockers. If dependencies are unavailable, list blockers on a `Blocked by: #<n>` line in the ticket.
- Take the first open, unassigned ticket in map order with no open blockers. Claim it with `gh issue edit <number> --add-assignee @me` before making other changes.
- To resolve a ticket, comment with the answer, close it and link the result from the map’s Decisions-so-far section.
