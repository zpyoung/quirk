# Logic spec: independent MR sequences in quirk:stacking-prs

## Status & amendments

**Status**: Approved · Tech spec: authored (`tech.md`; tier gate fired: crosses script and docs, >3 files)

**Amendments:**
- 2026-12-04: A scratch-repo dry run showed a wiring slice can't build on trunk before the code it calls has merged, because the import fails before any flag is read. The user chose: wiring that calls code from the same split is a pending step, cut and opened once those MRs merge, the same way cleanup is. Wiring that only touches code already on trunk is still cut at split time. "Any order" now holds for the MRs open at the same time. The conceptual model, SC-1, SC-2, SC-6 and SC-8 are amended to match, and SC-10 is new.

quirk:stacking-prs learns a second way to split a large branch. Besides a stack, where each PR/MR targets the one below it, the skill can now produce a **sequence**, where every MR targets trunk and is safe to merge and deploy on its own, in any order among the MRs open at the same time. Reviewers can then work on every MR at once, and approvals survive because no MR ever changes its target. Split leads with a sequence and falls back to a stack, whole or just for a dependent pair, when the diff can't be cut into independent slices.

## Conceptual model

The skill splits a branch into one of three **shapes**. It recommends one from the diff and the user confirms it.

- **Sequence**, the default. Every MR targets trunk and carries a reason it's safe alone.
- **Hybrid.** A sequence in which one pair that truly can't stand alone, such as a migration and the code that needs it, is a two-layer stack. The stack half runs today's flow unchanged.
- **Stack.** Today's flow, chosen when most of the branch is a dependency chain.

A sequence is ordered, but nothing enforces the order. Each slice's **kind** fixes its place:

1. **Refactor.** Moves and renames with no behavior change.
2. **Dark code.** New code nothing calls yet, shipped with its tests. The tests act as the caller. Split already allows this exception at a layer boundary.
3. **Expand.** A contract's new shape (a payload, an event or a shared table) added alongside the old one.
4. **Wiring.** The new code switched on behind a flag that is off by default. Wiring that calls code from the same split starts as a pending step and is cut once that code has merged, because it can't build on trunk before then.
5. **Contract** and **Cleanup.** Dropping the old contract shape and removing the flag. Neither can be cut at split time, so both start as pending steps.

Every MR open at the same time can merge in any order. Merging in order is what keeps each MR easy to review. These kinds follow the published branch-by-abstraction and parallel-change patterns.

The skill keeps its name, `stacking-prs`. Its description and trigger evals widen to cover phrasing like "split this into independent MRs" and "MRs that each target main".

## Data flow

1. Split's preflight, `analyze.sh` and the split-goals confirmation run as they do today.
2. The skill sorts the diff into slices by kind and checks each slice for dependencies: does it build and pass tests on trunk without any other slice?
3. From that check it recommends a shape, with one line of reason, and draws the plan.
4. The user approves, regroups, renames, switches shape or cancels. Nothing touches git before approval.
5. Each sequence slice becomes a branch cut from trunk and is opened as an MR against trunk, ready for review. A stacked pair runs today's Split steps for just those two branches.
6. Every MR gets a **sequence header**: the map of all steps, this MR's kind and safe-alone reason, the pending steps, and a hidden marker.
7. Later, Step 0 reads the marker from the current MR, finds the other MRs that carry it, and prints a sequence map. Manage and Land then work on one MR at a time.

## Key decisions and rationale

