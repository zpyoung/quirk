# Code Shrinker State Schema

## Contents

- [Top-Level Document](#top-level-document)
- [Capability Object](#capability-object)
- [States & Visual Mapping](#states--visual-mapping)
- [Summary Block](#summary-block)
- [Live Server Endpoints](#live-server-endpoints)

## Top-Level Document

`scripts/shrink_state.py` writes and `scripts/dashboard.py` reads a single JSON file (`state.json`):

```json
{
  "schema_version": 1,
  "run_id": "a1b2c3d4",
  "project": "my-repo",
  "repo": "/abs/path/to/repo",
  "target": { "kind": "range", "spec": "main..HEAD", "base": "main", "head": "HEAD" },
  "tokenizer": "nanolize",
  "started_at": "2026-12-16T12:00:00Z",
  "updated_at": "2026-12-16T12:05:00Z",
  "status": "awaiting_scope",
  "stage": 2,
  "stages": [
    { "id": 1, "key": "map", "label": "Target & Map" }
  ],
  "sentence": "Mapped 12 files across 3 groups.",
  "scope_submitted": false,
  "scope_decision": null,
  "groups": [{ "id": "modals", "label": "modals", "children": ["cap_id_1"] }],
  "capabilities": [],
  "passes": [],
  "activity": [],
  "summary": {}
}
```

Valid `status` values: `awaiting_scope`, `running`, `succeeded`, `completed_with_gaps`, `delivered_with_failures`, `audit_only`.

## Capability Object

Each entry in `capabilities[]` represents a file or logical capability leaf:

| Field | Type | Meaning |
|---|---|---|
| `id` | `string` | Stable 10-char SHA-1 prefix of `path` |
| `name` | `string` | Short display name (filename or capability name) |
| `path` | `string` | Repo-relative path |
| `group` | `string` | Group id matching `groups[].id` |
| `category` | `string` | `source` \| `config` \| `test` \| `generated` \| `docs` |
| `state` | `string` | `out` \| `dim` \| `ready` \| `wrote` \| `pass` \| `fail` \| `kept` |
| `in_scope` | `boolean` | False when dropped in the Scope Gate |
| `carry` | `boolean` | True when kept byte-for-byte (`state: "kept"`) |
| `gap` | `boolean` | True when no valid behavioral check verifies this capability (yellow halo) |
| `tokens_before` / `tokens_after` | `int` / `int \| null` | Measured token counts (`null` until rewritten) |
| `lines_before` / `lines_after` | `int` / `int \| null` | Measured line counts (`null` until rewritten) |
| `symbols` | `string[]` | Exported/public classes and callables |
| `checks` | `{passed, failed, total}` | Frozen check outcomes for this capability |
| `flags` | `string[]` | Audit signals (duplicated lines, lockfile, renamed file, etc.) |

## States & Visual Mapping

| State | Label | Star Color | Meaning |
|---|---|---|---|
| `dim` | To shrink | Dim white (`#8b9198`) | Selected for rewrite, not started |
| `ready` | Frozen | Bright white (`#eef3f8`) | Frozen baseline checks verified on original |
| `wrote` | Rewritten | Dark green (`#4c7614`) | Clean-room implementation written |
| `pass` | Verified | Bright green (`#8bce37`) | All frozen checks pass on the rewrite |
| `fail` | Failed | Red (`#e6364e`) | One or more frozen checks failed |
| `kept` | Kept | Blue (`#248fff`) | Carried byte-for-byte; excluded from rewrite budget |
| `out` | Dropped | Dust (`#464a50`) | Removed from scope at Scope Gate |
| `gap: true` | Unverified | Yellow ring (`#fdd506`) | Missing or unrun checks; cannot count as `pass` |

## Summary Block

Recomputed automatically on every save by `shrink_state.recompute_summary()`:

- `eligible_source`: `source` + `config` capabilities where `in_scope == true` and `carry == false` (matches `nanolize`'s source-token denominator).
- `all_files`: Every capability including tests, docs, and carried/generated files.
- `by_category`: Per-category breakdown (`files`, `lines_before`, `lines_after`, `tokens_before`, `tokens_after`).

## Live Server Endpoints

`scripts/dashboard.py serve` binds `127.0.0.1` only and requires `?token=<auth_token>` on every route:

- `GET /?token=…` — Serves the interactive HTML dashboard in live polling mode.
- `GET /api/state?token=…` — Returns the current `state.json` document.
- `POST /api/scope?token=…` — Persists `{ mode, capabilities: [{ id, in_scope, carry }] }`, recomputes summary, advances stage, and returns updated state.
- `POST /api/shutdown?token=…` — Cleanly stops the local server.
