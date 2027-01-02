---
name: design
description: Use when asked to explore a UI redesign, make a clickable mockup, prototype a page or flow, compare interactive alternatives, or resume, refine, review or finalize a UI draft. Uses the project's Storybook when available. Not for production implementation, auditing shipped UI, or troubleshooting Storybook.
---

# Explore UI through prototypes

Start from chat with `/quirk:design <request>`, or take a brief from `quirk:brainstorming`. The brief carries the goal, consumers, constraints, scope and exclusions, known decisions, and optionally a session path. Use what's known and ask only what blocks a useful first preview. Don't invoke brainstorming from design or invoke design recursively.

## Choose a private session before writing

Resume from the existing `design.md` or use the supplied parent session. For a new standalone session, prefer a private, user-only directory outside any checkout. Share the path so the user can resume it. Never put session files in the disposable preview copy.

Inside a Git checkout, use `.quirk/design/sessions/<topic>/` or a supplied session **only if the entire directory is ignored and no contents are tracked**. From the repository root, `git check-ignore -q -- "$relative_session/"` must succeed and `git ls-files --cached -- "$relative_session/"` must succeed with no output. Check the directory, not just `design.md`: `state/`, drafts, screenshots and `accepted/` must stay private too. Recheck on resume and before exporting. If the path redirects through a symlink, either check fails, or protection is uncertain, use a private external directory. Don't change Git rules, relocate user files or silently switch an active parent's session; ask the parent to resolve an unsafe path.

## Map the product before choosing what to prototype

Match the inventory to the request. For a toolbar, identify its host and affected states. For a product, trace navigation, routes, views and stories across entry points. Distinguish a different workflow from the same screen at another width. Label proposed or unverified surfaces. Show what you'll preview first and what's still in scope. Prioritizing one task doesn't exclude the rest; change scope only when the user says so.

## Show something interactive before detailed discovery

Increase fidelity only when it helps answer the next question. Start with believable fixtures and just enough shell, states and interactions to compare the options. Use the real project patterns and add fidelity as decisions settle. For broad changes, show genuinely different directions side by side on the same tasks; build independent variants in parallel when useful and permitted. If a decision needs an answer before the prototype can demonstrate it, ask then. Leave the rest visible as assumptions or open questions.

Use the [Storybook protocol](references/storybook.md) for authorized live exploration, fallback options, setup consent, isolation and exact acceptance. Share direct links in the full local manager as soon as the drafts are usable, before captures or CI. Don't bypass project policy. Keep [offline sketch](references/ux-review.md) and Skip available, and say what evidence each path gives. The existing companion is optional for structured brainstorming and required for the exact receipt protocol. Don't add a new runtime.

If available and useful, use `component-docs` to find supported components, `write-stories` for named cases, `quirk:interface-design` for craft guidance, `ui-review` for critique, and `test-stories` for interactions that need checking. Use only the relevant guidance within the review workspace. Missing helpers don't block design, and none authorizes production edits.

## Resume at the decision in front of you

On resume, disambiguate only if needed. Use `design.md` to find the editable workspace, base revision, draft paths and restart instructions. Verify that the preview serves that revision and state before sharing a link. If the server stopped, follow the preview protocol to restart it with permission or fall back. Reuse the brief, fixtures, viewport, theme and named interaction state instead of repeating research or setup.

Keep the record brief. Update only what changed after feedback. For each entry point track scope (redesign, retain or exclude), progress (unexplored, exploring, refining or approved), state, variant, revision, evidence and open questions. Record shared dependencies so a change reopens only the decisions it affects. Never store secrets or live user data.

Pick the mode from the request; no separate intake:

- **Explore:** compare directions early and ask what to keep or discard.
- **Refine:** change only the named surface, state or interaction. Show that preview first. Don't regenerate alternatives or an entire review collection for a small edit.
- **Experiment:** keep the baseline; try a separately named variation so the user can compare, combine or revert.
- **Review:** anchor findings and replies to the surface, state, variant and revision. “I like B” selects a direction, not an approval. Apply feedback to the working draft; never overwrite a frozen target.
- **Finalize:** confirm exactly which surfaces, states and revision the user approves. Preserve unrelated approvals; follow the Storybook protocol if exact acceptance is requested or required. Chat approval of a direction or an offline sketch never grants an exact receipt.

## Return the scope and the evidence, then stop

Return the session path and, for each surface, its real or proposed entry point, scope and status (including anything unchanged, excluded or pending), chosen variant/revision, working preview or durable artifact, evidence level (live exploration, offline sketch, exact receipt, or none), decisions and unresolved behavioral questions. Label stopped previews and name partial coverage. In a delegated run, hand this back to brainstorming; standalone, hand it to the user. Stop at design: no production edits, spec sign-off or implementation handoff.

## Example: redesign Issues without losing the flow

For “Redesign Issues,” trace how someone finds, opens and creates an issue before focusing on a composer. Prototype a list with an inline detail pane and a list that opens a dedicated detail screen. Link both stories and say that creation and replies are still pending. If the user approves the list, picks the detail pane and asks to move one detail action, revise that story and keep the list approval. Return the chosen revision and links, show which screens and states were reviewed, and keep “Should Back restore the prior filters?” open if the prototype didn't settle it.
