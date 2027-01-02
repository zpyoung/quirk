# Writing an Interactive Logic Spec

Use this rubric only when the user chose the interactive format at brainstorming's spec-writing step. Brainstorming offers the choice once; markdown remains the default and follows [logic-spec.md](logic-spec.md). An interactive spec is one `logic.json`, `schemaVersion: 2`, reviewed in two stages: stage 1 signs what should happen (behaviors, scenarios, constraints, risks); the stage-1 fold derives requirements the reviewer signs off in stage 2 (what to build). This rubric follows the approved [Behavior & scenarios](../../docs/quirk/specs/2026-09-24-interactive-logic-spec-v2/logic.md#behavior--scenarios) and [Decisions Locked](../../docs/quirk/specs/2026-09-24-interactive-logic-spec-v2/logic.md#decisions-locked) contracts.

## When to use

The user explicitly chose interactive when brainstorming offered markdown (the default) or interactive. Do not offer the format again or convert an existing markdown spec to interactive. Follow [Where the specs live](SKILL.md#where-the-specs-live) for the chosen location; an interactive spec has `logic.json` as its source of truth and a generated `logic.md` beside it, both eventually committed.

Choose the final spec location up front but use `$SESSION/spec/<final-slug>` for `<spec-dir>` throughout review, including optional offline or Storybook evidence. Keep evidence links spec-relative. Neither visual-code import nor permanent doc changes are allowed by a visual verdict, stage-1 fold, rejected revision or abandoned session.

## What to write in stage 1

Write `<spec-dir>/logic.json` at `schemaVersion: 2`, `stage: 1`, `requirements: []`, using the `LogicSpecV2` shape in [Data models / schemas](../../docs/quirk/specs/2026-09-24-interactive-logic-spec-v2/tech.md#data-models--schemas) and the page's [TypeScript source of truth](interactive/app/src/spec-types.ts). Include every section [logic-spec.md](logic-spec.md) requires; the Requirements section renders as a single placeholder line until stage 1 is signed. Keep every text field to 10,000 characters or fewer; `validate` rejects a longer one, because the review page would stall rendering it.

- **Behaviors**: a named one-line rule. Every scenario belongs to exactly one behavior.
- **Scenarios**: Given/When/Then plus `alternatives`, grouped under their behavior, plus an optional `example` for any scenario with something to show (data-state parts, a [details section](scenario-examples.md#details-sections), or both), written to [scenario-examples.md](scenario-examples.md) in the same pass. Write a scenario for every case a reviewer could rule on differently: each branch of the rule, each edge case, each known failure mode. There is no per-behavior limit, so never merge or cut a scenario to keep a behavior short; skip only one whose outcome another scenario under the same behavior already shows. A case no behavior's rule covers gets a new behavior rather than a stretched one. Specs written under the old three-per-behavior limit may still carry `extraReason`; it is ignored.
- **Constraints**: non-behavioral requirements of kind `placement`, `verification`, `naming`, or `non-goal`, plus `other` for anything the four don't fit. Include explicit exclusions and their reasons as `non-goal` constraints.
- **Discovery record**: carry agreed terms into the glossary, decisions and their reasons into Decisions Locked, accepted defaults into assumptions (marked `assumed — fast-tracked`), and settled examples and outcomes into the relevant scenarios. Do not turn inactive branches into requirements.
- **Provenance**: a scenario or constraint Claude adds without asking carries `provenance: "claude"` and a `rationale`; anything decided in brainstorming carries the deciding `question` instead. A Claude-added item is preselected — Claude's `then` or `approve` shows as the value — but stays marked as Claude-added until a state entry exists; the preselection is not itself a decision.
- **Screens — Storybook**: for an approved project revision, use existing `verification` constraints per screen/state/variant. In their text link spec-relative `storybook/<revision>/approval.json`, report, each frozen image and runnable source examples; preserve full inventory and sample/environment/theme/shell/font conditions. Follow the [durable acceptance and actual-app comparison protocol](../design/references/storybook.md#5-carry-acceptance-into-either-spec-and-import-project-code) in either execution skill before completion and after relevant fixes. Unverified blocks completion. Changed targets require fresh explicit visual sign-off/export, both revision links and approved changed pairs in an amendment, unchanged unrelated approvals checked with `--previous`/`--updated`, and an app recheck. These links/requirements are constraint text, **not new schema fields**; author `logic.json` and regenerate `logic.md`.
- **Screens — offline sketch only**: for explicit sketch approval, [stage the reviewed version](../design/references/ux-review.md#after-sign-off). Add one `verification` constraint per approved screen/state, worded "<Screen>, <state>: matches mock" and linking `mock/mock.html` and `mock/screens.md` as offline sketch evidence. Review inventory gaps against the decision list and return material in-scope behavior gaps to discovery. Sketch approval gives no exact image acceptance. If review was skipped, record "UX review: skipped" in Decisions Locked and add no screen constraints or staged files for that review. The `logic.json` schema is unchanged.
- Point assumption `affects` and blind-spot `sources` / `resolvedBy` at scenario or constraint ids, not requirement ids — requirements do not exist yet.

Keep IDs unique across every kind — behaviors, scenarios, constraints, assumptions, and blind spots all key one `itemHashes` map — and every cross-reference resolvable.

## The render loop

Use the `render_spec.py` script shipped with `quirk:writing-specs` (Python 3.9+, standard library only):

```text
render_spec.py validate     <spec-dir>
render_spec.py render       <spec-dir> [--prior <export.json>] [--open]
render_spec.py find-export  <spec-dir> [--downloads <dir>]
render_spec.py check-export <spec-dir> <export.json>
render_spec.py fold         <spec-dir> <export.json> [--tech-spec-requested]
render_spec.py reapprove    <spec-dir> <export.json>
render_spec.py challenges   <spec-dir> <export.json> [--json]
```

`<spec-dir>` contains `logic.json`; its basename is the spec `slug`. Before opening a review, run `validate`, then `render --open`; in a companion session run `render` without `--open`, because `--open` launches a separate browser tab (see [Review in a companion session](#review-in-a-companion-session)). `render` writes `review.html`, `logic.md`, and `.gitignore`, and prints the current `renderId`; it is deterministic for identical input. Do not install packages, build the page, or use a network path at spec time, except the local brainstorming companion described below: the page is a local file and the renderer embeds the data in the prebuilt template.

Exit codes: 0 ok, 1 invalid input, 2 usage error, 3 stale render, wrong slug, or stage mismatch, 4 (fold/reapprove) unsigned export or a failed gate named on stderr, 5 (find-export) no export found, 6 the spec is a read-only v1 file — see [v1 specs are read-only](#v1-specs-are-read-only). Stage-3 exports use some codes differently; see [Stage 3: compare approaches](#stage-3-compare-approaches).

Never work around an invalid or stale result by applying its decisions directly.

### Review in a companion session

When a brainstorming companion session is running, the review can run inside it instead of a browser tab, and exports come back without a download. Register the page, then show it as a step:

```text
python3 <writing-html-artifacts>/scripts/companion.py review SESSION <spec_dir>/review.html
```

Show a `spec-review` step with `format: "interactive"`; the companion iframes `/_quirk/review?t=<token>`. Wait for the reviewer with `companion.py next SESSION --after <cursor>`. Each export arrives as a `review-export` event whose payload is `{path, kind, stage?, signed?}`, and the file is already written beside `review.html`. Run `check-export`, `fold`, `reapprove`, and `challenges` on that path unchanged. Outside a companion session the page downloads the export as before.

## Stage-1 feedback rounds

When the reviewer says they exported decisions, or, in a companion session, when a `review-export` event arrives, locate and check the export exactly as v1 does:

```text
render_spec.py find-export  <spec-dir> [--downloads <dir>]
render_spec.py check-export <spec-dir> <export.json>
```

`find-export` searches the spec folder and `~/Downloads` (or `--downloads`) and prints the newest matching export for the current `logic.stage`; a stage-1 export never matches a stage-2 spec, or the reverse. An export found in Downloads is moved into the spec folder, next to `review.html`, and the new path is printed; it stays put if that name is already taken there. If the reviewer pasted Copy into chat, save it as `<slug>-decisions-<YYYYMMDDTHHMMSS>.json` in the spec folder and check that path. `check-export` prints `signed` or `unsigned`; proceed only on exit 0.

For a current **unsigned** stage-1 export:

1. Answer research requests in `research[]` and turn scenario requests into new `scenarios[]`, retaining each request's ID.
2. Apply the reviewer's requested content changes — new or edited scenario and constraint text — to `logic.json`. Rewrite each scenario named in `state.scenarioUpdates` (also `record.scenarios[].update`) as its feedback asks; the rewrite changes the scenario's hash, which clears the request and returns the scenario for a fresh decision. A scenario you leave unchanged keeps its update request, and stage 1 cannot sign while one is open. Read `state.scenarioComments` (also `record.scenarios[].comment`) as the reviewer's notes: answer a question in chat, and rewrite the scenario only when the comment plainly asks for a change. A scenario that carries an `example` is rewritten together with it, Then and example in one edit. When the reviewer picks a different outcome on such a scenario, the page fills `scenarioUpdates` for it automatically ("Rewrite this scenario for the outcome I picked: …"), so rewrite the Then and the example to that outcome unless the reviewer wrote their own update text. A comment is never an update request and never gates sign-off. A rewrite clears the comment by itself. For a comment you answered or acted on without rewriting its scenario, set that scenario's `answeredComment` to the comment text exactly, and the page clears it on the next load; `render --prior` warns when the text doesn't match. Leave `answeredComment` out for a comment you haven't handled. The stage-1 fold removes it.
3. Do **not** write drops, constraint rulings, or rewritten constraint text into `logic.json`; they live only in the export's state and travel forward until the fold. Re-render with `--prior` so unchanged decisions carry into the next review:

   ```text
   render_spec.py render <spec-dir> --prior <export.json>
   ```

Never fold a stale or unsigned export.

## Stage-1 sign-off and fold

Stage 1 signs when every Claude-added scenario and constraint is decided, every scenario is approved or dropped with a reason and no scenario request or update is pending, every constraint is approved, rewritten with text, or rejected with a reason, every assumption is ruled, no approved scenario has an open `[ASK]` in its example, and every active blind spot is either accepted with the reviewer's own sentence or has a research request. Asking for research settles a blind spot the way a verify-first ruling settles an assumption. The fold's `examples` gate refuses (`gate examples: <message>`, exit 4) an approved, non-dropped scenario whose example still has an open `[ASK]` (`open [ASK] in <id>`), and an approved scenario whose outcome the reviewer changed without Claude rewriting its example (`outcome changed on <id>; Claude must rewrite its example first`). The page already prevents both, so the gate only catches a hand-edited or stale export. Run `check-export` first and fold only a current signed export:

```text
render_spec.py fold <spec-dir> <export.json>
```

`fold` applies each scenario's `then` and `dropReason`, each constraint's `ruling` (with `originalText` on a rewrite), and the assumption and blind-spot rulings (an assumption whose certainty the reviewer changed gets the new `certainty` and keeps Claude's as `originalCertainty`; a blind spot settled by a still-unanswered research request gets that request as `researchRequest`), writes `flagged: true` on each scenario the reviewer flagged, then sets `stage: 2`, `status: "Stage 1 approved"`, and a `stage1Pin` — the signed-at time, `renderId`, and the hash of every stage-1 item as signed. It does not write `signoff`. Passing `--tech-spec-requested` here is a usage error; that flag belongs on the [final fold](#final-sign-off-and-fold).

A `flagged` scenario is one the reviewer marked for deeper review in a separate pass. Never set, clear, or act on `flagged` yourself; only the folds write it, and it is left out of item hashes, so it never marks a scenario as changed.

## Derivation

After the stage-1 fold, first answer every blind spot that carries a `researchRequest` (a research request still open at sign-off) with a `research[]` finding whose `requestId` is that request's `id`. Then derive `requirements[]` yourself, plus any [optional views](#optional-views) the requirements support — no page round is needed for this step. Each requirement's `derivedFrom` names one or more approved scenarios (no `dropReason`) or approved/rewritten constraints, never a dropped scenario or a rejected constraint. Derive from each scenario's Given/When/Then text and ignore its `example`; a `*` value is never an expected value (see [scenario-examples.md](scenario-examples.md#downstream-stages)). An open `[ASK]` on a non-dropped scenario is a stage-2 `validate` error, and fixing an example after the stage-1 sign-off goes through the scenario dispute and reopen path below. An approved or rewritten **non-goal** constraint derives one `scope: "out"` requirement, which satisfies the under-derived gate for it. Pre-fill each requirement's `group` and `placement` (in / conditional / out) with your best judgment; the reviewer only needs to move the ones you got wrong, with a reason. Requirements carry no `provenance`, `question`, or `rationale` — `derivedFrom` is their only origin. Re-render so the page shows the stage-2 tabs with stage 1 read-only.

## Optional views

While deriving, also write every optional view the spec's content supports, under `views` in `logic.json`. Validation rejects `views` in stage 1 because views point at requirement IDs, so derivation is the first point where you can add them; add or revise them in any later stage-2 round too. Each view appears on the page only when its data exists, so a view you skip simply never shows.

- **`stateMachine`**: write one when requirements describe something moving through states: a status, lifecycle, or workflow such as a row's update status or a job's progress. States are the distinct conditions a reviewer can name, `entries` are where things start, and every transition names its event and the `reqs` that govern it (plus `blindSpot` when one applies). Drawing it is a completeness check: a state with no way out, or an event with no transition, is a question for the reviewer.
- **`storyMap`**: write one when requirements follow a user journey through ordered steps. `journey` lists the requirement `area`s in journey order, each with a label; `crossCutting` lists areas that apply at every step.
- **`custom`**: a list of task-specific tables, each its own tab. Add one when the reviewer would otherwise have to hold a set of cross-cutting facts in their head: the same facts about each of several subjects (each supported tool's install method and update path), or every piece of user-facing text the spec commits to. Each view has an `id`, a `title`, an optional `intro`, typed `columns`, and `rows` of `cells` keyed by column. Column types:
  - `text` or `markdown`: a string, or `{text, certainty}` when the fact could be wrong; item IDs in markdown become links.
  - `items`: a list of scenario, requirement, constraint, assumption, or blind-spot IDs; requirements moved out of scope show as such.
  - `status`: a short label, colored through the column's `statuses` map from label to `green`, `yellow`, `orange`, `red`, `blue`, or `default`.
  - `quote`: exact user-facing text, with `<...>` for placeholders. `checkedAgainst` names an `items` column in the same row, and `validate`, `render`, and the page all flag any of those items that words it differently.

  Keep to two or three custom views per spec. A new column type is added to the page only when a real need cannot be expressed with these; a one-column `markdown` table is the fallback for content that fits nothing else, at the cost of those checks.

Coverage and Impact × certainty need no data of their own: they appear automatically once requirements exist and, for the heatmap, carry a certainty.

## Stage-2 feedback rounds

Process a stage-2 unsigned export the same way as stage 1, plus disputes:

- A `derivation` dispute: rewrite that requirement's text. Stage 1 and its pin are untouched.
- A `scenario` dispute against target `SC-x`: revise `SC-x` and set `reopened = {requirementId, reason, raisedAt}` on it. Every requirement derived only from that scenario now shows withdrawn; one derived from it and something else shows flagged, not withdrawn.
- Once the reviewer re-approves a reopened scenario on the page and exports again (this export need not be signed), run:

  ```text
  render_spec.py reapprove <spec-dir> <export.json>
  ```

  which clears `reopened` and sets `reapprovedHash` on every scenario the reviewer re-approved against its current hash, then re-derive every requirement whose `derivedFrom` names that scenario.
- Then re-render with the checked export:

  ```text
  render_spec.py render <spec-dir> --prior <export.json>
  ```

`reapprove` is the only command that applies a decision from an unsigned export; it touches nothing but `reopened` and `reapprovedHash` on qualifying scenarios. It exits 4 with `nothing to re-approve` when no scenario qualifies, and 3 on a stale export.

## Final sign-off and fold

Stage 2 signs when no approved stage-1 item is under-derived, every placement move has a reason, there are no scope warnings, unresolved conflicts, or orphans, and `state.disputes` is empty with no scenario left `reopened`. A signed stage-2 export is the approval — there is no second chat approval. Fold it:

```text
render_spec.py fold <spec-dir> <export.json> [--tech-spec-requested]
render_spec.py render <spec-dir>
```

`fold` applies placement, condition, and `reviewReason` as v1 does, moves any `reapprovedHash` into `stage1Pin.itemHashes` and drops the field, applies the reviewer's flag changes to `flagged`, then sets `signoff` and marks the spec `Approved` (or `Approved — Tech spec: requested`). Pass `--tech-spec-requested` here, not at the stage-1 fold, when the user asked for a tech spec.

Only after this fold succeeds, publish and commit `logic.json`, the regenerated `logic.md` and the approved relative evidence in the chosen final directory. Do not publish `review.html`, `.gitignore`, drafts or exports. Offer glossary changes or a qualifying ADR separately as in the [Markdown review gate](logic-spec.md#user-review-gate). Hand off to [subagent-driven-development](../subagent-driven-development/SKILL.md) or [executing-plans](../executing-plans/SKILL.md); execution continues from the published `logic.md` without asking for another approval.

## Stage 3: compare approaches

Use stage 3 when a signed spec has several approach tech specs and the reviewer needs to compare them on one page. It adds a third review step with the comparison, effort, blast radius and trade-offs. It never edits `logic.json` and has no sign-off or fold. Picking an approach still happens outside the page.

Stage 3 appears automatically on the next `render` when the spec is signed (stage 2 folded, `signoff` present) and `<spec-dir>/comparison.json` is valid. Without that file the page renders as before. The coordinator writes `comparison.json` by hand from the approach tech specs; [comparison-schema.md](comparison-schema.md) is the reference for its shape, the size-label points, the `targetHash` rule and the validation rules. `validate` and `render` both check it, and an invalid file exits 1 with a JSON pointer for each problem.

A `comparison.json` beside an unsigned spec is ignored. The command prints `comparison.json ignored: stage 3 waits for stage-2 sign-off` to stderr and stages 1 and 2 render as normal.

Each round runs in this order:

1. Write or regenerate `comparison.json`, then run `render_spec.py render <spec-dir>`.
2. The reviewer reads stage 3, stars must-haves, drafts challenges, and exports.
3. Check the export, then print the challenges:

   ```text
   render_spec.py check-export <spec-dir> <export.json>
   render_spec.py challenges   <spec-dir> <export.json> [--json]
   ```

   `check-export` prints `stage-3: <n> challenges, <m> stars` and exits 0. `challenges` prints them grouped by approach id. Each entry has the requirement id and signed text (or the slice id and name), the current score or size, the reviewer's note, the wanted value, and `target changed` when that score or slice differs from what the reviewer saw. The list ends with the starred requirements. `--json` prints `{"<approach id>": [...], "stars": [...]}` for scripts.
4. Route each approach's challenges to its proponent. The proponent revises or holds the score in its tech spec and writes a reply.
5. Regenerate `comparison.json` with the new scores, the replies (as `history` entries) and a rewritten `guidance`, then run `render` again. Drafts aimed at a changed score return to the reviewer as "needs another look".

Stage-3 exit codes differ from the stage-1 and stage-2 meanings above:

- `check-export` and `challenges` exit 1 when the export fails validation, a challenge target no longer resolves, a star names a requirement that is out of scope or unscored, or `comparison.json` fails to load.
- `check-export` and `challenges` exit 3 with `export belongs to a different spec` when the slug differs, `signed spec changed since this export` when `renderId` no longer matches `logic.json`, or `comparison changed since this export` when `comparisonId` no longer matches the current comparison. Ask the reviewer to export again from the latest `review.html`.
- `fold` and `reapprove` exit 2 with `stage-3 exports carry challenges, not decisions; use check-export or challenges`. Never fold a stage-3 export.
- `find-export` does not look for stage-3 exports. Pass the file path to `check-export` yourself.

## UI feedback

A requested change to the review page belongs in the shared `interactive/app/` source, not in a spec-specific page. From `skills/writing-specs/interactive/app/`, rebuild the committed template with:

```sh
pnpm install --frozen-lockfile && pnpm run build && pnpm run check
```

Build before check: `pnpm run check` now includes a template-freshness check that compares against the freshly built template, so a stale build fails it. The build emits `../review-template.html`. Then re-render the current spec with `render_spec.py render <spec-dir>` so its `review.html` uses the rebuilt template. This build is for shared page changes, never part of ordinary spec authoring.

## Amendments after approval

For a later, user-approved change to a locked decision, add an entry with a `YYYY-MM-DD` `date` and `text` to `logic.json`'s `amendments` array, then update the source content. Regenerate the outputs with:

```text
render_spec.py validate <spec-dir>
render_spec.py render <spec-dir>
```

An amendment that changes a scenario rewrites its example in the same entry; see [the sync rule](scenario-examples.md#keeping-an-example-in-sync). Do not edit generated `logic.md`. The chat approval and dated amendment are sufficient for the spec; do not send the spec through page review again. A changed Storybook visual target still requires the separate [new visual sign-off and scoped comparison](../design/references/storybook.md#7-scoped-reapproval-and-recovery); a spec amendment alone cannot replace an image approval.

## v1 specs are read-only

A `logic.json` at `schemaVersion: 1` still validates and regenerates `logic.md`, and still takes amendments. `find-export`, `check-export`, `fold`, and `reapprove` all refuse it and exit 6 with `read-only v1 spec: page review, check-export, reapprove, and fold are refused; amend logic.json and re-render`; `render --prior` and `render --open` exit 6 before writing anything. Never give a v1 spec a review page — amend `logic.json` directly and re-render instead.

## Self-review

Run the five [logic-spec.md self-review checks](logic-spec.md#logic-spec-self-review) against `logic.json`: scan for placeholders or incomplete sections; check internal consistency; check scope; remove ambiguity; and run the [example check](scenario-examples.md#self-review-check). Also confirm every `dependsOn`, `derivedFrom`, `affects`, `sources`, `resolvedBy`, and `requestId` resolves. Run `render_spec.py validate <spec-dir>`; it checks the schema, unique IDs across every item kind, all cross-references, and, once stage 2 exists, the stage-1 lock. Fix all failures before rendering or hand-off.