- **The skill leads with a sequence and falls back to a stack.** Stacked MRs on GitLab and GHES are always classic, so a merge out of order squashes into the wrong branch, and a child retargets only when its parent's source branch was deleted. A sequence avoids both problems and lets reviewers work in parallel.
- **The skill recommends and the user confirms.** The diff decides whether slices can stand alone, so the user picks after seeing the reason rather than before.
- **Hybrid plans are allowed.** Stacking only the pair that can't stand alone keeps the other MRs independent. Folding the pair into one MR would make it larger for no gain.
- **The safe-alone proof is the stated reason plus CI.** Every MR targets trunk, so its own CI already runs against trunk. The header says why it's safe, and the reviewer checks that claim.
- **Missing flags are proposed, not demanded.** When wiring turns on behavior with no gate, the plan names the check and where it goes. On approval it's added as its own commit in the wiring MR, default off, using the repo's existing flag helper. If no helper can be found, the skill says so and asks.
- **Plans cross repos, but building stays in this repo.** A single feature branch rarely holds the other repos' changes, so the skill lists their MRs as pending steps in the right order and leaves building them to the user.
- **Deploy order is decided per change, and each step shows the rule it followed.** When a field or event is added, readers deploy before writers. When one is removed, writers stop sending it before readers stop expecting it. A fixed readers-first rule gets removals backwards.
- **The skill recognizes a sequence later from a marker in the MR description.** Without it, an MR targeting trunk looks like a lone MR, and Step 0 would start a fresh Split.
- **Flag cleanup is listed last and cut only after the earlier steps merge.** A cleanup MR cut at split time would be a stacked MR by another name and would go stale.
- **Existing stack flows don't change.** Picking a stack, or a stacked pair inside a hybrid, runs today's Split, Manage and Land unchanged.

## Behavior and scenarios

