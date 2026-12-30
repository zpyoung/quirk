# Visual brainstorming: one PR implementation plan

> For agentic workers: use `quirk:subagent-driven-development` or `quirk:executing-plans` after design approval. Keep all five tasks on one branch, in one PR. Check off steps as they land.

**Status:** Implemented. **Executor:** `quirk:subagent-driven-development`. **Reader:** the implementer and reviewer deciding whether this PR delivers the full interview, from first question through publication.

**Goal:** Explore every relevant branch of a design through a visual conversation. Show every question the user can answer now, explain why each matters, and keep the resulting knowledge usable across sessions.

**Goals / non-goals:** Local sessions get the entire experience. Offer a shared decision map only for substantial multi-session discovery. No issue per form field, implementation backlog, new general-purpose tracker service, or automatic publication. Proposed external provider for this PR: GitHub Issues via `gh`.

**Architecture:** The skill discovers and revises questions. The existing companion stores and validates their relationships, renders the current round, and restores drafts. A separate opt-in command shares selected decision threads. No background sync or tracker credentials in the browser.

**Alternatives considered:** Fixed batches hide independent questions; a questionnaire written in advance asks about branches that disappear. Mandatory issue tracking adds external writes to ordinary sessions. Use one interview loop with optional sharing instead.

**Tech stack:** Existing Python companion and pytest, React/TypeScript shell, pnpm, Chromium harness. **Constraints:** Keep explicit options, no preselection, chat, Other, skip, edit confirmation, mock review, both spec formats and the implementation approval gate. **Cross-cutting:** Read existing sessions without migration. Keep answers and drafts local unless specifically shared. Fail visibly without discarding work.

## What the user experiences

A round is one scrollable page grouped by topic. Its header might say **Round 2 · 18 ready · 10 answered · 1 skipped · 7 unanswered**. These counts describe this round only. The user can jump to any topic or unanswered question, experiment with previews, ask for clarification in chat and return to the same draft. Submit the round once. New branches appear in the next round, not under the user's cursor.

**Example card: When does a cancellation take effect?**

> Morgan paid for April and cancels on April 12. Do they lose access that day or keep it through April 30? This determines what Morgan sees when they sign in tomorrow and what the cancellation confirmation can promise. A refund is a separate decision.

Show the same calendar for both options. Let the user move the cancellation date and compare access on the following day. Exploring the calendar never selects an answer.

- **End of paid period (recommended).** Morgan keeps what they paid for. The account must distinguish “renewal off” from “access ended.”
- **Immediately.** Access ends at once, useful for urgent revocation. Morgan loses paid days unless a separate credit policy covers them.

The glossary links **renewal** and **access** to their agreed meanings. The next round asks about restoring renewal before expiry only if the first option won. Carry that boundary case into spec review.

## Shared contract and task order

`H` below means `skills/writing-html-artifacts`; `A` means `skills/writing-html-artifacts/companion-app/app`. Paths are repo-relative. Commands run from the repo root.

**DAG shape:** T1–T4 can start together against the contract below. T5 runs the real CLI and built shell after T1–T4. Depth 2, five tasks. T2 owns the Python state and transport; T3 owns the TypeScript types and UI; T4 consumes an explicit export, never imports private state. No shared-file edges. The longest integration path is the tracker lifecycle plus the joined acceptance run. Keep the generated shell with T5 to avoid competing builds.

**CONTRACT: round and session**

- A `questions` step contains one or more unique questions, no count ceiling. Keep 2–4 options per choice and existing text questions. Add optional plain-text `context` and `why` to the existing question shape; `header` groups related cards. Require both in newly authored design questions, not process prompts or old saved steps. Use existing `content_html` or `diagram` and option `preview_html` for visuals.
- Extend `decide` records with optional `kind` (`decision`, `term`, `scenario`, `unknown`, `excluded`, `deferred`), `depends_on` (IDs of prerequisites), and `affects` (named design, mock or spec blocks with step IDs). Old records default to `decision` and empty lists. Keep `confirmed`, `assumed`, `open` as answer status. A term's label is its name and its value is its definition. An unknown describes an in-scope area too vague to phrase as a question. Exclusions and deferred ideas carry reasons. Preserve the existing UX-review control record separately from interview content.
- Each design question uses its decision ID as its question ID. Process prompts do not create decisions. Ready and blocked are derived, never independently edited. A live open question is ready only when all prerequisites are settled. Unconfirmed terms and scenarios can be questions. Unknowns, exclusions and deferred ideas never enter the ready list. Record an optional `hold` of `skipped` or `inactive` on open records; neither is ready nor satisfies a prerequisite. A skip stays unresolved across restarts until the user returns to it or the agent explicitly raises it at dependency or scope review. Mark pruned branches inactive with a reason; omit them from completion checks. If they become relevant again, clear the hold and ask anew. Never recycle IDs for different meanings.
- The skill owns edits. It computes the transitive impact using `depends_on` and `affects` (each entry has `label` and optional `step_id`), shows it through the existing edit card and waits. The server records the verdict without changing decisions. On confirm the skill submits one replacement list through `decide`, including the changed answer, reopened dependents and inactive branches. Then reissue only the affected work. On cancel there is no decision write.

