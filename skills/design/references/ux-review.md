# UX review

Share [interactive alternatives](storybook.md#live-interactive-exploration) before detailed
discovery. Review in chat by default when there's no companion. Use the isolated
[Storybook acceptance workflow](storybook.md#1-inspect-choose-and-ask-before-setup) only when exact
evidence is requested or required. The neutral offline path below never grants exact acceptance.

## Standalone chat review

Give the user a direct preview link or file path per surface and variant, say what they can try,
and invite a pick, changes or Skip. Record the selected variant and revision, preview links,
evidence level and remaining behavior questions. Show what wasn't previewed; don't drop those
surfaces from scope. For small changes, revise and verify the affected drafts, then show the
updated links without reopening settled discovery. A direction pick is draft feedback. Use the
[terminal flow](#terminal-flow) for explicit offline sketch approval; neither gives an exact receipt.

## When it runs

Review is part of UI design, and the user can skip it at any point. UI includes screens people use
(web, app or desktop), components, dialogs, flows and generated pages such as HTML reports and
dashboards. Terminal UIs, CLI output and APIs with no screens don't get a UX review stage.

In a delegated review, reuse the [parent's UX review record](../../brainstorming/SKILL.md#ui-experiments-start-as-soon-as-direction-is-known)
and return the verdict there. Finish or skip the selected formal review before presenting
the final design sections. Ask for consent before Storybook setup as described in
[storybook.md](storybook.md#1-inspect-choose-and-ask-before-setup).

## Offline mock path

Use the neutral sketch loop only if the user explicitly chooses it. Offer it if Storybook setup
is declined or the project is unsuitable. Looks right approves the sketch's flow; it gives no
exact Storybook baseline. These sketch rules do not apply to product captures.

Use the companion review loop only in a running app-mode session. For `--terminal` or when the
companion can't run, follow the [terminal flow](#terminal-flow), which works in a fresh session.
The private design session is `$SESSION`. For initialized app mode, locate `$COMPANION` as in the
[companion guide](../../brainstorming/visual-companion.md); its mock schema and harness contract
are in `docs/quirk/specs/2026-11-03-ux-review-step/tech.md`.

## Writing the screen inventory

Write the inventory before the mock. Its entries define what the mock covers and what the spec cites.

- Give each screen of the chosen approach a name, purpose and states: default, empty, loading, error, plus any the approach adds. Put the default first. List omitted states with reasons.
- List the main elements and the repo components they would use. Look up the components before naming them. Mark each element without a match as a gap to carry into the spec.
- If the repo has no component library, write "none (no UI layer)" instead of raising gaps.

For a direct HTML sketch, write the inventory as `screens.md` alongside that version's HTML.
For a registered mock, save JSON for `mock --screens`. Use `skipped_states` for omissions,
`component: null` for gaps, `ui_layer: false` when there is no component library, and a `pin`
key for each listed element. The shape is the `SCHEMA:` screens file in `tech.md`:

```json
{
  "ui_layer": true,
  "screens": [
    {
      "id": "saved-exports",
      "title": "Saved exports",
      "purpose": "List the exports a user saved and start a new one.",
      "states": ["default", "empty"],
      "skipped_states": [{"state": "error", "reason": "the list is served from a local cache"}],
      "elements": [
        {"pin": "new-export-btn", "label": "New export", "component": "Button"},
        {"pin": "date-range", "label": "Date range", "component": null}
      ]
    }
  ]
}
```

For a registered mock, IDs are `[a-z0-9-]{1,40}` and pin keys are unique within a screen and
match `[a-z0-9][a-z0-9._-]{0,79}`. The first screen is the entry screen in either format.

## Writing the mock

Build one HTML file that shows every inventory screen in every listed state. A direct sketch
provides its own screen list, state switcher and narrow/wide views. A mock registered with the
companion holds product screens only because the harness adds those controls. Keep verdicts and
feedback out of the sketch itself.

**Look and content**

- Neutral house style: greys and one accent, system fonts, no brand palette. Color and polish pull review toward style and away from flow.
- When the brainstorm targets the user's own product UI and `.quirk/design/system.md` exists, keep the neutral palette and system fonts but adopt that file's density, spacing base and type scale, so the mock's structure matches the product.
- Real, specific content (names, dates, counts, plausible copy). No lorem ipsum.
- Make the layout reflow at 390px.

**Structure and keys for registered mocks**

- Every screen is an element with `data-screen="<screen-id>"`. Each state variant inside it is a child with `data-state="<state-id>"`. The harness shows the child that matches its state switcher.
- Everything a reviewer might comment on has a unique `data-pin="<key>"` within its screen. The keys in the inventory's `elements` are the ones to use.
- Keys stay the same across versions. A pin follows its key when the element moves, and is marked orphaned when the key disappears, so never rename a key to tidy up. Only drop a key when the element is really gone.

**Navigation and interaction**

- Route with hash links only: `<a href="#/saved-exports">`. An empty hash means the first inventory screen. Every inventory screen must be reachable through the mock's own navigation.
- Show a visible "Not in this mock" note for any unbuilt path. Don't leave dead links or silent no-ops.
- Make the key interactions work: dialogs open and close, tabs switch, forms accept input and show a canned result.
- Embed styles, scripts and assets. Use synthetic data and page-local state only, with no network calls or persistence.

Write a direct sketch as plain HTML, CSS and JavaScript; it must open from disk with no build or
listener. For a registered mock, follow [writing-html-artifacts](../../writing-html-artifacts/SKILL.md).
Use tier 1 (`quirk_html.py build`) by default. Use tier 2 (`build-app`) only when a screen's
interaction needs it, and fall back to tier 1 when `build-app` exits 3. In initialized app mode,
report build progress with `status --stage ux-review --progress 3/5` and a descriptive `--text`.

## Registering a version

Register only in initialized app mode. Register each version before sharing it, then use a new
version for any changes. The companion stores a copy, so editing the source file doesn't change
what the reviewer saw.

```bash
python3 "$COMPANION" mock "$SESSION" "$SESSION/mock/v1.html" --version 1 --screens "$SESSION/mock/screens.json"
python3 "$COMPANION" mock "$SESSION" "$SESSION/mock/v2.html" --version 2 --screens "$SESSION/mock/screens.json" --changed "$SESSION/mock/changed-v2.json"
```

- Versions count up from 1. Registering the latest version again replaces it; skipping a number is an error.
- `--changed` takes `{"changed": ["new-export-btn", ...]}`: the pin keys of elements you changed since the previous version. The harness outlines them when the user turns on Show changes. Leave it off for v1.
- Exit 2 prints `{"error", "field"}`. Fix the named input and register again.
- If the companion is running and you're reviewing there, send the step with `stage: "ux-review"` and wait for events as usual. Otherwise use the [terminal flow](#terminal-flow).

```json
{"v": 1, "kind": "mock-review", "stage": "ux-review", "title": "Review the saved-exports mock", "version": 1}
```

## The review loop

In the running companion, the user's verdict decides the next move. There is no round cap, and
Skip review is always available.

1. Send the `mock-review` step for the newest version. The user clicks through in Interact mode and pins comments in Comment mode.
2. Each pin arrives as a `comment` event whose `block_id` is `mock:v<N>/<screen>/<state>/<pin-key>/x<pct>-y<pct>`. Answer it with `reply` in its thread when you can, and always before the verdict is acted on.
3. On **Needs changes**, the submit event carries the overall comment plus `visited` and `marks`. Reply in every open pin's thread with exactly one outcome:
   - Changed: reply saying what changed and use `--resolve addressed`.
   - Declined: reply with the reason and use `--resolve not-addressed`.
   - Open question: reply that it is carried into design, and don't resolve the thread.
4. Write the next version with the changes, register it with `--changed` listing the pin keys you touched, and send a new `mock-review` step for it.
5. Repeat from step 1.

Replying looks like this:

```bash
python3 "$COMPANION" reply "$SESSION" THREAD_ID --text "Moved to the header on mobile." --resolve addressed
```

**Sign-off rule: never close the step while any pin lacks a reply.** When the user picks **Looks right** and a pin is unanswered, reply to it first and carry it into design as an open question, then close the step. A pin whose element was removed in a newer version stays in its thread and is not re-anchored.

On Looks right, record the approved version and inventory in `design.md` as described below.
Keep the pin history, inventory gaps and open-question pins for the spec.

## Skip review

Skip review is always allowed. Continue design without the visual approval.

- Record "UX review: skipped at v<N>" in `design.md` and return it in the handback. If there was no mock version, record "UX review: skipped".
- Carry open pins and unresolved feedback as questions into the design sections they affect.
- Don't add evidence for a skipped review to the staged spec. Keep any pre-verdict preview in the private session.

## After sign-off

On explicit Looks right for a sketch, record the approved surfaces and states, variant, version,
and evidence links in `design.md`. Label it offline sketch evidence and note whether it was a
direct file or a registered mock. In a delegated review, return that outcome or Skip to the parent
for its UX-review record. Use `decide` only in initialized app mode; don't write a verdict to the
hidden `ux-review` process marker.

A visual verdict does not settle a new behavior question or approve publication. Record material
gaps and dependencies; in brainstorming, return them to the
[discovery round](../../brainstorming/references/frontier.md) before design sign-off. Refresh
only affected states after resolution. For exact Storybook evidence, preserve full coverage under
the [reapproval rules](storybook.md#7-scoped-reapproval-and-recovery); a changed inventory needs a
new full review. Skip review leaves the visuals unapproved; it doesn't discard behavior decisions
raised during review.

For standalone design, hand back the approved version's local evidence links. If an approved
registered mock has no disk preview yet, export it as below to a private `$SESSION/mock-vN/`
directory for that version. If a spec is in scope, stage only the approved evidence at
`SPEC="$SESSION/spec/<final-slug>"`. Choose the staging method from the approval record, even if
the session mode has since changed:

- Direct sketch: copy the approved version's `mock.html` and matching `screens.md` unchanged into `$SPEC/mock/`. Don't register the files or generate `review.json`.
- Registered mock: export the approved version from its initialized app session, which can be stopped. For example, for approved version 3:

  ```bash
  python3 "$COMPANION" mock-export "$SESSION" --version 3 --out "$SPEC/mock"
  ```

  This writes the offline `mock.html`, `screens.md` and `review.json` with pin history.
- Exact Storybook revision: use the [Storybook export protocol](storybook.md#4-register-review-and-export-approval) with the same `SPEC`. Keep the receipt, report, frozen images and archived sources intact.

Cite screens by name in the design. Link the staged files relative to the spec and label offline
files as sketch evidence in the [logic-spec rubric](../../writing-specs/logic-spec.md#writing-it).
Execution rebuilds the sketch in the project's stack; it never lifts mock code. Use the
[actual-app comparison protocol](storybook.md#6-verify-the-built-app-in-both-execution-paths)
only for an approved exact Storybook revision. Don't import sources or publish evidence at visual
approval; publication waits for final spec sign-off.

## Terminal flow

Use a disk preview and ask for a verdict in chat or the terminal. There are no pins or
`mock-review` step. Choose how to produce the preview:

- If app mode was never initialized or companion commands are unavailable, write a self-contained
  `mock.html` and matching `screens.md` in a new private version directory such as
  `$SESSION/mock/offline-v1/`. Do not start the companion, create app state or call `mock`,
  `mock-export` or `decide`.
- With usable companion commands and an existing `state/mode.json` marking the session as app mode
  (`"mode": "app"`), you can register the product-only mock as above even with the listener stopped.
  Export a session-only preview with `mock-export "$SESSION" --version N --out "$SESSION/mock-vN"`,
  substituting the version number for `N`.

For either preview, check that the page opens from disk and that its screen, state, viewport and
key interaction controls work. Say if you couldn't verify it. Share the HTML and inventory paths,
name the version and its coverage, and say what to try. Ask through chat, `orca ask`, or
`AskUserQuestion` for one verdict on that version:

- Looks right: record explicit approval of that version as [offline sketch evidence](#after-sign-off).
- Needs changes: ask what to change and which screen or state it affects. Record the feedback,
  save a new version with its matching inventory, say what changed and ask again. Keep earlier
  versions intact.
- Skip review: [record Skip](#skip-review) and continue without staging the sketch.