1. **SC-1: a branch that slices cleanly becomes a sequence**
   - **Given** a feature branch with a rename, a new service plus its tests, and a call site that uses the service
   - **When** the user runs the skill and Split plans the branch
   - **Then** the plan is a sequence of two MRs, each targeting trunk with its kind and safe-alone reason, followed by a pending wiring step (it calls `RefundService`, which isn't on trunk yet) and a pending cleanup step for the flag the wiring will add. After approval, the two MRs are opened against trunk and ready for review.
   - **Data before:** **Feature branch**: 1,100 weighted lines*; rename of `PaymentClient`; new `RefundService` with tests; checkout calls `RefundService`
   - **Walkthrough:**
     1. The skill sorts the rename as a refactor, `RefundService` and its tests as dark code, and the checkout call as wiring.
     2. The refactor and the dark code each build and test on trunk alone. The wiring imports `RefundService`, so it can't build until the dark code merges. ✓ shape: sequence, wiring pending
     3. The user approves the plan, including the flag gate the wiring will carry.
   - **Data after:** **MR 1 (refactor)**: ✓ targets trunk, "no behavior change"; **MR 2 (dark code)**: ✓ targets trunk, "no callers yet"; **Wiring**: pending, cut after MR 2 merges, behind `refund_v2`*, default off; **Cleanup**: pending, flag `refund_v2`*

2. **SC-2: a dependent pair becomes a stack inside the plan**
   - **Given** a branch where a migration adds a column and new code reads it
   - **When** Split checks dependencies
   - **Then** the code slice fails to build or test on trunk without the migration. The plan shows those two as a stacked pair, nested in the sequence, and the pair runs today's Split Steps 4-7. Every other slice stays independent.
   - **Plan view:**

     | Step | Kind | Targets | Safe alone because |
     |---|---|---|---|
     | 1 | Refactor | trunk | no behavior change |
     | 2a | Expand (migration) | trunk | additive column, nothing reads it yet |
     | 2b | Dark code | step 2a's branch (stacked) | merges after 2a |
     | Pending | Wiring | trunk | cut after 2b merges; behind flag, default off |
     | Pending | Cleanup | trunk | cut after the wiring merges |

3. **SC-3: everything depends on everything**
   - **Given** a branch whose slices all fail the stand-alone check
   - **When** Split plans
   - **Then** the recommended shape is a stack, with one line saying why a sequence wasn't possible. The rest is today's flow.

4. **SC-4: wiring with no flag**
   - **Given** a wiring slice that turns on new behavior with no gate, in a repo that has a flag helper
   - **When** the plan is drawn
   - **Then** the plan names the flag check, its location, and the flag name. On approval it's added as a separate commit in the wiring MR, default off. With no flag helper found, the skill says so and asks the user how to gate it, and adds nothing on its own.

5. **SC-5: a contract change that another repo reads**
   - **Given** a slice that adds a field to an event another repo consumes, and a later step that removes the old field
   - **When** the plan is drawn
   - **Then** pending rows for the other repo are added. The consumer's read of the new field comes before this repo writes it, and this repo stops writing the old field before the consumer stops reading it. Each row names the rule it followed. Only this repo's MRs are built.
   - **Plan view:**

     | Order | Repo | Step | Rule |
     |---|---|---|---|
     | 1 | consumer* | read `refund_reason`* if present | add: readers first |
     | 2 | this repo | write `refund_reason`* | add: readers first |
     | 3 | this repo | stop writing `reason_code`* | removal: writers stop first |
     | 4 | consumer* | stop reading `reason_code`* | removal: writers stop first |

6. **SC-6: coming back to a sequence**
   - **Given** a sequence of two MRs, a pending wiring step and a pending cleanup step, with the user checked out on MR 2's branch
   - **When** the user runs the skill
   - **Then** Step 0 prints the sequence map, never "not in a stack". The router offers Manage, Land, or Split this MR further.
   - **Sequence map:**

     | Step | Kind | MR | State | CI | Review |
     |---|---|---|---|---|---|
     | 1 | Refactor | !101* | merged | pass | approved |
     | 2 (current) | Dark code | !102* | open | pass | review required |
     | Pending | Wiring | none | not cut | none | none |
     | Pending | Cleanup | none | not cut | none | none |

7. **SC-7: a review fix on one MR**
   - **Given** a sequence where a reviewer asks for a change on MR 2
   - **When** the user picks Manage
   - **Then** the fix is a commit on MR 2's branch only. When trunk has moved, that branch alone is rebased on trunk, with a backup and a lease push. No other MR moves. A fix on one half of a stacked pair uses today's Manage flow for that pair.

8. **SC-8: landing out of order**
   - **Given** MR 2 (dark code) passes every check and MR 1 (refactor) is still open
   - **When** the user picks Land for MR 2
   - **Then** the skill runs today's pre-merge checks, with "targets trunk" in place of the bottom check, reports MR 2 ready, and adds a non-blocking warning that it merges before the refactor. The user merges it. Afterward, the skill refreshes the map in every remaining header and deletes the merged local branch under today's tip check.

9. **SC-9: offering flag cleanup**
   - **Given** a sequence where every step except the pending cleanup has merged
   - **When** the user runs the skill
   - **Then** the skill offers to cut the cleanup MR. On approval, the MR removes the flag checks and dead branches, targets trunk, and lists every other place the flag is read. It reminds the user to remove the flag record in the flag service after the MR deploys.

10. **SC-10: cutting pending wiring**
   - **Given** a sequence whose pending wiring step calls code from MR 2, and MR 2 has merged
   - **When** the user runs the skill
   - **Then** the sequence map shows the wiring step as ready to cut, and the skill offers to cut it. On approval, the wiring is cut from fresh trunk with its flag gate (default off), tested alone on trunk, and opened against trunk ready for review, with the sequence header. While MR 2 is still open, the skill doesn't offer it.

## Scope and non-goals

**Changes:**

- a new reference file for the sequence path
- in Split, the shape recommendation at the plan. Off-ramp (F) goes, because it's now the main path, and the Common Mistakes and *Why Stacked* rows are reworded so they name progressive snapshot PRs, not independent ones
- in the router, the opening definition, the description, and the router rows. A note limits the draft-until-bottom rule to stacks
- sequence detection in Step 0
- a short sequence section in Manage and in Land
- new trigger evals

**Unchanged:** every stack flow, how the scripts behave on stacks, the weights and goals, and the no-merge, backup and lease-push rules.

**Non-goals:**

- building MRs in other repos
- cutting cleanup or contract MRs at split time
- tracking how old a flag is or when it expires
- merging in order on the user's behalf
- naming where the idea came from. The skill text cites only the published patterns.

**Done when:**

- the existing trigger evals and the new sequence phrasing evals all pass
- a dry run on a sample branch in a scratch repo produces a sequence where every MR targets trunk and builds and passes tests alone against trunk

This is a skill edit, so implementation follows quirk:writing-skills.

## Decisions Locked

**Mode**
- Scope: Split plans and builds sequences. Manage and Land learn just enough to work one MR at a time.
- Default shape: sequence first, stack as fallback.
- Choosing: the skill recommends from the diff and the user confirms.
- Name: keep `stacking-prs` and broaden the description and trigger evals.

**Slicing**
- Slice kinds, in order: refactor, dark code, expand, wiring, then pending contract and cleanup.
- Safe-alone proof: a stated reason in each MR header, plus CI against trunk.
- A slice that can't stand alone: stack just that pair. Hybrid plans are fine.
- Missing flag: propose a gate and add it as its own commit on approval, default off, using the repo's flag helper.

**Cross-repo**
- Reach: plan across repos, build only in this one.
- Deploy order: per change, with the rule shown.

**Manage and Land**
- Existing sequences: recognized from a header marker and shown as a sequence map.
- Flag cleanup: listed last, offered once every other step has merged.

**Coverage**
- Success: trigger evals plus a scratch-repo dry run.
- Stack flows: unchanged.
- Attribution: describe the practice and cite published patterns, with no names or Slack link.
- Structure: a new reference file for sequences. `split.md` keeps the stack steps and gains the shape pick.

## Industry Insights

- Each change should leave trunk releasable, and toggles keep unfinished work latent while trunk stays shippable ([Hodgson, Feature Toggles](https://martinfowler.com/articles/feature-toggles.html); [Branch by Abstraction](https://trunkbaseddevelopment.com/branch-by-abstraction/)).
- Branch by abstraction already orders the work as add, build dark, flip in a tiny change, then remove the old path and the switch. That's the slice-kind order.
- Parallel change splits a contract change into expand, migrate and contract, and teams most often skip the contract step ([Fowler, Parallel Change](https://martinfowler.com/bliki/ParallelChange.html)). That's why contract is listed as a pending step.
- Reader-first ordering holds for additive changes, but sources disagree when a field is removed, so the order has to come from the kind of change ([Conduktor](https://www.conduktor.io/glossary/schema-registry-and-schema-management); [OneUptime](https://oneuptime.com/blog/post/2026-01-30-kafka-schema-registry-evolution/view)).
- A release toggle should get its removal task when it's created and shouldn't outlive a week or two. Deleting the flag record while code still reads it makes the SDK fall back to a default ([Hodgson](https://martinfowler.com/articles/feature-toggles.html); [Featureflip](https://featureflip.io/blog/feature-flag-cleanup/)).
- GitLab retargets a child MR only when the merged parent's source branch is deleted. Older docs say approvals reset when the target changes ([GitLab stacked diffs](https://docs.gitlab.com/user/project/merge_requests/stacked_diffs/); [gitlab#199795](https://gitlab.com/gitlab-org/gitlab/-/issues/199795)).
- Stacks fit dependent work, and independent pieces are better as separate PRs off trunk ([Pragmatic Engineer, Stacked Diffs](https://newsletter.pragmaticengineer.com/p/stacked-diffs)).
- Per-option research for the structure choice wasn't run, because it's a file-layout decision inside this skill.

## Deferred Ideas

- `[tech-spec]` How the hidden marker is encoded and how `stack.sh` finds sibling MRs without listing every MR description.
- `[tech-spec]` How the dependency check runs: building each slice on trunk locally versus reasoning from imports and call sites.
- `[tech-spec]` How the repo's flag helper is found.
- Tracking flag age and expiry, and nudging when cleanup is overdue.
- Building other repos' MRs from a coordinated set of branches.

## Glossary

- **Sequence:** the MRs from one split, all targeting trunk, each one independently safe.
- **Shape:** sequence, hybrid or stack.
- **Slice kind:** refactor, dark code, expand, wiring, contract or cleanup. It sets the slice's place in the order and its safe-alone reason.
- **Safe-alone reason:** one line in an MR's header saying why it can merge and deploy alone.
- **Sequence header:** the header every MR in a sequence carries in place of the stack header. It holds the map, this MR's kind and reason, the pending steps, and the hidden marker.
- **Pending step:** a planned MR that hasn't been cut yet, such as cleanup, contract, or another repo's change.
- **Stacked pair:** two slices inside a hybrid plan where the second targets the first.