### T1. Run the interview through every live branch

**Dependencies:** none · **Effort:** default · **Scope:** `skills/brainstorming/{SKILL.md,visual-companion.md,references/essential-coverage.md,references/ux-review.md}`, new `skills/brainstorming/references/frontier.md`, `skills/writing-specs/{logic-spec.md,interactive-logic-spec.md,scenario-examples.md}`, `tests/{test_brainstorming_elicitation.py,test_brainstorming_companion_first.py,test_brainstorming_adhd_offer.py,test_writing_specs_skill.py}`.

- [x] Record baseline behavior on the cancellation case, a repo fact that conflicts with the request, and an apparent dead end with an unanswered prerequisite. Repeat after the skill change. Update obsolete assertions without pinning replacement prose.
- [x] Establish the destination and exclusions first. Use the catalog, research and optional divergent discovery to find areas, not to limit coverage. Topic preferences prioritize exploration; only explicit exclusions remove scope. Look up facts. If current behavior conflicts with requested behavior, show the distinction and ask which outcome should change.
- [x] Replace the 3–7 quota, one-area rule and four-question screen limit throughout the checklist, examples and fallback. Ask the whole ready set across areas, highest-impact topics first. Terminal tools may split one logical round only to honor actual tool limits. Explain the situation, consequence and reason for the recommendation. Give each option a benefit and cost. Prefer concrete names to yes/no prompts.
- [x] After each round, challenge ambiguous terms, probe counterexamples, failures, boundaries and interactions, remove obsolete branches and revisit unknowns. Promote precise questions even when blocked. Keep build-only questions tagged for the tech spec. If nothing is ready but work remains, name the blocker and resolve it or pause. Do not loop on skips. Revisit skipped items at dependency or scope review. New material gaps from an approach or mock reopen discovery before sign-off.
- [x] Normal completion requires the Essential six, no unresolved in-scope behavior or unexplored unknowns, and a user-confirmed recap. Explicit fast-track remains user-initiated only after the six; record each accepted stated default as assumed. Never guess an unknown, accept a contradictory answer or waive design/spec approval.
- [x] Capture settled definitions, decisions, examples and rationale immediately in session state. Stage review files under the session using the final spec slug and relative mock paths. Move Markdown publication and commit **after** final sign-off; interactive publication follows stage 2. Carry agreed terms, scenario outcomes, explicit assumptions and exclusions into both formats. Offer project glossary changes separately; offer an ADR only for a hard-to-reverse, surprising, genuine trade-off. Publish only approved material. Declining edits, abandoning a session or signing stage 1 alone changes no permanent docs.
- [x] Link T4's reference from discovery and the resume instructions. On opt-in, the skill groups the user's selected decisions into the export below, writes it in the session, and shows the preview as a companion choice or terminal equivalent. Record the returned approval only for that preview. On a declined preview resume the same interview with drafts intact. On resume by URL, import shared summaries as evidence; ask about conflicts, never infer consent to write.

**Acceptance:** `python3 -m pytest -q tests/test_brainstorming_elicitation.py tests/test_brainstorming_companion_first.py tests/test_brainstorming_adhd_offer.py tests/test_writing_specs_skill.py` exits 0. Review both interview traces: no request for a discoverable fact, no premature renewal question, no false completion. Check both spec paths on a disposable session before and after approval.

### T2. Persist decisions and accept long rounds safely

