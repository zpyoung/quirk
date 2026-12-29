# Writing the Logic Spec

The rubric `quirk:brainstorming` follows once the user has approved the design: what `logic.md`
contains, how to self-review it, and the review gate that must pass before implementation starts.

A logic spec is the **approved, human-facing record of what is being built and why** — the document
the user read and signed off on. It is never silently overridden downstream.

**Where it lives:** see [Where the specs live](SKILL.md#where-the-specs-live).

## Writing it

- Write the validated design (logic spec) to `docs/quirk/specs/YYYY-MM-DD-<topic>/logic.md`
  - (User preferences for spec location override this default)
- Use elements-of-style:writing-clearly-and-concisely skill if available
- Cover: conceptual model, data flow (prose), key decisions & rationale, behavior & scenarios, scope
  & non-goals, glossary — precise architecture, components, error handling, and testing belong in
  the tech spec authored later at execution when warranted (see [tech-spec.md](tech-spec.md)); name
  file-level structure here only when it is itself the user-facing decision
- Give each scenario with something to show an example per [scenario-examples.md](scenario-examples.md): Data before, Walkthrough and Data after, a [details section](scenario-examples.md#details-sections), or both, written in the same pass as the scenario
- Include these sections, in addition to the coverage above:
  - **Decisions Locked** — the gray-area decisions confirmed during drill-in (one bullet per locked decision, grouped by area)
  - **Industry Insights** — distilled key findings from research agents, with source URLs; mark "(offline mode — validation pending)" if research was skipped
  - **Deferred Ideas** — anything captured by the Scope Creep Guard (or "None — discussion stayed within scope")
  - **Glossary** — terms and definitions a reader needs to follow the spec
  - **Status** — one line recording the spec's current state (e.g. "Draft", "Approved", "Tech spec: requested")
  - **Amendments** — under a `## Status & amendments` heading, a dated `**Amendments:**` log entry for any change to a locked decision made after approval
- When the brainstorm approved a Storybook revision, include **Screens** using the [durable acceptance protocol](../brainstorming/references/storybook.md#5-carry-acceptance-into-either-spec-and-import-project-code): link spec-relative `storybook/<revision>/approval.json`, report, every frozen image by screen/state/variant, and runnable source examples. Preserve the complete inventory and sample/environment/theme/shell/font conditions. Acceptance requires both execution paths to compare the actual built route against this bundle before completion and after relevant fixes; unverified blocks completion. A changed target requires explicit new visual sign-off, a fresh export and a dated amendment linking both revisions and the approved changed pairs; preserve untouched approvals using `--previous`/`--updated`, then recheck. No sketch or unavailable UI grants exact approval.
- Only when the brainstorm signed off an **offline UX mock**, include a **Screens** section linking `mock/mock.html` and `mock/screens.md`, listing each screen/state with an acceptance item (for example "Saved exports, empty state: matches mock"). Every gap in `screens.md` becomes an open question. This is a neutral sketch, not exact image acceptance. When the review was skipped, record "UX review: skipped" in Decisions Locked instead and write no Screens section.
- Commit the logic spec to git

## Logic-spec self-review

After writing the logic spec, look at it with fresh eyes:

1. **Placeholder scan:** Any "TBD", "TODO", incomplete sections, or vague requirements? Fix them.
2. **Internal consistency:** Do any sections contradict each other? Does the architecture match the feature descriptions?
3. **Scope check:** Is this focused enough for a single implementation plan, or does it need decomposition?
4. **Ambiguity check:** Could any requirement be interpreted two different ways? If so, pick one and make it explicit.
5. **Example check:** Does every example agree with its Then, and is each open `[ASK]` a question the design didn't already answer? See [scenario-examples.md](scenario-examples.md#self-review-check).
6. **Screens check:** For Storybook, does Screens link the exported receipt, runnable sources and every image by state/variant, preserve full inventory/conditions, and require actual-route comparison and scoped reapproval per the [operational reference](../brainstorming/references/storybook.md)? For an offline mock, does it cover every screen/state in `mock/screens.md` with an acceptance item and every gap as an open question? Never conflate the two paths.

Fix any issues inline. No need to re-review — just fix and move on.

## User Review Gate

After the spec review loop passes, ask the user to review the written spec before proceeding:

> "Logic spec written and committed to `<path>`. Please review it and let me know if you want to make any changes before we move to implementation — for larger work, the execution skill may first author a tech spec from it."

List every open `[ASK]` with its scenario when you present the spec. Each answer goes into that scenario's Then (or becomes a new scenario) before approval, and you rewrite the example to match; see [scenario-examples.md](scenario-examples.md#keeping-an-example-in-sync).

Wait for the user's response. If they request changes, make them and re-run the spec review loop.
Only proceed once the user approves.

**Tech-spec request capture.** If the user's approval also asks for a tech spec, record
`Tech spec: requested` in the logic spec's `Status` line and commit that update before handing off
to the execution skill — this is what lets [tech-spec.md](tech-spec.md)'s complexity-tier gate read
the request later without re-asking.
