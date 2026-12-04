# Sequence: split a branch into independent MRs that each target trunk

This is the Sequence path of the stacking-prs skill. A sequence is a set of PRs/MRs that all target trunk, where each one is safe to merge and deploy on its own, and the MRs open at the same time can merge in any order. Reviewers can work on all of them at once, and approvals survive because no MR changes its target. The router (`../SKILL.md`) has already run `stack.sh`, so its JSON (`forge`, `trunk`, `sequence`, `warnings`) is the input here. A branch that can't be cut into independent slices falls back to a stack, whole or for one dependent pair, and that part runs [Split](split.md) unchanged.

Nothing here touches git until the user approves the plan. Every rewrite gets a `backup/<branch>_<timestamp>` branch first, every push uses `--force-with-lease --force-if-includes`, and the user does the merging.

## Recommend a shape

Pick one of three shapes from the diff, say why in one line, and let the user confirm.

- **Sequence** is the default. Every slice targets trunk.
- **Hybrid** is a sequence where one pair truly can't stand alone, such as a migration and the code that reads the new column. That pair is a two-layer stack, and every other slice stays independent.
- **Stack** is for a branch that is mostly a dependency chain. Run [Split](split.md) from Step 3.

To choose, sort the diff into slices by [kind](#slice-kinds), then ask of each slice: does it build and pass its tests on trunk without any other slice? Judge this from imports, call sites and the diff alone, since nothing here touches git yet. If you can't tell, say so in the reason and mark the slice "unverified"; Build tests it on its own branch before anything is pushed. A slice that fails only because it needs one other slice makes that pair a stacked pair. The exception is wiring that calls code from this same split: it can't build on trunk until that code merges, so it isn't a stacked pair. It becomes a pending step, cut once those MRs merge. If every slice fails, the shape is a stack.

Say the reason in one line, for example "three slices each build on trunk alone, so a sequence" or "the service, its API and the client all need the schema, so a stack". Don't ask which shape the user wants before they've seen the reason.

## Slice kinds

A slice's kind sets its place in the order and the reason it's safe alone. Nothing enforces the order. Every MR open at the same time can merge in any order, and merging in order keeps each MR easy to review. The kinds follow the published branch-by-abstraction and parallel-change patterns.

| Order | Kind | What it holds | Safe alone because |
|---|---|---|---|
| 1 | `refactor` | Moves and renames with no behavior change | Nothing behaves differently |
| 2 | `dark-code` | New code nothing calls yet, with its tests | No caller exists, so nothing runs it |
| 3 | `expand` | A contract's new shape (a payload, an event, a shared table) added beside the old one | It's additive, and nothing reads or requires it yet |
| 4 | `wiring` | The new code switched on | It's behind a flag that is off by default. Pending when it calls code from this split, because it can't build on trunk until that code merges |
| 5 | `contract` | Dropping the old contract shape | Pending. Cut only after every reader has moved |
| 6 | `cleanup` | Removing the flag and its dead branches | Pending. Cut only after wiring has merged and been on |

Dark code's tests are its caller. That's the same exception as Split's [layer-boundary rule](split.md#0-self-containment-overrides-target-yields-to-hard-cap): a definition normally ships with a caller, and here the caller is the next slice up. Say so in the MR.

The first three are always cut at split time, and so is wiring that only touches code already on trunk. Wiring that calls code from this split, contract and cleanup start as pending rows, because cutting them now would be a stacked MR by another name and would go stale before the earlier steps merge. A pending wiring step is cut once every MR it calls has merged.

## Plan

Run Split's [preflight](split.md#step-1-pre-flight) and [analyze and goals](split.md#step-2-analyze-and-confirm-split-goals) first, with trunk as the base. Then sort the slices, run the dependency check, and show the plan. This replaces Split's Step 3 for a sequence.

One row per step, in order. A stacked pair nests under one step number as `a` and `b`. Pending rows go last, including wiring that calls code from this split ("cut after step N merges").

| Step | Kind | Branch | Weighted size | Targets | Safe alone because |
|---|---|---|---|---|---|
| 1 | refactor | `rename-payment-client` | 140 | trunk | no behavior change |
| 2a | expand | `refund-column` | 60 | trunk | additive column, nothing reads it yet |
| 2b | dark-code | `refund-service` | 310 | 2a's branch | merges after 2a |
| pending | wiring | none | none | trunk | cut after step 2b merges, because it calls `refund-service`. Behind `refund_v2`, default off |
| pending | cleanup | none | none | trunk | cut after the wiring step has merged |

Under the table, give the shape and its one-line reason. Then ask with AskUserQuestion, and nothing changes until the user picks:

- **Execute.** Build the plan as shown.
- **Regroup.** Move files between slices. Redo the dependency check and redraw the plan.
- **Rename.** Change branch names, then show the plan again.
- **Switch shape.** Go to a stack, or turn the sequence into a hybrid or back. Redraw the plan.
- **Cancel.** Stop. No branch was created.

Every changed file belongs to exactly one slice, because `extract.sh` copies a file's whole content, so a file named in two slices would carry both slices' edits into each. When one file holds changes of two kinds, keep the whole file in the later slice, so the earlier slice's part of it ships with the later one and the plan row says so. A stacked pair can't split the edits, because the file is copied whole. Never let wiring that sits outside a flag gate land in an earlier slice.

The weights come from `analyze.sh` and follow Split's targets. A slice over the hard cap gets split further by the same strategies.

## Flag gates

A wiring slice that turns on new behavior needs a gate, or it isn't safe alone. If the slice already checks a flag, name it in the plan and move on.

If it doesn't, find the repo's existing flag helper (search for how other code reads a flag, such as a `feature_enabled` or `is_flag_on` call, a flags module, or a config of flag names). Then propose the gate in the plan: the flag name, the check, and where it goes. On approval, add it as its own commit in the wiring MR, default off, using that helper. When the wiring is pending, the gate goes in when the MR is cut, after the code it calls has merged.

If you find no helper, say so and ask the user how to gate the behavior. Don't invent a flag system, and don't add anything on your own. A gated wiring slice also adds a pending cleanup row that names the flag.

## Cross-repo steps

When a slice changes a contract another repo reads or writes, add pending rows for that repo's changes, in the right order. Only this repo is built. The other rows are for the user to do.

The order depends on the change, so each row shows the rule it followed.

- **Add** a field or event: readers deploy first, then writers.
- **Remove** one: writers stop sending it first, then readers stop expecting it.

A fixed readers-first rule gets removals backwards, which is why the rule rides on every row.

| Order | Repo | Step | Rule |
|---|---|---|---|
| 1 | consumer | read `refund_reason` if present | add: readers first |
| 2 | this repo | write `refund_reason` | add: readers first |
| 3 | this repo | stop writing `reason_code` | removal: writers stop first |
| 4 | consumer | stop reading `reason_code` | removal: writers stop first |

Rows 2 and 3 are this repo's. Row 2 is an `expand` slice and row 3 is a pending `contract` step. The consumer's rows are pending and carry no marker, because they aren't MRs in this repo.

## Build

After approval, build each sequence slice that's cut at split time as its own branch cut from trunk, push it, and open it against trunk. Cut, gate and test every new slice first, and cut the existing MR's slice last ([step 7](#build)), because resetting the existing branch removes the full diff that `extract.sh` copies from.

Pending steps, including wiring that calls code from this split, aren't built now. They're cut later, as in [Cut pending wiring](#cut-pending-wiring).

1. **Cut the branch.** Pin the variables, then extract the slice's files. `extract.sh` makes `backup/<branch>_<timestamp>` first.

   ```bash
   TRUNK="<trunk from stack.sh>"
   "${CLAUDE_PLUGIN_ROOT}/skills/stacking-prs/scripts/extract.sh" \
     "<slice branch>" "$TRUNK" <file1> <file2> ...
   ```

   On conflicts, report the files, point to the backup, and don't auto-resolve.

   Name only files the plan assigns to this slice (see [Plan](#plan): every file belongs to exactly one slice). Then check the cut: `git diff --stat "$TRUNK"...<slice branch>` must list only this slice's planned files, and no wiring change outside a flag gate may appear in an earlier slice. If it lists more, stop and re-plan the file split.

   `extract.sh` creates the slice branch from trunk, commits the files, and switches back to the branch you started on, so run it from the branch that holds the full diff. It fails if the slice branch already exists.
2. **Add the flag-gate commit** to the wiring branch when the plan includes one.
3. **Test the slice alone.** Switch to the slice branch and run the repo's targeted tests there, then switch back. If a slice fails alone, stop before pushing, report it, and offer to re-plan that slice as a stacked pair.
4. **Push** each new slice with `git push -u <remote> <slice branch>`.
5. **Open each new slice against trunk, ready for review, not draft.** Write the [sequence header](#sequence-header) as the description. Sequence MRs open ready because nothing waits on a lower layer.

   ```bash
   gh pr create --base "$TRUNK" --head <slice branch> --title "<title>" --body-file <header file>
   glab mr create --source-branch <slice branch> --target-branch "$TRUNK" --title "<title>" --description "$(cat <header file>)"
   ```

   The first is GitHub and GHES, and the second is GitLab (add `--repo` for nested namespaces). Don't pass a draft flag.
6. **A stacked pair** runs [Split Steps 4 to 7](split.md#step-4-execute-one-split) for just those two branches. The first of the pair targets trunk and the second targets the first, and the second stays a draft until the first merges. Its description is still the sequence header, with `2a` and `2b` as the steps.
7. **The existing MR, cut last.** If the current branch already has an MR, it keeps its target and becomes the slice that holds most of its diff. Do this only after every other slice is cut, gated and tested, because the reset below removes the full diff from `<current>`. Cut the slice with `extract.sh` into a temporary branch from trunk (for example `<current>-slice`) and test it as in step 3. The temporary branch is never pushed and never gets its own MR, so steps 4 and 5 don't apply to it. Once `backup/<current>_<timestamp>` exists, point the existing branch at the slice:

   ```bash
   git switch <current>
   git reset --hard <current>-slice
   git branch -D <current>-slice
   git push --force-with-lease --force-if-includes <remote> <current>
   git diff --stat "$TRUNK"...<current>
   ```

   The diff stat should list only that slice's files. The backup from `extract.sh`'s first run stays as the recovery point for the full diff. Don't use the `--onto <slice>` rebase from [Split](split.md) here, because sequence slices never sit on each other and the MR would end up depending on an extracted branch. The existing MR gets the sequence header and is marked ready unless it is the second half of a stacked pair, which stays a draft.

The marker `id` is the slug of the original branch name: lowercased, each run of characters outside `[a-z0-9]` turned into `-`, and trimmed to 64 characters. Every MR in the sequence uses the same one.

Once every number exists, refresh every header, because the first MRs were written before the later ones had numbers.

## Sequence header

Every MR in a sequence carries this header as its description, in place of the stack header. Split writes it, and Manage and Land refresh it.

```
<!-- stacking-prs:sequence id=<id> step=<step> kind=<kind> -->
## Sequence
| Step | Kind | MR | Safe alone because |
(one row per step, pending steps included, this MR's row bold)
## This MR
Kind: <kind>. Safe alone because: <reason>.
## Pending
- <step>: <what>, <repo or "this repo">, <ordering rule if cross-repo>
(or "None")
```

The marker line is an HTML comment and must match this expression exactly, because `stack.sh` reads it to find the other MRs in the sequence:

```
<!-- stacking-prs:sequence id=([a-z0-9][a-z0-9-]{2,63}) step=([0-9]+[a-z]?) kind=(refactor|dark-code|expand|wiring|contract|cleanup) -->
```

`step` is the step's place in the plan, and a stacked pair shares a number with `a` and `b`. Pending steps aren't MRs and carry no marker. Keep one marker per description. A malformed one counts as none, so the next run treats the MR as a lone MR.

When a description already has text, keep it. Replace only the header block so human edits survive a refresh.

## Manage a sequence

When Step 0 shows a `sequence`, the router has printed the map and the user picked Manage. Work on one MR at a time. Nothing else moves.

**A review fix is a commit on that one MR's branch.** Check `git status --porcelain` first and stop if it prints anything. Show the plan, get approval, then commit on that branch and push it. Don't touch the other branches.

**When trunk has moved, rebase that branch alone on trunk.** Show the plan and get approval first, since nothing touches git before that. Then run `git fetch <remote>`, make `backup/<branch>_<timestamp>`, run `git rebase <remote>/<trunk>` on the branch, using the freshly fetched ref, and push with `--force-with-lease --force-if-includes`. On a conflict, abort, report the files, point to the backup, and don't auto-resolve. The other MRs target trunk too, so they don't need the rebase and are left alone.

**Half of a stacked pair** uses [Manage](manage.md) for that pair, as written.

## Land a sequence

The user merges. The skill never runs a merge command, and it checks before the merge and syncs after. Any MR open at the same time can be merged first, so run the checks on whichever one the user picks.

Run today's [pre-merge checks](land.md#pre-merge-checks-on-the-bottom-pr) on that MR: CI, review, up to date and not a draft. In place of the bottom check, require `base == trunk`. List every blocker in one message and stop. The second half of a stacked pair isn't ready until its first half has merged, so send that to [Land](land.md) instead.

When the checks pass, say the MR is ready. If an earlier step is still open, add a warning that this merges before it, for example "MR 3 (wiring) merges before MR 2 (dark code)". The warning doesn't block. The user decides.

After the user says it merged:

1. Fetch and re-read with `stack.sh`.
2. Refresh the sequence map in every remaining header, with the merged row marked, so the headers stay true. Show the plan and get approval before editing.
3. Delete the merged local branch only if its tip equals the merged head, as in [Land's step 6](land.md#classic-stack-github-ghes-gitlab). Compare `git rev-parse <branch>` with the merged PR's head. If they differ, keep the branch and tell the user. When they match, run `git branch -D <branch>`, which is expected after a squash merge. Keep `backup/*` branches.

### Cut pending wiring

When the sequence map shows that every MR a pending wiring step calls has merged, offer to cut it. While any of those MRs is still open, don't offer it. On approval, cut the wiring from fresh trunk with its [flag gate](#flag-gates) as its own commit, default off. Test it alone on trunk, then open it against trunk, ready for review, with the [sequence header](#sequence-header). Pending wiring is the last step before cleanup, so cleanup waits for it.

## Offer flag cleanup

Offer to cut the cleanup MR once every step cut in this repo has merged: refactor, dark code, expand, wiring, and both halves of any stacked pair. Wiring counts once it has been cut and merged. A wiring step that is still pending blocks the offer, because the flag isn't wired yet. Pending `contract` steps and other repos' pending rows don't block the offer. In the offer, ask the user to confirm the flag has been fully on in production long enough to trust it, and cut nothing until they confirm. Don't infer that from the merges. Say what the cleanup holds before asking to proceed.

The plan names the flag, the files that check it, and every other place that reads it, including other repos. After approval, cut one MR from fresh trunk that removes the flag checks and the dead branches they guard, with the [sequence header](#sequence-header) and `kind=cleanup`. It targets trunk and opens ready, as in [Build](#build). The extra readers go in the description as a list, so a reviewer can check none is missed.

Deleting the flag record while code still reads it makes the flag service return its default, so removing the record comes last. Remind the user to delete it in the flag service after this MR deploys.

A pending `contract` step is cut the same way, once every reader of the old shape has moved.