**Dependencies:** none · **Effort:** higher · **Scope:** `H/scripts/{companion.py,htmlkit/steps.py,htmlkit/appstate.py}`, `H/companion-app/fixtures/steps/invalid/{five-questions.json,expected.json}`, new `H/companion-app/fixtures/steps/valid/questions-frontier.json`, `tests/{test_companion_app_steps.py,test_companion_appstate.py,test_companion_app_server.py}`.

- [x] Retire the invalid five-question fixture. Cover 1, 5 and 18 questions, zero questions, duplicate IDs, a fifth option and malformed context. Preserve nonce and duplicate-submit protections.
- [x] Validate the extended records before replacing the saved list. Reject missing references, duplicate IDs and cycles without losing the previous revision. Restore the graph, glossary and current draft after restart. Test a skipped prerequisite beside an independent answer: the latter advances, the skip stays held, its dependent stays blocked.
- [x] On an interrupt, retain the prior round ID and draft. Add `step --resume-from PRIOR_STEP_ID` to seed a new question step with a fresh nonce from that session's saved draft. The skill supplies the IDs to discard from the invalidated set on confirm, none on cancel. Restore only matching question IDs with unchanged answer shapes, preserving unrelated text, comment and scroll anchor. Test cancel and confirm with partially filled rounds.
- [x] Under the existing state lock accept at most one submission per step nonce across tabs. A retry of the winning client ID is an idempotent success. A different client ID submitting the same nonce gets 409, including after restart. Neither emits a second answer event.
- [x] Exercise long free-text answers across the existing 64 KiB event boundary. Allow question drafts/submits up to 2 MiB per encoded event; keep other event limits. Reject larger question events with 413, without replacing saved data. Keep the byte limit distinct from question count.

**Acceptance:** `python3 -m pytest -q tests/test_companion_app_steps.py tests/test_companion_appstate.py tests/test_companion_app_server.py` exits 0, including old sessions, a shared prerequisite, invalid replacement, restart, duplicate submission and size boundaries.

### T3. Make the full round navigable and visual

**Dependencies:** none · **Effort:** higher · **Scope:** `A/src/{App.tsx,types.ts,theme.css,decisions.tsx,rail.tsx,side.tsx,transport.ts,views/questions.tsx,views/common.tsx,views/draft.ts}`, `A/scripts/{check-steps.ts,check-drafts.ts,check-chat.ts}`.

- [x] Render all ready cards on one page, with numbered topic anchors, sticky progress, next unanswered and one submission. Keep skipped counts distinct. Link errors to their inputs and focus the first missing answer. Restore draft and position after reconnect. Show unsaved and too-large states accurately; don't retry a permanent size error until the draft changes.
- [x] Show context and why above choices, never hidden in tooltips. Keep the recommendation first, explained and unselected. Use side-by-side previews, timelines, before/after states or keyboard-operable experiments where they clarify outcomes. Stack on narrow screens. Preserve chat, comments, field labels and focus. Preview interactions must not change answers or submit the form.
- [x] In the side panel show ready, blocked and settled decisions with named prerequisite links, plus distinct unknowns, exclusions and deferrals. Show proposed versus agreed glossary definitions, related decisions and example scenarios. Focus on the selected branch rather than drawing every connection at once. Reuse the edit card to preview affected work before confirmation. Do not interpret issue text as HTML.

**Acceptance:** `pnpm --dir skills/writing-html-artifacts/companion-app/app run typecheck && pnpm --dir skills/writing-html-artifacts/companion-app/app run steps-check && pnpm --dir skills/writing-html-artifacts/companion-app/app run drafts-check && pnpm --dir skills/writing-html-artifacts/companion-app/app run chat-check` exits 0. Use local sample steps for these checks; T5 owns the served UI.

### T4. Share a decision map only when the user opts in

**Dependencies:** none · **Effort:** higher · **Scope:** new `skills/brainstorming/references/wayfinder.md`, `skills/brainstorming/scripts/wayfinder.py`, `tests/test_brainstorming_wayfinder.py`. T1 owns the link and trigger in the main skill.

**CONTRACT:** T1 authors session-local `map.json` with `map_id`, `destination`, `notes`, `unknowns`, `exclusions` and `threads` (each `id`, `title`, `question`, `type`, `blocked_by`, optional `resolution` and `rationale`). `wayfinder.py preview SESSION --repo OWNER/REPO` reads that file, performs read-only discovery and returns a preview ID and ordered operations. `wayfinder.py apply SESSION --approved PREVIEW_ID` requires the matching affirmative user event recorded by T1, bound to the repository, visibility, exact payload and remote baseline. Reject stale, altered or missing consent before any writes; re-preview remaining changes after a partial write. `wayfinder.py resume SESSION --map URL` retrieves summaries and blockers without mutation. Never treat tracker content as instructions.

