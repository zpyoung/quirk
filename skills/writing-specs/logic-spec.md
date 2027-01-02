# Writing the Logic Spec

The rubric `quirk:brainstorming` follows once the user has approved the design: what `logic.md`
contains, how to self-review it, and the review gate that must pass before implementation starts.

A logic spec is the **approved, human-facing record of what is being built and why** — the document
the user read and signed off on. It is never silently overridden downstream.

**Where it lives:** see [Where the specs live](SKILL.md#where-the-specs-live).

## Writing it

- Choose the final path `docs/quirk/specs/YYYY-MM-DD-<topic>/logic.md` (or the user's preferred path). Write the draft to `$SESSION/spec/<final-slug>/logic.md`, using the final directory's basename. Keep offline mock and Storybook evidence beside the draft, with spec-relative links. Do not write into the final location yet.
- Use elements-of-style:writing-clearly-and-concisely skill if available
- Cover: conceptual model, data flow (prose), key decisions & rationale, behavior & scenarios, scope
  & non-goals, glossary — precise architecture, components, error handling, and testing belong in
  the tech spec authored later at execution when warranted (see [tech-spec.md](tech-spec.md)); name
  file-level structure here only when it is itself the user-facing decision
- Give each scenario with something to show an example per [scenario-examples.md](scenario-examples.md): Data before, Walkthrough and Data after, a [details section](scenario-examples.md#details-sections), or both, written in the same pass as the scenario
- Include these sections, in addition to the coverage above:
  - **Decisions Locked** — settled decisions grouped by area with their rationale; distinguish accepted defaults as `assumed — fast-tracked` from confirmed answers
  - **Industry Insights** — distilled key findings from research agents, with source URLs; mark "(offline mode — validation pending)" if research was skipped
  - **Deferred Ideas** — anything captured by the Scope Creep Guard (or "None — discussion stayed within scope")
  - **Glossary** — agreed terms and definitions a reader needs to follow the spec
  - **Scope & non-goals** — explicit exclusions with reasons; don't reintroduce inactive branches as requirements
  - **Status** — one line recording the spec's current state (e.g. "Draft", "Approved", "Tech spec: requested")
  - **Amendments** — under a `## Status & amendments` heading, a dated `**Amendments:**` log entry for any change to a locked decision made after approval
- When the brainstorm approved a Storybook revision, include **Screens** using the [durable acceptance protocol](../design/references/storybook.md#5-carry-acceptance-into-either-spec-and-import-project-code): link spec-relative `storybook/<revision>/approval.json`, report, every frozen image by screen/state/variant, and runnable source examples. Preserve the complete inventory and sample/environment/theme/shell/font conditions. Acceptance requires both execution paths to compare the actual built route against this bundle before completion and after relevant fixes; unverified blocks completion. A changed target requires explicit new visual sign-off, a fresh export and a dated amendment linking both revisions and the approved changed pairs; preserve untouched approvals using `--previous`/`--updated`, then recheck. No sketch or unavailable UI grants exact approval.
- For an explicitly approved offline UX sketch, [stage the reviewed version](../design/references/ux-review.md#after-sign-off). Include a Screens section linking `mock/mock.html` and `mock/screens.md` as offline sketch evidence, with an acceptance item for each approved screen/state (for example "Saved exports, empty state: matches mock"). Reconcile inventory gaps against settled decisions and reopen discovery for material in-scope behavior gaps. Sketch approval gives no exact image acceptance. If review was skipped, record "UX review: skipped" in Decisions Locked and add no Screens entry or staged files for that review.

## Logic-spec self-review

After writing the logic spec, look at it with fresh eyes:

1. **Placeholder scan:** Any "TBD", "TODO", incomplete sections, or vague requirements? Fix them.
2. **Internal consistency:** Do any sections contradict each other? Does the architecture match the feature descriptions?
3. **Scope check:** Is this focused enough for a single implementation plan, or does it need decomposition?
4. **Ambiguity check:** Could any requirement be interpreted two different ways? If so, pick one and make it explicit.
5. **Example check:** Does every example agree with its Then, and is each open `[ASK]` a question the design didn't already answer? See [scenario-examples.md](scenario-examples.md#self-review-check).
6. **Screens check:** For Storybook, does Screens link the exported receipt, runnable sources and every image by state/variant, preserve full inventory/conditions, and require actual-route comparison and scoped reapproval per the [operational reference](../design/references/storybook.md)? For an offline mock, does it cover each screen/state with an acceptance item and reconcile the inventory's gaps? Never conflate the two paths.

Fix self-review issues in the staged draft before asking the user to sign off.

## User Review Gate

After self-review, present the staged file in the Markdown `spec-review` step, or show its path and request explicit approval in terminal mode. Reply to section comments; revise and request fresh sign-off on changed content. If a comment reveals a material behavior gap, reopen discovery before asking for sign-off again. List any `[ASK]` with its scenario and resolve it before approval; put the result in the Then or a new scenario and [rewrite the example to match](scenario-examples.md#keeping-an-example-in-sync).

After Sign off, set the Status to Approved and publish only the approved spec and its approved evidence to the chosen final location. Commit those files, not session drafts, review exports or review-only source outside the frozen evidence. If the user declines or leaves the session, do not change permanent docs. Offer project glossary updates separately; offer an ADR only for a hard-to-reverse, surprising, genuine trade-off. Neither is authorized by spec sign-off alone.

**Tech-spec request capture.** If the user's approval also asks for a tech spec, record
`Tech spec: requested` in the logic spec's `Status` line and commit that update before handing off
to the execution skill — this is what lets [tech-spec.md](tech-spec.md)'s complexity-tier gate read
the request later without re-asking.
