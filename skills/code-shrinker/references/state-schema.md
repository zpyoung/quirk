# Run State Schema & Dashboard API

## Contents

- [State Document (`state.json`)](#state-document-statejson)
- [Capability Actions & Star States](#capability-actions--star-states)
- [Redesign Pre-Pass Schema](#redesign-pre-pass-schema)
- [Local Server Endpoints](#local-server-endpoints)

## State Document (`state.json`)

Schema version `2`. Written atomically by `scripts/shrink_state.py` and updated by `scripts/dashboard.py` when the user submits the Scope Gate.

| Field | Type | Meaning |
|---|---|---|
| `schema_version` | `int` | `2` |
| `run_id`, `project`, `repo` | `string` | Run identifier, display title, and repository root |
| `target` | `object` | `{kind, spec, base, head, title?}` |
| `tokenizer` | `string` | `nanolize`, `tiktoken`, or `heuristic` |
| `status` | `string` | `mapping`, `redesign_prepass`, `awaiting_scope`, `running`, `succeeded`, `completed_with_gaps`, `delivered_with_failures`, `audit_only` |
| `stage` | `int` | `1`–`6` matching `stages[]` |
| `execution_mode` | `string` | `cleanroom`, `direct`, or `audit_only` |
| `file_baseline` | `array` | Original per-file baseline (`path`, `category`, `tokens_before`, `lines_before`, `deleted_lines`) preserved when capabilities decompose files |
| `extra_files` | `array` | Outside-baseline sibling/test files touched during rewrites (`path`, `category`, `lines_added`, `lines_deleted`, `lines_net`, `tokens_added`, `tokens_deleted`, `tokens_net`), populated by `remeasure` |
| `repo_delta` | `object` | Repo-wide diff accounting vs. `target.base` across baseline + `extra_files` (`baseline_lines_net`, `lines_added`, `lines_deleted`, `lines_net`, `source_lines_net`, `test_lines_added`, `net_cut_pct`, `extra_files_count`) |
| `redesigns` | `array` | Redesign Pre-Pass proposals (`id`, `title`, `kind`, `capabilities`, `est_token_cut`, `est_line_cut`, `approach`, `pros`, `cons`, `tradeoff`, `coverage_impact`, `recommended`, `selected`) |
| `groups` | `array` | Functional groups (`id`, `label`, `children` capability IDs) |
| `capabilities` | `array` | Capability stars (`id`, `name`, `path`, `files`, `hunks`, `granularity`, `group`, `category`, `description`, `action`, `state`, `in_scope`, `carry`, `gap`, `tokens_before`, `tokens_after`, `lines_before`, `lines_after`, `options`, `selected_option`, `checks` (`passed`, `failed`, `total`, optional `differential`: `{passed, failed, total, seed, engine}`), `flags`, `notes`) |
| `passes` | `array` | Pass snapshots recorded by `remeasure` (`label`, `tokens`, `lines`, `cut_pct`, `lines_net?`, `source_lines_net?`, `extra_files_count?`, `tests`, `at`) |
| `summary` | `object` | Recomputed aggregates: `eligible_source`, `all_files`, `net_repo_delta`, `by_category`, `action_counts`, `state_counts`, `fast_path_recommended`, `selected_redesign_cut`, `checks` (includes `differential_passed`, `differential_failed`, `differential_total`) |

## Capability Actions & Star States

### Capability actions (owner decision at Scope Gate)

| Action | Meaning | Resulting fields |
|---|---|---|
| `reduce` | Shrink while keeping 100% of behavior & coverage | `in_scope: true`, `carry: false`, `state: "dim"` |
| `redesign` | Controlled & locked by a checked Redesign Pre-Pass card above; redesigned and remaining code are both reduced with full parity | `in_scope: true`, `carry: false`, `state: "dim"` |
| `freeze` | Keep byte-for-byte unchanged (excluded from rewrite budget) | `in_scope: true`, `carry: true`, `state: "kept"` |
| `remove` | Drop / revert functionality from scope (excluded from frozen checks) | `in_scope: false`, `carry: false`, `state: "out"`, `tokens_after: 0` |

### Star visual states (`state`)

| State | Color | Meaning |
|---|---|---|
| `dim` | Grey | In scope, awaiting freeze or rewrite |
| `ready` | Bright white | Behavioral checks frozen and verified |
| `wrote` | Dark green | Rewritten, awaiting verification |
| `pass` | Bright green | Rewritten and all frozen checks pass |
| `fail` | Red | Frozen check failed |
| `kept` | Blue | Frozen / carried byte-for-byte |
| `out` | Dim dust | Removed from scope |
| `gap: true` | Yellow halo | Missing automated coverage or knock-out gap |

## Redesign Pre-Pass Schema

Input JSON for `shrink_state.py set-redesigns --spec <file>`:

```json
[
  {
    "id": "rd-shared-hook",
    "title": "Unify Add & Swap pricing panels into one hook",
    "kind": "parity",
    "capabilities": ["cap-add-panel", "cap-swap-panel"],
    "est_token_cut": 1100,
    "est_line_cut": 90,
    "approach": "Extract one shared useDynamicPricingModal hook for both panels.",
    "pros": [
      "Deletes duplicated pricing state and validation logic",
      "Keeps identical behavior and DOM structure"
    ],
    "cons": [],
    "coverage_impact": "Existing panel tests pass untouched",
    "recommended": true
  }
]
```

## Local Server Endpoints

`scripts/dashboard.py serve` binds strictly to `127.0.0.1` and requires `?token=<secret>` on every request:

- `GET /?token=<secret>` — Live dashboard HTML
- `GET /api/state?token=<secret>` — Latest `state.json` (polled every 1.5s)
- `POST /api/scope?token=<secret>` — Persists `{mode, selected_redesigns, capabilities: [{id, action, selected_option}]}` and signals `--wait-scope` to exit
- `POST /api/shutdown?token=<secret>` — Stops the local server cleanly