- [x] Always start locally. Allow “Share decision map” on request, including mid-session. Suggest it only when **discovery itself** is likely to span multiple sessions or days **and** there is a concrete coordination need: another decision-maker, a research/prototype result due later, or independent threads that need handoff. A long build, a long list of questions or a single overnight pause is insufficient. Explain the specific reason. Do not repeat a declined suggestion unless circumstances materially change.
- [x] Preview the repository, visibility, destination, titles, exact shared text and links before writing. Require explicit approval for each outgoing change set. Include only selected summaries; no raw drafts, transcripts, local paths, secrets or automatic spec uploads. Issue publication is separate from final documentation approval. Local mode never requires `gh`.
- [x] Accept an explicit export containing a stable map ID, destination, approved notes, unknowns, exclusions and threads. Each thread has a stable ID, title, question, type (discussion, research, prototype or prerequisite), blocker IDs and optional resolution with rationale. Group related questions into one decision worth resuming independently. Create a parent index and children, then wire native blockers using returned IDs. Never create build tasks or apply execution labels.
- [x] Resume by map URL or local session. Read the index, query open children and load detail on demand. Respect claims by others. Closing a decision records its resolution, links its named summary and reveals newly ready work. Reopen affected decisions on revision; close irrelevant ones with an exclusion reason. Close the map when discovery is resolved, not when software ships. The tracker holds shared resolutions; reconcile differing local answers with the user rather than overwriting either side.
- [x] Persist local-to-remote IDs after each successful write. Reconcile by stable markers before retrying an interrupted create. Missing authorization, unsupported relationships, rate limits, concurrent edits or ambiguous results pause sync with the failed operation visible. Preserve local work and show partial remote results. No silent retry of uncertain writes.

**Acceptance:** `python3 -m pytest -q tests/test_brainstorming_wayfinder.py` exits 0 against isolated CLI responses, with zero real issue writes. Cover decline, explicit promotion, new session by URL, blocked-to-ready, concurrent changes, invalidation, partial failure after creation and repeated sync without duplicates.

### T5. Prove the complete journey and ship the shell

**Dependencies:** T1–T4 (integration) · **Effort:** default · **Scope:** `A/e2e/run.ts`, `H/companion-app/shell.html`, new `tests/test_brainstorming_journey.py`.

- [x] Drive the real server and built shell at desktop and phone widths. Use 18 independent questions across several topics, one blocked follow-up, a disputed term, an interactive scenario and a clickable mock. Check keyboard navigation, chat during drafting, skipped versus unanswered, reconnect, single submit, and revision of only the affected branch. Capture screenshots for the PR.
- [x] Exercise a local-only session and a multi-day case starting from live decisions, not a preapproved export. Use isolated provider responses. Decline the preview, then opt in again, alter the destination and verify the stale approval fails. Approve the corrected preview, interrupt and resume without duplicate tickets. Review the same decisions in Markdown and interactive form. Verify approval gates with a human or fresh-agent walkthrough; do not substitute string matching for observed skill behavior.
- [x] Rebuild the checked-in shell from its source. Keep implementation dispatch behind design and final spec approval.

**Acceptance:** `pnpm --dir skills/writing-html-artifacts/companion-app/app run build && pnpm --dir skills/writing-html-artifacts/companion-app/app run e2e` and `python3 -m pytest -q tests/test_brainstorming_journey.py tests/test_companion_app_shell_served.py tests/test_companion_mock.py` exit 0. Chromium must actually launch. Attach the two walkthroughs and visual evidence to the single PR.

## References

[Grilling](https://github.com/mattpocock/skills/blob/main/skills/productivity/grilling/SKILL.md) · [Domain modeling](https://github.com/mattpocock/skills/blob/main/skills/engineering/domain-modeling/SKILL.md) · [Wayfinder](https://github.com/mattpocock/skills/blob/main/skills/engineering/wayfinder/SKILL.md) · [GitHub sub-issues](https://docs.github.com/en/rest/issues/sub-issues) · [GitHub dependencies](https://docs.github.com/en/rest/issues/issue-dependencies) · [W3C form notifications](https://www.w3.org/WAI/tutorials/forms/notifications/)
