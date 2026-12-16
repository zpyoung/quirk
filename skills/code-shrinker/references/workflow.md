# Code Shrinker Workflow Reference

## Contents

- [Target Resolution](#target-resolution)
- [Stage 1: Map & Audit](#stage-1-map--audit)
- [Stage 2: Scope Gate](#stage-2-scope-gate)
- [Stage 3: Freeze Behavioral Checks](#stage-3-freeze-behavioral-checks)
- [Stage 4: Firewalled Clean-Room Author (Pass 1)](#stage-4-firewalled-clean-room-author-pass-1)
- [Stage 5: Verify, Repair & Unify (Pass 2)](#stage-5-verify-repair--unify-pass-2)
- [Stage 6: Delivery & Calibration Expectations](#stage-6-delivery--calibration-expectations)

## Target Resolution

`scripts/shrink_state.py init` accepts six `--kind` modes:

| `--kind` | `--target` example | How files are resolved |
|---|---|---|
| `range` | `main..HEAD` or `base..head` | `git diff <base>..<head>` + file contents at base/head |
| `working` | `HEAD` | Unstaged + staged diff against `HEAD` plus untracked non-ignored files |
| `paths` | `src/billing,src/shared/money.ts` | Explicit files or recursive directories |
| `patch` | `/tmp/change.patch` | Unified diff file on disk |
| `pr` | `123` or GitHub PR URL | `gh pr diff <target>` |
| `mr` | `456` or GitLab MR URL | `glab mr diff <target> --raw` |

For `pr` or `mr` targets when rewriting is requested, fetch the exact `base_sha` and `head_sha` so both baseline measurement and the clean-room worktree compare against the identical base commit.

## Stage 1: Map & Audit

After `shrink_state.py init`, inspect the mapped files for four high-leverage bloat sources before opening the Scope Gate:

1. **Dead code & unused assets:** Exported components/helpers with zero callers in the target or repo, unused CSS selectors, zero-consumer stubs.
2. **Reimplemented dependencies:** Check `package.json` / `pyproject.toml` / existing routes on the base branch before keeping custom UI primitives, hand-rolled charts, or client-side reimplementations of server validators.
3. **Duplicated harnesses & lockfiles:** Repeated `conftest.py`, `Dockerfile`, CI/deploy YAML, or multiple lockfiles resolving the same dependency set with 0–1 version differences.
4. **File fragmentation:** Clusters of <=15-line wrapper files that can be colocated into cohesive modules.

Record findings on affected capabilities via `shrink_state.py update --cap <path> --note "…"`.

## Stage 2: Scope Gate

Launch the live dashboard in a background process (or foreground with `--wait-scope`):

```bash
python3 "$SKILL_DIR/scripts/dashboard.py" serve \
  --state /tmp/code-shrinker/state.json \
  --wait-scope
```

Print the `url` (which contains the per-run `token` query parameter) for the user. When the user clicks **Stop at Audit**, jump directly to Stage 6 (`export`). When the user clicks **Submit & Start**, `state.json` records `scope_decision` with each capability's `in_scope` and `carry` flags.

Capabilities marked `carry: true` (`state: "kept"`) stay byte-for-byte identical to the original and are excluded from the eligible source-token denominator.

## Stage 3: Freeze Behavioral Checks

1. Run the target's existing tests on the original commit/checkout and record exact pass counts (`passed/total`).
2. Identify the public contract tested by those suites: exported function signatures, HTTP/CLI shapes, rendered UI copy strings, and error behavior.
3. **Knock-out spot check:** For critical capabilities, temporarily disable a rule or branch in a scratch copy and verify a test fails. Capabilities with zero tests or no failing check on knock-out remain marked `gap: true` (yellow halo on the star sky)—never report them as verified.
4. Copy the frozen test files into a read-only verifier directory outside the Author's worktree.

## Stage 4: Firewalled Clean-Room Author (Pass 1)

Create a disposable worktree at the clean base commit (for PR/MR/branch targets) or a clean sibling directory (for standalone paths):

```bash
git worktree add --detach /tmp/code-shrinker/<run_id>/cleanroom <base_sha>
```

Write a **leak-free behavioral specification** containing:
- Required capabilities (only those with `in_scope: true` and `carry: false`).
- Public API/export names, signatures, config/flag names, and exact user-facing strings or error shapes.
- Available dependencies and helpers already present on the base branch.
- Zero implementation code from the original diff and zero test source code.

Dispatch a fresh subagent (`CleanRoomAuthor`) scoped strictly to the cleanroom worktree and the behavioral spec, with the `quirk:simplifying-safely` `M6` correctness-gate block pasted into its prompt. Update each capability state to `wrote` as it lands.

## Stage 5: Verify, Repair & Unify (Pass 2)

1. **Deterministic verification:** Copy the frozen test files untouched into the cleanroom worktree and run the project's test runner, linter, formatter, and typechecker.
2. **Firewalled repair (if needed):** If a frozen test fails, send the Author *only* the failing test name and assertion diff (expected vs. received)—never the test file body. Cap repairs at 6 rounds.
3. **Pass 2 architectural unification:** First-shot clean-room code often hits green with only ~5–15% token reduction. Inspect the green Pass 1 diff for remaining cross-file duplication (shared hooks, colocated single-caller helpers, collapsed wrapper files), unify cleanly, run the repo formatter (`oxfmt`, `prettier`, `ruff`/`black`), and re-run **every** frozen test plus pre-existing regression suites.
4. **Optional test consolidation (reported separately):** If the user also wants smaller tests, consolidate fixtures/tables in a separate measured pass and verify 100% assertion preservation. Report prod tokens and test lines/tokens separately.
5. Record each pass via `shrink_state.py update --add-pass '{"label":"…","tokens":…,"lines":…,"cut_pct":…,"tests":"…"}'`.

## Stage 6: Delivery & Calibration Expectations

Export the standalone offline HTML report:

```bash
python3 "$SKILL_DIR/scripts/dashboard.py" export \
  --state /tmp/code-shrinker/state.json \
  --out .quirk/html/code-shrinker-<slug>.html
```

Present:
- Link to the offline HTML report and summary table (Original vs. Pass 1 vs. Pass 2 for both eligible source tokens and all-file lines).
- Explicit list of any `gap` (unverified) capabilities or architectural tradeoffs.
- Ask before applying the cleanroom worktree diff onto the user's working branch, and clean up disposable worktrees once done.

### Realistic Reduction Benchmarks

- **Already-clean incremental feature PRs:** Expect **~15–30% eligible source token cut** (and ~10–20% total line cut after auto-formatting).
- **Full-repo or bloated/prototype changesets (100% behavior kept):** Expect **~40–55% source token cut** (matching `nanolize`'s `scope=all` average of 45.3%).
- **70%+ cuts:** Achievable only via **Scope Gate pruning** (dropping unused capabilities) or eliminating duplicated infrastructure/validation layers (e.g., consolidating lockfiles or removing client-side duplicates of server validators).
