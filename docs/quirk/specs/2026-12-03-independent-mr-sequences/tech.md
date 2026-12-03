# Tech spec: independent MR sequences in quirk:stacking-prs

**Status**: Approved · Logic spec: [logic.md](logic.md)

## Architecture

All paths are relative to the repo root. The skill lives in `skills/stacking-prs/`:

- `SKILL.md` is the router: frontmatter, Step 0 detection, phase pick, rules, modes, scripts. Tests cap its body under 150 lines.
- `references/split.md`, `references/manage.md` and `references/land.md` each hold one phase.
- `references/sequence.md` is **new**. It holds the sequence path: slicing by kind, shape recommendation, plan format, flag gates, cross-repo order, build, the sequence header, and working on an existing sequence.
- `scripts/stack.sh` does read-only detection and gains a `sequence` field.
- `evals/trigger-evals.json` holds the trigger evals.

Tests live in `tests/test_stacking_prs_skill.py` (docs and evals) and `tests/test_stacking_prs_stack.py` (stack.sh, with forge stubs from `tests/stacking_prs_stubs.py`).

The file name is `sequence.md` rather than the `independent.md` named during brainstorming, because "sequence" is the logic spec's glossary term. Back-links: [Conceptual model](logic.md#conceptual-model) and [Scope and non-goals](logic.md#scope-and-non-goals).

## Contracts & interfaces

### The sequence marker in MR descriptions

