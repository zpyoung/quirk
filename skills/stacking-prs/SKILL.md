---
name: stacking-prs
description: Use when splitting a large branch into smaller PRs/MRs, either a stack or independent MRs that each target main or trunk and can merge alone, and those open at the same time can merge in any order. Also use when managing or updating an existing stack or sequence (review feedback on a lower PR, trunk moved, a broken chain), or when landing or merging one and syncing the rest after a merge. Also use when a reviewer asks to "make this PR smaller" or the user invokes /stacking-prs.
---

# Stacking PRs/MRs: split, manage, land

A stack is a chain of PRs/MRs where each one except the bottom targets the one below it. A sequence is a set where every PR/MR targets trunk and is safe to merge alone, and the ones open at the same time can merge in any order. This skill covers the whole life of both, including stacks it didn't create. This file picks the phase and holds the rules every phase obeys. Each phase has its own reference file, so read only the one you're in.

**Announce:** "I'm using the stacking-prs skill to <split this branch | manage this stack or sequence | land this stack or sequence>."

## Step 0: detect

Run detection first and show the result. It only reads. It never fetches, checks out, pushes, or changes the forge.

```bash
"${CLAUDE_PLUGIN_ROOT}/skills/stacking-prs/scripts/stack.sh"
```

It prints JSON: `forge` (`github`, `ghes`, `gitlab`, `none`), `mode` (`native`, `classic`, `local`), `in_stack`, `trunk`, `native_available`, `gh_stack_installed`, `layers[]`, `merged_parents[]`, `warnings[]`, and `sequence`. `sequence` is always present: `null`, or `{id, members[]}` when the current MR's header marks it as part of a sequence. If the forge CLI is missing or its PR/MR listing fails, it falls back to `local` mode with a `forge_unavailable` warning and still exits 0. It exits 1 only for a usage error, a non-repo, a detached HEAD, or no `jq`. Read the error and stop.

When `sequence` is non-null, print a sequence map instead: members in step order with kind, PR/MR, state, CI, review, and the current one marked, then the pending steps read from the current MR's header, pending wiring included. Otherwise, when `in_stack` is true, print the stack map before asking anything. List layers bottom first, mark the current one, and show each layer's PR, state, CI, review, and whether it's behind its parent. Mention every warning that applies:

| Warning | Say |
|---|---|
| `forge_unavailable` | Some forge data couldn't be read, and the message says which. A listing that hit its cap can hide a layer or a merged parent |
| `broken_chain` | A PR targets a merged branch or a missing one. Repair is in Land's post-merge sync |
| `branched_stack` | Two PRs share a base, so the map stops at the fork |
| `deep_stack` | More than 4 layers. Practitioners report 3-4 as the practical limit |
| `gitlab_retarget_cap`, `gitlab_mixed_authors` | GitLab retargets only up to 4 open MRs, and its stack view stops at the first MR by a different author |
| `cross_fork` | A cross-fork stack can't be native |
| `ci_filter` | A workflow filter will skip CI on layers above the bottom |
| `layer_in_other_worktree` | A layer is checked out elsewhere, which blocks a rebase |

## Pick the phase

Check the rows in order and take the first that matches.

| What Step 0 shows | Do |
|---|---|
| `merged_parents` is non-empty, or `broken_chain` is present | Flag the merged or missing parent and offer [Land's post-merge sync](references/land.md#post-merge-sync). With `layers: []`, that's its [merged anchor with several open children](references/land.md#merged-anchor-with-several-open-children) case. Don't start Split |
| `sequence` is non-null | Ask with AskUserQuestion: Manage, Land, or Split this MR further. Don't route to Split on your own. Manage and Land follow [manage a sequence](references/sequence.md#manage-a-sequence) and [land a sequence](references/sequence.md#land-a-sequence) |
| `in_stack` is false: one PR to trunk, or no PR, and no stacked branches | Say "not in a stack" and start [split](references/split.md) without asking |
| `in_stack` is true, `mode` is `native` or `classic` | Ask with AskUserQuestion: Manage, Land, or Split this layer further. For a layer with others above it, [split](references/split.md#split-this-layer-further-restack-the-layers-above-it) restacks them afterward. Nothing changes until the user picks |
| `mode` is `local` | Offer Manage or Split. Don't offer Land, because nothing is pushed and nothing can merge |

If the user already named the job ("address this review comment", "merge the stack one PR at a time", "PR 1 merged, what now", "split this up"), show the map and go straight to that phase. A merge request goes to Land even when only the final PR remains.

A native stack needs the `gh stack` extension for Manage and Land. If `mode` is `native` and `gh_stack_installed` is false, stop before any git write, even when the user named the phase. Ask them to run `gh extension install github/gh-stack`, then rerun Step 0. Don't fall back to the classic flow on a native stack.

- [Split](references/split.md): cut one large branch. It recommends a sequence, a hybrid, or a stack. Includes the off-ramps for deep stacks and small diffs, the CI-filter preflight, and native registration.
- [Sequence](references/sequence.md): independent MRs that each target trunk. The default Split shape. Covers the plan, flag gates, the sequence header, and managing and landing a sequence.
- [Manage](references/manage.md): apply feedback to a lower layer, restack onto moved trunk, and handle layers checked out in other worktrees.
- [Land](references/land.md): check readiness, merge when asked, then sync after the forge confirms the merge.

## Rules every phase obeys

- **Stay within the approved scope.** A direct request approves the operation it describes. Show the plan and ask before additional writes.
- **Back up before rewriting history.** Every rewrite makes a `backup/<branch>_<timestamp>` branch first. Backups stay local and are never pushed.
- **Force-push safely.** Use `--force-with-lease --force-if-includes`, never a bare `--force`.
- **Merge only on request.** Follow [merge authorization](references/land.md#merge-authorization) for stacks and sequences. Asking for status, a rebase, or a push does not authorize a merge.
- **Draft until it's the bottom.** Applies to stacks only: non-bottom PRs stay in draft, and only the current bottom is marked ready. Sequence MRs open ready for review.

## Modes

- **Native:** a GitHub stack registered with GitHub's stacked PRs. GitHub draws the map, rebases after a merge, and runs CI against the stack base. Use `gh stack` for the work.
- **Classic:** PRs/MRs whose bases chain, with no native registration. The skill does the rebase and retarget work itself. Every GitLab stack and every GHES stack is classic.
- **Local:** branches chained in git ancestry, nothing pushed yet.

- **Sequence:** every PR/MR targets trunk, so none is a stack layer. It's recorded in each MR's sequence header, not in git ancestry.

## Scripts

All are under `${CLAUDE_PLUGIN_ROOT}/skills/stacking-prs/scripts/`.

- `stack.sh [--branch <b>] [--trunk <t>] [--remote <r>]` reads the stack. `stack.sh --check-ci <base>...` checks which workflows would skip the planned bases.
- `restack.sh --branch <b> --onto <base> --old-tip <sha> [--pr <n>] [--no-push]` replays one layer onto a new base, with a backup, a lease push, and a retarget. Land and Manage use it.
- `analyze.sh` and `extract.sh` weigh a branch and extract a slice of it. Split uses them. The config files are `~/.quirk/stacking-prs.json` and `<repo>/.quirk/stacking-prs.json`.

## Integration

- `using-git-worktrees` — stage splits in isolated worktrees
- `finishing-a-development-branch` — once the bottom merges and the stack collapses
