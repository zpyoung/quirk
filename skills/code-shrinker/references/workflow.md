# Code Shrinker Workflow

## Contents

- [CLI Cheat Sheet](#cli-cheat-sheet)
- [Stage 1 — Target & Capability Decomposition](#stage-1--target--capability-decomposition)
- [Stage 2 — Redesign Pre-Pass](#stage-2--redesign-pre-pass)
- [Stage 3 — Capability Scope Gate & Fast-Path](#stage-3--capability-scope-gate--fast-path)
- [Stage 4 — Freeze Checks, Knock-Out & Differential Fuzzing](#stage-4--freeze-checks-knock-out--differential-fuzzing)
- [Stage 5 — Firewalled Rewrite, Unification & Remeasure](#stage-5--firewalled-rewrite-unification--remeasure)
- [Stage 6 — Verify & Deliver](#stage-6--verify--deliver)
- [Calibration & Realistic Expectations](#calibration--realistic-expectations)

## CLI Cheat Sheet

Do **not** read `scripts/shrink_state.py` or `scripts/dashboard.py` source during a run—use this cheat sheet or `--help`. Let `S` be `skills/code-shrinker/scripts`.

```bash
# 1. Scan target (accepts full GitLab MR / GitHub PR URLs with auto-fetch)
python3 "$S/shrink_state.py" init \
  --state /tmp/code-shrinker/<slug>/state.json \
  --repo /path/to/repo --project "<name>" \
  --kind mr --target "https://gitlab.../merge_requests/38461"

# 2. Replace file seed with functional capabilities (auto-counts hunks when tokens_before omitted)
python3 "$S/shrink_state.py" set-capabilities \
  --state /tmp/code-shrinker/<slug>/state.json \
  --spec /tmp/code-shrinker/<slug>/capabilities.json

# 3. Record Redesign Pre-Pass proposals and advance to Stage 3 (Scope Gate)
python3 "$S/shrink_state.py" set-redesigns \
  --state /tmp/code-shrinker/<slug>/state.json \
  --spec /tmp/code-shrinker/<slug>/redesigns.json

# 4. Serve live Scope Gate (backgrounded; exits when owner submits)
python3 "$S/dashboard.py" serve \
  --state /tmp/code-shrinker/<slug>/state.json --wait-scope

# 5. Remeasure clean-room worktree consistently with init (never hand-roll diff counters)
python3 "$S/shrink_state.py" remeasure \
  --state /tmp/code-shrinker/<slug>/state.json \
  --worktree /tmp/code-shrinker/<slug>/cleanroom \
  --pass-label "Pass 1 (Clean-Room)" --tests "91/91" --cap-state wrote

# 6. Update individual capability checks (including differential property fuzzing) / notes / stage
python3 "$S/shrink_state.py" update \
  --state /tmp/code-shrinker/<slug>/state.json \
  --cap <cap-id> --checks-passed 12 --checks-total 12 \
  --differential '{"passed":250,"total":250,"seed":42,"engine":"fast-check"}'

# 7. Export self-contained offline HTML report (zero network requests)
python3 "$S/dashboard.py" export \
  --state /tmp/code-shrinker/<slug>/state.json \
  --out .quirk/html/code-shrinker-<slug>.html
```

## Stage 1 — Target & Capability Decomposition

1. Run `shrink_state.py init` to capture exact baseline tokens, lines, file categories (`source`, `config`, `test`, `generated`, `docs`), and exact 5-line duplicate blocks.
2. Perform a fast **host-repo audit** on the base branch:
   - What libraries, design-system primitives, or backend validation endpoints already exist?
   - Which added files, components, CSS selectors, or stubs have zero callers anywhere in the repo?
   - Are there multiple lockfiles or duplicated test/deploy harnesses?
3. **Decompose into functional capabilities** (mandatory whenever a single file holds multiple distinct responsibilities or > ~500 tokens):
   - Group by **user-visible functionality / feature concern**, not filenames. Write every `name` and `description` in **plain English assuming the reader has zero context of the code written**—describe what the user/operator sees or gets and why it exists, not internal function names, variable names, or template symbols.
   - Record `path`, `hunks` (e.g. `"325-334,424-466"`), `description`, `flags`, `gap` (true if untested), `options` (as `{id, label, est_token_cut?}` objects matching redesign IDs when mutually exclusive), and default `action` (`reduce`, `redesign` only when a redesign proposal applies, `freeze` for lockfiles/generated/docs/minimal glue, or `remove` for dead code).
   - Call `shrink_state.py set-capabilities` so the Star Sky and Scope Gate operate on functionality instead of raw files.

## Stage 2 — Redesign Pre-Pass

Before freezing a single test, spend one deliberate pass thinking from first principles: **what architectural redesigns would dramatically cut tokens without losing functionality or coverage?**

**Do not anchor on the files already in the diff.** Run a mandatory **cross-boundary seam check** before writing proposals:
- Inspect adjacent layers that own the same domain rules (backend routes/validators, shared hooks/utilities, schemas, sibling services).
- Ask: *"Does any capability mirror rules owned by an adjacent layer where adding a thin seam outside the diff (e.g., a thin `POST /validate` route, a shared hook, or a reusable validator) deletes both new **and pre-existing** duplication without sacrificing UX?"*
- If a cross-boundary seam exists, surface it alongside in-diff options at the Scope Gate—never present a false binary between "keep duplicated code" and "degrade UX" when a thin seam gives both. Note any merge-order or sibling-file impact in `cons`.

Classify every concrete proposal as either:

- **`parity` (Zero-tradeoff redesign):** Preserves 100% of external behavior and test coverage (e.g., unifying two parallel panels into one shared hook; replacing custom charts/primitives with an already-installed library; collapsing per-service test harnesses into one parametrized suite; data-driving repetitive renderers).
- **`tradeoff` (Architectural / cross-boundary shift):** Unlocks deeper cuts by moving *where* or *how* a behavior executes, adding a thin seam in an adjacent layer to delete duplicated logic (new + pre-existing), switching N redundant lockfiles to one shared workspace lockfile, or dropping dead layers.

For each proposal, record `id`, `title`, `kind`, `capabilities`, `est_token_cut`, `est_line_cut`, `approach` (1 crisp scannable sentence), `pros` (2–3 short bullets), `cons` (short bullets or `[]`), `coverage_impact` (short 1-line phrase), and `recommended` via `shrink_state.py set-redesigns`. Keep descriptions scannable—avoid multi-sentence walls of text.

## Stage 3 — Capability Scope Gate & Fast-Path

1. Run `dashboard.py serve --state <state.json> --wait-scope` in the background and share the `http://127.0.0.1:<port>/?token=<token>` link.
2. Include a compact terminal summary of the decomposed capabilities and Redesign Pre-Pass proposals so the user can review either in the browser or in chat.
3. Wait for the user to submit their decisions:
   - **Redesign Pre-Pass cards** drive `redesign` selections: checking a card locks its covered capability rows to `redesign`, and unchecking unlocks them back to `reduce`. Both the redesigned implementation and any remaining code in a locked capability go through reduction with full parity.
   - Per-capability action on unlocked rows: **Reduce**, **Freeze** (keep byte-for-byte), or **Remove** (drop/revert from the change set).
   - Approved Redesign Pre-Pass proposals (`selected_redesigns`).
   - Execution mode:
     - **Clean-Room Shrink** (`cleanroom`): full firewalled Pass 1 + Pass 2 workflow.
     - **Direct Refactor** (`direct`): automatically promoted to the primary CTA (`Direct Refactor (Recommended)`) when `summary.fast_path_recommended` is true (≤300 eligible source lines and 0 existing tests)—skips building an oversized scratch harness when targeted refactoring + approved redesigns deliver the main cut cleanly.
     - **Stop at Audit** (`audit_only`): export the audit & redesign report without touching code.

## Stage 4 — Freeze Checks, Knock-Out & Differential Fuzzing

1. Create two isolated worktrees (never edit the user's main checkout):
   - `orig/` at `target.head` (read-only oracle reference; never shown to a clean-room Pass 1 Author).
   - `cleanroom/` at `target.base` (or `target.head` in `direct` mode).
2. Copy or synthesize behavioral checks **only for surviving capabilities** (`reduce`, `redesign`, `freeze`):
   - **Never freeze assertions for `remove`d capabilities.**
   - **Adapt assertions for approved `tradeoff` redesigns** (e.g., if the user chose to validate on `/upload` or `POST /validate`, do not freeze old sync client-validator assertions).
3. **Differential property-based equivalence check (for pure capabilities):**
   - Whenever a surviving `reduce` or `parity` `redesign` capability contains pure/deterministic logic (pricing/currency math, validators, formatters, parsers, graph/state-machine rules), write a short differential oracle comparing `orig(x)` against `shrunk(x)` on the **real target runtime** across **100+ deterministic seeded edge-case inputs** (`fast-check` in TS/JS, `Hypothesis` in Python, or a zero-dependency seeded generator).
   - Cover boundary primitives explicitly (`0`, `-0`, `null`/`None`, `undefined`, empty strings/arrays, max/min ints, leap dates, non-ASCII, malformed shapes) and assert both deep output equality and matching error/exception behavior.
   - Skip differential fuzzing for `remove`d capabilities, `tradeoff` redesigns whose I/O signature intentionally changed, and impure DOM/HTTP/DB glue (keep standard behavioral tests for those).
   - Record results with `shrink_state.py update --cap <id> --differential '{"passed":250,"total":250,"seed":42,"engine":"seeded-fuzz"}'`.

   ```typescript
   // Example zero-dependency seeded differential oracle (run by verifier, never shown to Author)
   import { expect, it } from "vitest";
   import { summarize as origSummarize } from "../../orig/src/pricing";
   import { summarize as shrunkSummarize } from "../../cleanroom/src/pricing";

   function lcg(seed: number) {
     let s = seed >>> 0;
     return () => ((s = (Math.imul(1664525, s) + 1013904223) >>> 0) / 0x100000000);
   }

   it("matches original across 250 seeded edge cases", () => {
     const rand = lcg(42);
     const edgePrices = [null, undefined, "", "0", "-0", "0.00", "9.995", "1000000.01", "NaN"];
     for (let i = 0; i < 250; i++) {
       const input = {
         price: edgePrices[Math.floor(rand() * edgePrices.length)],
         qty: [0, 1, 2, -1, 999][Math.floor(rand() * 5)],
         currency: ["USD", "CAD", "JPY", ""][Math.floor(rand() * 4)],
       };
       expect(shrunkSummarize(input)).toStrictEqual(origSummarize(input));
     }
   });
   ```

4. Verify frozen checks pass on `orig/` (adapted for approved removals/tradeoffs).
5. **Knock-out spot check:** Disable or revert at least one surviving capability in a copy (or run checks against `target.base`) and verify checks fail. Mark `gap: true` on any capability whose breakage is not caught.

## Stage 5 — Firewalled Rewrite, Unification & Remeasure

### Clean-Room Mode (`execution_mode == "cleanroom"`)

1. **Pass 1 — Firewalled Clean-Room Author:**
   - Write a behavioral spec covering surviving capabilities, exact public contracts, existing repo helpers/deps, and **all approved Redesign Pre-Pass decisions** (never include original draft diffs or frozen test source).
   - Dispatch a fresh subagent on the clean worktree with the `quirk:simplifying-safely` code-gate block pasted verbatim.
   - Run the frozen checks externally. On failure, send only concise assertion summaries (max 3 repair rounds).
   - Measure deterministically with `shrink_state.py remeasure --worktree <dir> --pass-label "Pass 1 (Clean-Room)"`.
2. **Pass 2 — Deliberate Unification:**
   - Stop-at-first-green clean-room passes rarely hit minimal size on their own. Run a second unification pass targeting cross-capability duplication, wrapper files, and remaining approved redesigns.
   - Re-run all frozen checks + repo formatter/linter (`oxfmt`, `oxlint`, `ruff`, `tsc`, etc.).
   - Measure with `shrink_state.py remeasure --worktree <dir> --pass-label "Pass 2 (Unified)"`.

### Direct Refactor Mode (`execution_mode == "direct"`)

1. Start from the target head in an isolated worktree.
2. Apply approved `remove` cuts, approved Redesign Pre-Pass changes, and targeted Pass 2 unifications directly.
3. Run frozen checks + syntax/type/lint checks and measure via `shrink_state.py remeasure --worktree <dir> --pass-label "Direct Refactor"`.

## Stage 6 — Verify & Deliver

1. Confirm all frozen checks, syntax/type checks, and repo formatters pass **after the last edit** (`quirk:verification-before-completion`).
2. Save a clean unified patch (`git diff <base> > /tmp/code-shrinker/<slug>/shrunk.patch`).
3. Export the self-contained offline report via `dashboard.py export` to `.quirk/html/code-shrinker-<slug>.html`.
4. Deliver a concise summary: eligible-source token cut, baseline vs. repo-wide net delta (`+added / −deleted`, including outside-baseline sibling/test files from `extra_files`), approved redesigns, pass progression, verification commands run, and paths to the HTML report and patch. Ask before applying the patch to the user's branch or opening an MR.

## Calibration & Realistic Expectations

Measured pilots and `nanolize` full-scope (`scope=all`) runs show:
- **Zero-tradeoff parity on already-clean feature PRs:** ~15–35% eligible source tokens (auto-formatters expand compact table rows vertically).
- **Redesign Pre-Pass + dead-code / redundant-layer removal:** ~40–65% eligible source tokens.
- **75%+ cuts:** Only realistic when removing unneeded capabilities (`Remove`) or eliminating duplicated infrastructure/validation layers (shared lockfiles, server-backed validation, dropping dead packages).