Back-links: [Data flow](logic.md#data-flow) step 6, and SC-6.

Every MR in a sequence carries exactly one marker line, an HTML comment, anywhere in its description:

REGEX: `<!-- stacking-prs:sequence id=([a-z0-9][a-z0-9-]{2,63}) step=([0-9]+[a-z]?) kind=(refactor|dark-code|expand|wiring|contract|cleanup) -->`

- `id` is shared by every MR in one sequence. Split picks the slug at build time from the original branch name, lowercased, with every run of characters outside `[a-z0-9]` turned into `-`, and trimmed to 64 characters.
- `step` is the step's place in the plan's order. The two halves of a stacked pair use the same number with `a` and `b`, so it's `2a` and `2b` in SC-2.
- `kind` is the slice kind.

Pending steps aren't MRs, so they carry no marker. They appear only in the human-readable header.

### stack.sh `sequence` field

Back-link: SC-6.

`stack.sh` output gains one top-level key, `sequence`, which is always present. Every existing key is unchanged, and `schema` stays `1`.

SCHEMA:
```
sequence: null | {
  id: string,
  members: [ {                      # sorted by step: numeric part, then letter
    step: string, kind: string, number: int, url: string|null, branch: string,
    state: "open" | "draft" | "merged",
    base: string, ci: string, review: string,   # merged rows: ci/review "unknown"
    is_current: bool
  } ]
}
```

- **Precondition:** forge mode (`github`, `ghes` or `gitlab`) and listings that succeeded.
- **Postcondition:** `sequence` is non-null exactly when an open or merged PR/MR whose head is `current_branch` carries a valid marker. `members` then holds every open or merged PR/MR in the listings with the same `id`, including the current one.
- **Error behavior:** a malformed marker counts as no marker. Local mode and a failed listing give `sequence: null`, with the existing `forge_unavailable` warning when it applies. A capped listing keeps the existing cap note.
- **Fetch change:** GitHub adds `body` to both `gh pr list` `--json` field lists, appended at the end. GitLab already returns `description`. The normalizers add `seq: {id, step, kind} | null`, parsed from the body or description, and drop the raw body.
- **Read-only:** no new forge calls and no writes. The existing invariant in the header comment holds.

### Router behavior

Back-links: SC-6 and [Key decisions](logic.md#key-decisions-and-rationale).

- When `sequence` is non-null, Step 0 prints the sequence map instead of the stack map. The map has one row per member, then the pending steps read from the current MR's header.
- The phase pick gains a row above "`in_stack` is false". For a non-null `sequence`, the skill asks Manage, Land, or Split this MR further, and doesn't route to Split automatically.
- The `merged_parents` and `broken_chain` row still comes first, so a broken stacked pair inside a hybrid still goes to Land's post-merge sync.
- The rule "Draft until it's the bottom" says it applies to stacks. Sequence MRs open ready for review.

## Data models / schemas

The sequence header is the MR description block that replaces the stack header. Split's sequence path writes it, and Land and Manage refresh it.

SCHEMA (markdown sections, in order):
```
<!-- stacking-prs:sequence id=<id> step=<step> kind=<kind> -->
## Sequence
| Step | Kind | MR | Safe alone because |     # one row per step incl. pending; current row bold
## This MR
Kind: <kind>. Safe alone because: <reason>.
## Pending
- <step>: <what>, <repo or "this repo">, <ordering rule if cross-repo>   # or "None"
```

## DO-NOT-CHANGE fences

- **The stack chain-walk logic in `stack.sh`** (`build_pr_chain`, `parent_of`, `build_local_chain` and the layer and warning jq). The logic spec locks stack flows as unchanged, and `tests/test_stacking_prs_stack.py` pins this behavior. The only allowed edits are additive: the `body` field, the `seq` normalization, and the new `sequence` key.
- **`restack.sh`, `extract.sh`, `analyze.sh` and `weigh.awk`.** Sequence build reuses `extract.sh` as it is, and nothing else needs these scripts to change.
- **The stack step text in `split.md` Steps 4-7, `manage.md` and `land.md`.** Stack flows are locked as unchanged. Only additions are allowed, plus the rows the logic spec names: off-ramp (F), the Common Mistakes row on targeting main, and the *Why Stacked* framing.

## Always / Ask / Never

- **Always:**
  - Keep every existing test green.
  - Keep `SKILL.md`'s body under 150 lines.
  - Start the description with "Use when" and keep it to 1,024 characters or fewer.
  - Make every relative link resolve.
  - Use `--force-with-lease --force-if-includes` for any force-push in the new text; a first push of a new branch is a plain `git push -u`.
  - Get approval before the first git write, in every sequence flow.
  - Make a backup branch before any rewrite.
- **Ask:** nothing at build time. The design is locked.
- **Never:**
  - add a `gh`/`glab` merge command, except on a "never" line, as the existing test requires
  - name the person or the Slack thread the idea came from
  - add forge writes to `stack.sh`
  - cut cleanup or contract MRs at split time

## Cross-cutting

- **Rollback:** every change is docs, evals, or an additive key in a read-only script, so a revert restores the old behavior.
- **Performance:** adding `body` to the GitHub listings enlarges the payload, but the caps (200 open, 100 merged) stay the same.

## Testing strategy

- `tests/test_stacking_prs_stack.py`:
  - Update the test that asserts the exact `--json` field lists, around line 447, to include `body`.
  - Add tests for a GitHub sequence: the current PR has a marker, and two open siblings plus one merged sibling share it. Check the members, the order, `is_current`, and the merged state.
  - Add the same case for GitLab, reading the marker from `description`.
  - Check that `sequence` is null when there's no marker, when the marker is malformed, and in local mode.
  - Check that adding `sequence` leaves every existing key unchanged on a stack fixture.
- `tests/test_stacking_prs_skill.py`:
  - `SKILL.md` links `references/sequence.md`.
  - The description mentions independent MRs.
  - `split.md` no longer offers off-ramp (F) as "not built by this skill".
  - `sequence.md` states the marker regex literally and contains the four kinds that can be cut at split time.
  - The draft-until-bottom rule is scoped to stacks.
  - Trigger evals contain at least two sequence-phrased positives and stay balanced.
- **Targeted command:** `python3 -m pytest -q tests/test_stacking_prs_skill.py tests/test_stacking_prs_stack.py`.
- **Dry run** (the logic spec's done-when): a scratch repo with a sample branch, walked through `sequence.md` by hand at the final review. A pytest can't exercise model behavior, so this isn't a unit test.

## Non-goals

- Changing `extract.sh` to cut from trunk. It already takes a target base.
- A sequence-aware restack script. Manage's sequence fix is a plain rebase of one branch, documented in prose.
- Flag-helper discovery heuristics in a script. Finding the helper is the model's job, guided by prose in `sequence.md`.
