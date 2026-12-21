---
name: code-shrinker
description: Use when asked to shrink, minimize, or reduce code size on a PR, MR, branch diff, uncommitted change set, patch, file, or directory while preserving functionality and test coverage — decomposes targets into functional capabilities, runs a Redesign Pre-Pass before freezing tests, provides a nanolize-inspired Star Sky & capability Scope Gate (Reduce/Redesign/Freeze/Remove), runs clean-room or direct refactors, and exports an offline HTML report. Not for qualitative simplification (simplifying-safely), code review (full-code-review), or walkthroughs (explaining-code).
---

# Code Shrinker

Shrink any PR, MR, commit range, working-tree change set, patch, file, or directory without silently losing functionality or test coverage. Decomposes the target into **functional capabilities** (not just files), runs a **Redesign Pre-Pass** before locking tests, and renders a live `nanolize`-inspired Star Sky dashboard and offline HTML report.

**Core discipline:** Never read `scripts/shrink_state.py` or `scripts/dashboard.py` source during a run—use `--help` or the CLI cheat sheet in [references/workflow.md](references/workflow.md). Never freeze tests for a redundant requirement before the user chooses capability actions and redesigns at the Scope Gate.

## When to Use

- Asked to shrink, minimize, trim, or reduce lines/tokens in a PR, MR, branch diff, working tree, file, or directory.
- Running a `nanolize`-style clean-room rewrite or architectural redesign on a change set with frozen behavior checks.
- Auditing where token bloat lives across functional capabilities before merging a large PR/MR.

**Not for:**
- Qualitative simplification or document/spec cleanup without a shrink pass (`quirk:simplifying-safely`).
- Multi-lens code review (`quirk:full-code-review`) or reviewer walkthroughs (`quirk:explaining-code`).

## Targets

Pass any target to `scripts/shrink_state.py init`:

| Kind | `--kind` | `--target` example |
|---|---|---|
| GitLab MR (ID or URL) | `mr` | `38461` or `https://gitlab.../merge_requests/38461` |
| GitHub PR (number or URL) | `pr` | `42` or `https://github.com/org/repo/pull/42` |
| Branch / commit range | `range` | `origin/main..HEAD` |
| Uncommitted working tree | `working` | `HEAD` |
| Explicit file(s) / dir(s) | `paths` | `src/pricing,src/modal.tsx` |
| Patch file | `patch` | `/tmp/change.patch` |

`mr` and `pr` parse full URLs and auto-fetch missing `base`/`head` commits into `--repo`.

## Six-Stage Workflow

Full protocol, CLI cheat sheet, and Author firewall prompt live in [references/workflow.md](references/workflow.md). State schema and local API live in [references/state-schema.md](references/state-schema.md).

1. **Target & Capability Map (`init` → `set-capabilities`):** Scan the target with `shrink_state.py init` (auto-uses `nanolize count-tokens` when installed). Audit existing repo dependencies, endpoints, and dead code. Decompose multi-concern files into **functional capabilities** (by behavior/feature, not raw filenames) via `shrink_state.py set-capabilities`.
2. **Redesign Pre-Pass (`set-redesigns`):** Before freezing any tests, deliberately think through architectural redesigns—including **cross-boundary seams outside the original diff**—that cut tokens while keeping behavior and coverage:
   - **Parity redesigns** (100% behavior + coverage preserved: unified hooks/helpers, reusing already-installed libs/routes, collapsing duplicated harnesses).
   - **Tradeoff / cross-boundary seam redesigns** (bigger cuts that add a thin seam in an adjacent layer—like a backend `POST /validate` endpoint or shared service helper—to delete both new and pre-existing duplication, share lockfiles, or drop dead layers).
   Record proposals with `shrink_state.py set-redesigns`.
3. **Interactive Capability Scope Gate (`dashboard.py serve --wait-scope`):** Launch the live `127.0.0.1` Star Sky dashboard. The user chooses per capability—**Reduce**, **Redesign** (picking among proposed options), **Freeze** (keep byte-for-byte), or **Remove** (drop functionality)—approves/skips Redesign Pre-Pass proposals, and chooses **Clean-Room Shrink**, **Direct Refactor** (recommended fast-path for <300 source lines with 0 tests), or **Stop at Audit**.
4. **Freeze Checks, Knock-Out & Differential Fuzzing:** Freeze behavioral checks **only for surviving capabilities** (`reduce`, `redesign`, `freeze`) and adapt oracle assertions to approved tradeoff redesigns—never freeze a `remove`d capability. For pure/deterministic capabilities (pricing math, validators, parsers, state/graph rules), add a **differential property-based test** comparing `orig(x)` vs. `shrunk(x)` across 100+ seeded edge-case inputs on the real runtime (`fast-check`, `Hypothesis`, or zero-dep seeded fuzz). Run a quick knock-out spot check to confirm tests catch breakage.
5. **Rewrite, Unify & Remeasure (`remeasure`):**
   - *Clean-Room Shrink:* Run a firewalled fresh-context Pass 1 Author implementing surviving capabilities + approved redesigns, then run Pass 2 deliberate unification.
   - *Direct Refactor:* Apply approved redesigns and targeted unification directly in an isolated worktree.
   Measure every pass consistently via `shrink_state.py remeasure --worktree <dir> --pass-label "..."` (never write ad-hoc diff token scripts).
6. **Verify & Deliver (`dashboard.py export`):** Re-run the full frozen check suite + repo formatter/linter after the final edit. Export a zero-network single-file HTML report to `.quirk/html/code-shrinker-<slug>.html` and present the measured token/line cut and patch path.

## Visualization (`nanolize`-inspired)

- **Star Sky:** 3D/2D starfield of **capabilities** (sized by tokens, colored by state, toggleable between `By Capability` and `By File`), clickable legend filters, search, and star Inspector cards showing action, location/hunks, linked redesigns, and checks.
- **Scope Gate:** Redesign Pre-Pass approval cards + capability-level 4-way selector (`Reduce | Redesign | Freeze | Remove`), live 4-segment token meter, and execution-mode buttons (`Clean-Room Shrink`, `Direct Refactor`, `Stop at Audit`).
- **Progress & Report:** 6-stage rail, Pass 1 vs. Pass 2 cards, approved redesign decisions, eligible-source + repo-wide net delta (`+added / −deleted`), outside-baseline sibling/test file table, and JSON export.

## Integration

- **REQUIRED SUB-SKILL:** Use quirk:simplifying-safely (paste its code-gate block when dispatching any subagent that edits code; correctness checks always outrank size cuts).
- **REQUIRED SUB-SKILL:** Use quirk:verification-before-completion (re-run frozen checks and repo linters/formatters after the last edit).
