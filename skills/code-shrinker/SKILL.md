---
name: code-shrinker
description: Use when asked to shrink, minimize, or nanolize a PR, MR, branch, commit range, working-tree diff, directory, or file without losing functionality or test coverage — e.g. "shrink this PR", "cut 50% of this MR", "run code-shrinker on src/foo", "minimize this changeset", or "how much code can we cut here". Maps capabilities, audits dead code and duplication, serves an interactive star-sky scope/progress dashboard borrowed from nanolize, optionally runs a firewalled clean-room rewrite against frozen tests in an isolated worktree, and exports a standalone offline HTML report. Not for lightweight prose/doc cleanup or one-function refactors (use simplifying-safely), finding bugs in a PR (use full-code-review), or explaining a diff (use explaining-code).
---

# Code Shrinker

## Overview

Measure, visualize, and execute behavior-preserving code reduction on any **PR/MR, branch, commit range, working-tree diff, directory, or file**. Borrows NVlabs `nanolize`'s core disciplines—separate source-token accounting, capability-graph scope gating, firewalled clean-room synthesis against frozen checks, and a dark star-sky 3D/2D visualization—adapted for incremental changesets as well as whole modules.

**Core principle:** Separate **scope pruning** (dropping unneeded capabilities), **carrying** (lockfiles, generated artifacts, immutable glue), and **rewriting** (clean-room synthesis + architectural unification). Never claim a cut without re-running frozen correctness checks.

**REQUIRED SUB-SKILL:** Use quirk:verification-before-completion before reporting any shrink pass as green. Follow the code correctness gate (`G1`–`G3`) from `quirk:simplifying-safely`.

## When to Use

- Asked to shrink, minimize, condense, or "nanolize" a PR, MR, branch, commit range, working-tree diff, file, or directory.
- Asked "how much code can we cut from this PR/MR without losing behavior or test coverage?"
- Auditing a bloated or AI-drafted changeset for dead code, duplicated harnesses, reimplemented dependencies, or premature layers before merge.

**Not for:**
- Quick one-function cleanup, doc/spec tightening, or conversational brevity (`quirk:simplifying-safely`).
- Multi-lens bug/security code review (`quirk:full-code-review`).
- Walkthrough/explainer pages for reviewers (`quirk:explaining-code`).

## Six-Stage Workflow

`SKILL_DIR` is the directory holding this `SKILL.md`. All bundled scripts are pure Python 3.9+ stdlib.

| Stage | Goal | Script / Mechanism |
|---|---|---|
| **01 Target & Map** | Resolve target (`pr`, `mr`, `range`, `working`, `patch`, `paths`), classify files (`source`, `config`, `test`, `generated`, `docs`), count tokens (`nanolize count-tokens` if installed, else `tiktoken`/heuristic), detect duplicate blocks & dead exports, check existing repo dependencies | `python3 "$SKILL_DIR/scripts/shrink_state.py" init …` |
| **02 Scope Gate** | Open the live `127.0.0.1` star-sky dashboard so the user picks what to **shrink**, **carry as original (`◆ Keep`)**, or **drop**—or stops at an audit report | `python3 "$SKILL_DIR/scripts/dashboard.py" serve --state … --wait-scope` |
| **03 Freeze Checks** | Run baseline tests on the target, freeze public behavioral tests on a separate ref/copy, and spot-check coverage via capability knock-out | Verifier (host session) |
| **04 Clean-Room Rewrite** | In an **isolated git worktree** at the clean base commit, dispatch a **fresh Author subagent** with *only* a leak-free behavioral spec + public signatures (never the original diff or test source) | Fresh subagent + `shrink_state.py update` |
| **05 Verify & Unify** | Copy frozen tests into the worktree untouched and run them. Repair via assertion summaries only. Then run a deliberate **Pass 2 architectural unification** (shared hooks/helpers, collapsing file fragmentation) and re-run formatter, linter, typecheck, and all frozen tests | Verifier + `shrink_state.py update --add-pass …` |
| **06 Deliver** | Export the standalone offline HTML report with before/after source tokens, line deltas, and check results; never modify the user's branch until they choose to apply the worktree diff | `python3 "$SKILL_DIR/scripts/dashboard.py" export --state … --out …` |

Detailed execution rules, firewall protocol, and calibration notes: [references/workflow.md](references/workflow.md).  
Run-state JSON schema for custom tooling: [references/state-schema.md](references/state-schema.md).

## Quick Command Reference

```bash
# 1. Analyze target and initialize state (choose --kind: range | working | paths | patch | pr | mr)
python3 "$SKILL_DIR/scripts/shrink_state.py" init \
  --state /tmp/code-shrinker/state.json \
  --repo . \
  --kind range \
  --target main..HEAD

# 2. Launch live 127.0.0.1 star-sky dashboard and wait for scope submission
python3 "$SKILL_DIR/scripts/dashboard.py" serve \
  --state /tmp/code-shrinker/state.json \
  --wait-scope

# 3. Record capability transitions, pass metrics, and activity during execution
python3 "$SKILL_DIR/scripts/shrink_state.py" update \
  --state /tmp/code-shrinker/state.json \
  --stage 5 --cap src/pricing.tsx --cap-state pass \
  --tokens-after 2961 --lines-after 360 \
  --checks-passed 76 --checks-total 76 \
  --log "Pass 2 unified hook verified: 76/76 frozen checks pass"

# 4. Export standalone offline HTML report (zero external network requests)
python3 "$SKILL_DIR/scripts/dashboard.py" export \
  --state /tmp/code-shrinker/state.json \
  --out .quirk/html/code-shrinker-report.html
```

## Visualization (Borrowed from Nanolize)

The bundled dashboard (`assets/dashboard.html`) runs both live on `127.0.0.1` and as a zero-network offline HTML report:

- **Star Sky (3D / 2D canvas):** Each capability/file is a star sized by token count and colored by state (`dim` to shrink, `ready` frozen, `wrote` rewritten, `pass` verified, `fail` failed, `kept` carried blue, `out` dropped dust, yellow halo for unverified `gap`). Drag to rotate, scroll to zoom, toggle `3D | 2D`, click legend counts to isolate states, or click any star for its Inspector Card.
- **Scope Gate:** Grouped file tree with tick boxes, `◆ Keep` (carry byte-for-byte) toggles, presets, live token meter, and `Submit & Start` / `Stop at Audit`.
- **Progress & Report:** 6-stage track, Pass 1 vs. Pass 2 cards, activity log, category breakdown (`source`, `config`, `test`, `generated`, `docs`), sortable capability table, and JSON export.

## Common Mistakes

- **Mixing lockfiles/tests into source reduction:** Always report eligible `source + config` tokens separately from tests and carried/generated files.
- **Skipping the firewall:** An Author that sees the original diff anchors on its layout (yielding ~2–10% cuts); a fresh Author with a behavioral spec + Pass 2 unification achieves real structural shrinkage.
- **Stopping after Pass 1 first-green:** Clean-room first-shot output often matches or slightly exceeds original line count under strict formatters. Run Pass 2 architectural unification, then re-verify against every frozen check.
- **Over-promising line cuts on formatter-enforced clean code:** Auto-formatters (`oxfmt`, `prettier`, `black`) wrap `it.each` tables vertically. Measure actual formatted lines and tokens—never quote unexecuted paper estimates as achieved savings.
- **Applying edits directly to the user's checkout:** Always shrink inside a disposable git worktree; hand back the report and diff for explicit approval.
