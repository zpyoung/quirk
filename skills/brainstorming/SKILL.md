---
name: brainstorming
description: "Required before creating features, building components, adding functionality or changing behavior. Explores requirements and gets design and spec approval; delegates UI prototyping to quirk:design. A direct quirk:design request does not require brainstorming."
---

# Brainstorming Ideas Into Designs

Help turn ideas into fully formed designs and specs through natural collaborative dialogue.

Establish the outcome and scope. For UI work, let the user try interactive alternatives early, then use what the prototypes reveal to settle observable behavior. Present the final design, get it approved, and get separate sign-off on the written logic spec before execution.

Brainstorming is companion-first when the user wants the structured browser flow, with a terminal path for opt-out or fallback. The companion coordinates the parent brainstorm; Storybook is the UI design workspace. The companion is required only for the [exact Storybook receipt workflow](../design/references/storybook.md#4-register-review-and-export-approval).

<HARD-GATE>
Do NOT invoke an implementation skill, write production code or scaffold the working project before both design approval and written spec sign-off. Review-only prototypes delegated to `quirk:design` may precede these gates and must follow its [Storybook](../design/references/storybook.md) or [offline sketch](../design/references/ux-review.md) protocol. A direct `/quirk:design` request starts there without brainstorming; a delegated design does not invoke brainstorming back.
</HARD-GATE>

## Anti-Pattern: "This Is Too Simple To Need A Design"

Even small implementation requests need approval. A config change or single-function utility may need only a few sentences of design.

## Checklist

Create a task for each applicable step. Follow this order, looping back only where a decision or review changes.

1. Start the [parent companion](#start-the-companion) at kickoff, or use [Terminal flow](#terminal-flow).
2. Detect the domain and check relevant project context. Establish the goal, consumers and constraints; carry the requested scope and explicit exclusions. For UI, ask only what blocks the first useful experiment and leave other decisions open.
3. For UI, automatically invoke [quirk:design](#ui-experiments-start-as-soon-as-direction-is-known). For non-UI, dispatch [Phase A context research](#research-agents) before detailed discovery.
4. Seed the decision list and run [discovery rounds](references/frontier.md). On UI work, use the interactive alternatives to answer behavior questions and feed new questions back into the same rounds. Use [gray areas](#gray-areas) where they help; [share a decision map](visual-companion.md#sharing-selected-decisions) only on opt-in.
5. Complete the [Essential Six](references/essential-coverage.md), settle all in-scope behavior and unknowns, then get explicit confirmation of the recap. Only after all six may the user initiate a fast-track for stated defaults.
6. For non-UI approach choices, dispatch Phase B and show 2–3 approaches with trade-offs, evidence and a recommendation. UI alternatives are already in `quirk:design`; don't require a second pick. Record the selected directions and review outcomes before presenting the final design. If an approach or review exposes a material gap, reopen the affected decisions and reconfirm the recap.
7. Present the final design in sections, by screen for UI, and get explicit approval (short sections may share a step).
8. Write the logic spec using `quirk:writing-specs`. Ask once for [Markdown](../writing-specs/logic-spec.md) (default) or [interactive](../writing-specs/interactive-logic-spec.md); stage under the session using the final slug.
9. Get separate written spec sign-off. Publish and commit only after Markdown Sign off (explicit approval in terminal) or the interactive page's signed stage-2 export.
10. Ask the user to choose the execution skill: `quirk:subagent-driven-development` (recommended) or `quirk:executing-plans`. Invoke it; it authors a tech spec when warranted (`quirk:writing-specs` → `tech-spec.md`), plans in context, then executes.

## Process Flow

Both lanes use the same coverage and approval gates. The UI lane starts with an experiment; the non-UI lane compares approaches after discovery.

```dot
digraph brainstorming {
    "Start parent companion or use terminal" -> "Check context and set direction";
    "Check context and set direction" -> "UI work?";
    "UI work?" [shape=diamond];
    "UI work?" -> "Invoke quirk:design\nShow interactive alternatives" [label="yes"];
    "UI work?" -> "Phase A context research" [label="no"];
    "Invoke quirk:design\nShow interactive alternatives" -> "Ask the full ready round" [label="behavior questions"];
    "Phase A context research" -> "Ask the full ready round";
    "Ask the full ready round" -> "Revise affected prototypes in the same design session" [label="UI answer changes a prototype"];
    "Revise affected prototypes in the same design session" -> "Ask the full ready round" [label="new questions"];
    "Revise affected prototypes in the same design session" -> "Essential Six covered and recap confirmed?";
    "Ask the full ready round" -> "Essential Six covered and recap confirmed?";
    "Essential Six covered and recap confirmed?" [shape=diamond];
    "Essential Six covered and recap confirmed?" -> "Ask the full ready round" [label="no; resolve or pause"];
    "Essential Six covered and recap confirmed?" -> "Finish selected visual review in quirk:design" [label="yes; UI review still open"];
    "Essential Six covered and recap confirmed?" -> "Present final design" [label="yes; UI review complete, skipped or unavailable"];
    "Essential Six covered and recap confirmed?" -> "Phase B and 2–3 approaches" [label="yes; non-UI"];
    "Finish selected visual review in quirk:design" -> "Present final design" [label="complete, skipped or unavailable"];
    "Phase B and 2–3 approaches" -> "Present final design";
    "Finish selected visual review in quirk:design" -> "Ask the full ready round" [label="material gap"];
    "Phase B and 2–3 approaches" -> "Ask the full ready round" [label="material gap"];
    "Present final design" -> "User approves design?";
    "User approves design?" [shape=diamond];
    "User approves design?" -> "Present final design" [label="no; revise"];
    "User approves design?" -> "Ask the full ready round" [label="material gap"];
    "User approves design?" -> "Stage logic spec" [label="yes"];
    "Stage logic spec" -> "User signs off on written spec?";
    "User signs off on written spec?" [shape=diamond];
    "User signs off on written spec?" -> "Stage logic spec" [label="no; revise"];
    "User signs off on written spec?" -> "Ask the full ready round" [label="material gap"];
    "User signs off on written spec?" -> "Invoke chosen execution skill" [label="yes"];
    "Invoke chosen execution skill" [shape=doublecircle];
}
```

**The terminal state is invoking an execution skill** — quirk:subagent-driven-development (recommended) or quirk:executing-plans — which authors a tech spec when warranted, then plans in context, then executes. Do NOT invoke frontend-design, mcp-builder, or any other implementation skill, and do NOT write a separate plan document first.

## Start the companion

Use the existing app-mode companion by default for the parent brainstorm. A user can opt out, for example with `/quirk:brainstorming --terminal add CSV export`. Read [visual-companion.md](visual-companion.md) for the script path, step JSON and loop.

- Start it at kickoff so the tab shows a status line while you read the project. [Choose a private session directory](visual-companion.md#starting-the-session), run `start SESSION --app`, print the URL in the terminal, and do not open a browser.
- **If it can't run** (`--terminal`, no python3, `start` exits 2, or the user's browser can't reach the port), say why once and run the [Terminal flow](#terminal-flow). `--host` and `--allow-host` are for remote setups, only when the user asks.

Inside a companion brainstorm:

- **The companion replaces orca ask and `AskUserQuestion`.** Your whole voice goes to the chat with `say`, and the terminal stays quiet. Typed terminal input wins: echo it with `say --from user` and update the step.
- **Each wait is a loop.** Send a `step`, run `next` in the background with a long `--timeout`, and act on its events. Set `status` (a plain activity line; `--interruptible` during research) while you work, and refresh `decide` after each answered step.
- **Question rounds:** one scrollable step across topics, one submit. Explain each design question's situation and stakes. Keep the recommended option first and unselected; preserve Other, text and Skip. A skip stays open with a hold, not an answer.
- **Research waits.** On a `continue` event ("Continue without the rest"), stop the outstanding researchers, proceed with what returned, and mark their options "(research pending)" in the spec's Industry Insights.
- Non-UI approaches use one `approaches` step with 2–3 cards, one recommended, each citing its research.
- For UI, share `quirk:design` preview links in the parent chat and reuse the same session and event cursor. Follow the [UI stage recap rules](visual-companion.md#ui-stage-recaps); don't start a second companion or route prototypes through approach cards.
- **Design:** one `design-section` step per section (short ones may share, up to 3), answered Looks right or Needs changes plus a comment. A revision sets `changed` to highlight the passages and say what changed. The next section follows only after Looks right.
- **Spec:** ask the format as a question on screen. Markdown goes in a `spec-review` step, where Sign off is the review gate's approval and per-section comments get a `reply`. Interactive registers the page with `review`, sends a `spec-review` interactive step, and reads exports from `review-export` events.
- **Edits.** Use the [edit and draft recovery protocol](visual-companion.md#chat-and-threads) for a rail Change or chat edit; only the user-confirmed change can invalidate answers.
- **Chat and comments.** Answer chat questions with `say` and leave the current step as it is. Answer each comment with `reply` in its thread, and mark it addressed when a revision covers it.
- Use a visible example for each option in a question when the outcomes look or feel different. Link existing prototypes for UI design alternatives; for other questions, see [showing options](visual-companion.md#showing-options) for previews and diagrams.
- **Hand-off.** A `hand-off` step picks the execution skill, then a `done` step follows. If the pick is quirk:subagent-driven-development, the `done` message is "Starting SDD in this tab", do not run `stop`, and hand SDD the session path. Any other pick keeps done, then `stop` the companion.

## Research Agents

Brainstorming uses parallel **research-agent swarms** (via the `Agent` tool — Claude Code's subagent-dispatch tool, named `Task` in older builds) to ground design decisions in current external knowledge — best practices, anti-patterns, post-mortems, and real-world experience reports — instead of leaning purely on training data.

### Agent Types

| Agent | Model | Purpose | Sources/agent |
|-------|-------|---------|---------------|
| `web-research-agent` | haiku | Fast parallel searches; pattern + anti-pattern validation | ~3 |
| `deep-research-agent` | sonnet | Multi-round investigation of the chosen approach (depth=2) | ~5–7 |

### Research Phases

Spawn agents in **a single message** per phase (parallel execution is mandatory — sequential same-phase agents are a defect):

**Get current year first** (used in every prompt to avoid stale results):
```bash
date +%Y
```

**Phase A: context research.** For non-UI work, send 2 parallel `web-research-agent` calls before detailed discovery:
- Agent 1: `"[domain from task] simple architecture patterns minimalist implementation [YEAR]"`
- Agent 2: `"[domain/technology] common pitfalls anti-patterns lessons learned post-mortems [YEAR]"`

**Phase B: option validation.** Before proposing non-UI approaches, send 1 `web-research-agent` per candidate option (typically 3 total, in parallel):
- Per option: `"[option approach name] real world experience pros cons [YEAR]"`

**Phase C (optional) — Deep validation of the chosen approach** — 1 `deep-research-agent` (sonnet, depth=2), only when the chosen approach is novel, high-stakes, or production-bound:
- `"Investigate [chosen approach] for [domain]: implementation best practices, testing strategies, common mistakes, edge cases. Focus on [YEAR] production lessons."`

On the UI path, none of these phases gates the first prototype, UI alternative selection, or a small revision. Research only a live question where the finding could change a decision. For mixed work, apply the research phases to independent non-UI decisions without holding back the prototypes. Reuse findings unless a change raises a new research question.

### When to Skip Research

- **Truly trivial work** (config tweak, single-function utility, obvious one-liner): skip the swarm; the design itself can still be a few sentences.
- **Domain you've already researched in this session**: reuse prior findings; do not re-spawn.
- **No dispatch tool at all / offline**: continue in offline mode; add a "(research pending)" note in the spec's Industry Insights section. A dispatch tool under a different name is not this case — see Fallback Modes.

### Result Integration

From each agent response, extract: **Key Findings** (distilled bullets that change a decision) and **Sources** (URLs/refs for traceability). Feed these into:
- **Candidate questions** — screen findings for observable consequences. Record precise questions even if blocked, then ask them when ready. A topic need not be selected to surface a live question.
- The option proposals (cite findings in pros/cons)
- The logic spec's "Industry Insights" section

### Fallback Modes

- **A differently-named dispatch tool is still the dispatch tool.** The subagent-dispatch tool is `Agent` in current Claude Code, was `Task` in older builds, and is `task` / `spawn_agent` on other platforms (`skills/using-quirk/references/`). Whatever it is called in your session, use it. A name that does not match this document is never a reason to skip research.
- **Total failure** (dispatch attempted and it failed — every agent errored out or returned nothing): proceed offline; mark spec sections "(offline mode — validation pending)". Only an attempted-and-failed dispatch qualifies; not finding a tool named `Agent` does not.
- **Partial failure** (some agents fail): proceed with what returned; note which phase lacks coverage.
- **Deep-research fails**: substitute with 2 parallel `web-research-agent` calls.

## Gray Areas

A **gray area** is an area where the request leaves several defensible outcomes. Use the catalog as a starting point, not a completeness checklist.

### Domain Detection

Classify the work from the task description before clarifying questions:

| Domain | Signals |
|--------|---------|
| Visual | "display", "show", "UI", "page", "component", "feed", "dashboard" |
| API | "API", "endpoint", "REST", "GraphQL", "request", "response" |
| CLI | "CLI", "command", "terminal", "script", "tool" |
| Docs | "docs", "documentation", "guide", "README", "tutorial" |
| Organization | "organize", "structure", "migrate", "refactor", "clean up" |
| Data | "import", "export", "ETL", "pipeline", "transform", "process" |
| Integration | "integrate", "sync", "connect", "webhook", "third-party" |

Route to `quirk:design` when work adds or changes a screen a person uses (web, app or desktop pages, components, dialogs, flows) or a generated page (HTML reports, dashboards, companion or artifact pages). Terminal UIs, CLI output and APIs without screens stay on the non-UI path. Mixed work takes the UI lane early while the parent continues discovery for the non-UI behavior.

### Expected Gray-Area Catalog

Use these as the seed set for the multi-select question. Pick the 3–4 most relevant for the specific request. This is the **standard set** — it is chosen the same way whether or not adhd runs, and adhd never removes or rewrites an entry in it.

- **Visual**: layout-style, information-density, loading-pattern, empty-state, error-state, interaction-style
- **API**: response-format, error-responses, authentication, versioning, rate-limiting, pagination
- **CLI**: output-format, flag-design, progress-reporting, error-recovery, exit-codes
- **Docs**: structure, tone, examples-depth, versioning, search-discovery
- **Organization**: grouping-criteria, naming-convention, duplicate-handling, exception-handling
- **Data**: input-format, output-format, error-handling, performance-mode, idempotency
- **Integration**: sync-direction, conflict-resolution, retry-policy, data-mapping, auth-method

Two entries name their *observable* reading: `performance-mode` is the mode the user selects, not an
internal optimization strategy; `data-mapping` is the visible field contract, not the transform.

### Question Altitude

Brainstorming asks about **observable outcomes**. Implementation belongs to the tech spec. Apply this
to every design question before asking it — not to the skill's own process prompts (the adhd offer,
the gray-area pick):

> **Would the answer change what the consumer observes, or only how it is built?**

Observable → ask it here. Build-only → do not.

**"Observable" is relative to this thing's consumer.** For a UI the consumer is a person, so storage
engines and file layout are out of bounds. For an API or CLI the consumer is a developer, so response
shape, flag design, and exit codes *are* the observable surface. Key on consequence to the consumer,
never on whether a topic sounds technical.

**The one escape:** ask an implementation question when that choice
*is itself the user-facing decision* — the same exception that lets a design name file structure.

**When altitude is unclear,** try to *reframe the question in terms of what the consumer observes*.
Ask the reframed version if it survives; if it cannot be reframed observably, it is build-only.

**Build-only questions are routed, not dropped.** Capture each in the **Deferred Ideas** list tagged
`[tech-spec]`, so the tech spec inherits the open question instead of rediscovering it cold.

### Step 0 — Offer adhd divergent discovery (optional)

Before surfacing gray areas, offer to run the `adhd` skill to find **non-obvious** decision areas the static catalog would miss. The catalog is the cheap baseline; adhd is the opt-in, higher-cost expansion.

adhd is **purely additive**: it appends extra candidate areas on top of the standard set. It never drops, replaces, reorders, or reworks a catalog area — running it can only ever grow the set of areas the user chooses from.

Skip this offer entirely on truly trivial work (for example, a config tweak or an obvious one-line utility). On the UI path, offer it only if useful once interactive experiments are under way; never use the offer or topic pick as an intake gate. For non-UI discovery, prior research alone does not suppress the offer; put it first in the first discovery batch, next to the gray-area pick from Step 1. Its header is "Find gray areas", with two options: "Use the standard set (Recommended)" (catalog areas only, no extra cost) and "Add adhd areas" (5–10× cost, extra non-obvious areas on top of the standard set, which stays intact). The question reads: "Before we pick what to clarify — want me to run adhd to surface non-obvious decision areas specific to this request? (~5–10× cost, parallel divergent ideation)". The [Terminal flow](#terminal-flow) shows the exact shape.

- **Recommended = the cheap path**, so the default is a one-click "no."
- If the user picks **"Add adhd areas"**: invoke the `adhd` skill with a **discovery-framed** delegation — the decision point you hand adhd is *"what latent ambiguous decisions are in this request?"*, so its returned "options" are candidate gray areas (not solutions). adhd's frames (failure pre-mortem, stakeholder rotation, expert blind spots) are blind-spot finders well-suited to this.
- **Dedupe, then append.** Drop any returned area that restates a catalog area already in the standard set (same decision under a different name); keep the catalog wording for those. Carry the remaining 2–4 forward as their own question (in the next batch on screen), prefixing each label with `adhd:` (e.g. `adhd: offline-degradation`) so the user sees which areas came from divergent ideation.
- If the user picks **"Use the standard set (Recommended)"**: proceed with catalog areas only — identical to the no-adhd flow.

### Step 1 — Surface gray areas (multi-select)

Send a `multi` topic-priority prompt with 3–4 relevant catalog areas and why each is ambiguous. Give adhd areas their own prompt, never altering the catalog choices. If the user selects no adhd areas, continue with the standard priorities.

Two cases need a different shape:

- **Exactly one adhd area survives.** Do *not* pad a multi-select list with "None of these" — the user could check it *and* the area, which is contradictory. Make it a `single` question with two mutually exclusive options: `adhd: [area name]` and "Skip it".
- **No adhd area survives.** Send the standard question alone and say in the chat that adhd found nothing beyond the catalog.

Selections prioritize topics in the same ready round. Neither a topic pick nor a prototype's first slice excludes another in-scope topic or surface. Get explicit agreement before narrowing scope.

### Step 2 — Ask the ready round

Use [the frontier protocol and worked card](references/frontier.md): group by `header`, order by impact and forking power, ask all ready questions, and keep dependent questions blocked until their answers matter.

### Checkpoint Rules (apply to all design questions)

- **No delegation options**: never offer "You decide", "Whatever you think". If the user says "you decide", pick the recommended option, explain why, and confirm in the current flow.
- **Concrete labels**: name options by what they ARE ("Card layout", "JSON responses") — not "Option A".
- **Recommended option first**. Set `recommended` in companion JSON so the shell adds the tag; label it in terminal prompts.
- **Delegation vs election**: the skill **may never offer to decide**. The user may **elect to accept stated defaults** for the remaining questions only after the Essential Six are covered. **Scope decides which rule fires:** "you decide" on *one* question takes the confirm path above; waiving further questions uses the [fast-track gate](references/essential-coverage.md).
- Trying a prototype with provisional assumptions needs no such approval and does not settle those questions.

### Scope Creep Guard

Watch for "also add", "we should also", "what about adding", "could we also", "it would be nice if". When detected:
1. Capture the idea in a running **Deferred Ideas** list (carried into the logic spec).
2. Acknowledge briefly: "Good idea — captured as a deferred item so we don't lose it. Let's stay focused on [current area]."
3. Return to the current question without absorbing the new scope.

## The Process

Check relevant files, docs and recent commits before asking the user for facts. If a request spans independent subsystems that need separate specs, agree on the split and sequence with the user. Each agreed sub-project gets its own spec → plan → implementation cycle. Choosing a first UI experiment within one product is not a split: keep the other surfaces on the scope list.

### UI experiments start as soon as direction is known

Invoke `quirk:design` as soon as the goal and constraints are known, before exhaustive discovery. Pass the goal, consumers, constraints, scope and exclusions, known decisions, and existing parent session if there is one. Ask only for missing direction that blocks a useful first experiment. Do not require the full interview, option-validation research, a text approach pick or design approval before visual experiments. Required setup consent still applies.

Tell the user once they can try interactive alternatives and skip formal visual review. Start exploration without a second prompt. Keep the returned `design.md` as the source for each surface's scope, status, variant, revision, links and evidence. Name and link each preview directly when sharing it, and keep in-scope surfaces visible even when they haven't been previewed.

- Record each surface's direction in `approaches` and its separate review outcome in `ux-review` using the [UI stage recap rules](visual-companion.md#ui-stage-recaps) and the [round's persistence rules](references/frontier.md#saving-the-decision-list). A direction choice isn't approval.
- Feed unresolved behavior into the next [ready round](references/frontier.md) and carry answers back to the same design session. Revise only affected surfaces and decisions; keep unrelated approvals.
- Before presenting the final design, finish the selected visual reviews via the [Storybook protocol](../design/references/storybook.md) or [offline sketch loop](../design/references/ux-review.md), or record Skip or Unavailable with the reason. Keep exploration, signed offline sketch evidence, and exact acceptance distinct.

### Non-UI choices still use researched approaches

After discovery and the confirmed recap, run Phase B when proposing approaches. Present 2–3 alternatives in one `approaches` step or the terminal equivalent; lead with your recommendation and cite the evidence for the trade-offs. Run Phase C before the logic spec for a chosen approach that is novel, high-stakes or production-bound. If an approach exposes a behavior gap, reopen discovery and revise only the affected decisions and reviews.

### Presenting the final design

Use the confirmed Essential Six recap before requesting approval. For UI, cite each surface by name and link the chosen variant/revision and its evidence where available. A material change during design or spec review goes back through the affected discovery, coverage and approval gates; keep unrelated answers and approvals.

- Once you believe you understand what you're building, present the design
- Scale each section to its complexity: a few sentences if straightforward, up to 200-300 words if nuanced
- Ask after each section whether it looks right so far (Looks right or Needs changes, on screen)
- Cover: conceptual model, data flow (prose), key decisions & rationale, behavior & scenarios, scope & non-goals, glossary. **quirk:writing-specs** owns the line between what belongs here and what belongs in the tech spec authored later at execution
- Be ready to go back and clarify if something doesn't make sense

**Design for isolation and clarity:**

- Break the system into smaller units that each have one clear purpose, communicate through well-defined interfaces, and can be understood and tested independently
- For each unit, you should be able to answer: what does it do, how do you use it, and what does it depend on?
- Can someone understand what a unit does without reading its internals? Can you change the internals without breaking consumers? If not, the boundaries need work.
- Smaller, well-bounded units are also easier for you to work with - you reason better about code you can hold in context at once, and your edits are more reliable when files are focused. When a file grows large, that's often a signal that it's doing too much.

**Working in existing codebases:**

- Explore the current structure before proposing changes. Follow existing patterns.
- Where existing code has problems that affect the work (e.g., a file that's grown too large, unclear boundaries, tangled responsibilities), include targeted improvements as part of the design - the way a good developer improves code they're working in.
- Don't propose unrelated refactoring. Stay focused on what serves the current goal.

## After the Design

**Documentation, self-review, and the user review gate:**

Follow **quirk:writing-specs** — its [logic-spec.md](../writing-specs/logic-spec.md) rubric owns where markdown `logic.md` is written, the sections it must contain (including *Decisions Locked*, *Industry Insights*, and *Deferred Ideas*, which you have been accumulating throughout this session), the inline self-review, the user review gate, and the `Tech spec: requested` capture.

When the user chose interactive, [interactive-logic-spec.md](../writing-specs/interactive-logic-spec.md) owns the `logic.json` and page sign-off workflow. Do not restate those rules here.

Before written sign-off, stage approved visual evidence using [durable Storybook acceptance](../design/references/storybook.md#5-carry-acceptance-into-either-spec-and-import-project-code) or the [offline sketch export](../design/references/ux-review.md#after-sign-off). Keep those evidence types distinct and publish only after the separately approved written spec.

**Implementation:**

- Ask the user to pick quirk:subagent-driven-development (recommended) or quirk:executing-plans, then invoke it. In the companion use `hand-off` and `done`: for SDD say "Starting SDD in this tab", skip `stop`, and pass the session path; for executing-plans, `done` then `stop`. The chosen skill authors a tech spec when warranted, then plans in context and executes.
- When an exact Storybook receipt is in the approved spec, both execution paths must [compare the actual built app route](../design/references/storybook.md#6-verify-the-built-app-in-both-execution-paths) before completion and after relevant fixes; unverified blocks completion.
- Do NOT invoke any other implementation skill, and do NOT write a separate plan document first.

## Key Principles

- **Ask everything ready together** — keep conditional questions for the next round. Do not turn a skipped prerequisite into implicit consent.
- **Multiple choice preferred** - Easier to answer than open-ended when possible
- **Research in parallel, never sequentially** - Same-phase agents ship in a single message
- **YAGNI ruthlessly** - Remove unnecessary features from all designs
- Explore alternatives in `quirk:design` for UI or through researched approaches for non-UI work.
- **Incremental validation** - Present design, get approval before moving on
- **Be flexible** - Go back and clarify when something doesn't make sense

## Terminal flow

The same discovery and approval gates apply in `--terminal` and fallback. Choose a [private session directory](visual-companion.md#starting-the-session) before saving decisions or drafts. Present the full ready round through `orca ask` (see the `orca-ask` skill) or `AskUserQuestion`; split it only to fit the tool limits. Keep the original ready set until the round ends, with the same context, stakes, options and skip/hold rules. Save decisions after each answer batch, including fast-track decisions, using the [session decision list](references/frontier.md#saving-the-decision-list). Without initialized app state, do not call `decide` or other app-mode commands.

Still invoke `quirk:design` early for UI. Share direct Storybook manager links when available, follow the [offline terminal loop](../design/references/ux-review.md#terminal-flow) for a selected sketch, or record a skipped or unavailable review. Without initialized app state, the sketch is a direct HTML file and inventory in the private session. Interactive exploration grants no exact approval. If exact acceptance is requested or required, offer a reachable local companion for the [receipt review](../design/references/storybook.md#4-register-review-and-export-approval). Without one, don't claim or export exact approval.

Present non-UI approaches, final design sections and staged Markdown specs conversationally; interactive specs use their local two-stage page. Ask the execution pick only after written spec sign-off.

An adhd offer, when used, goes with the gray-area pick if the tool allows it:

```
AskUserQuestion:
  questions:
    - question: "Before we pick what to clarify — want me to run adhd to surface non-obvious decision areas specific to this request? (~5–10× cost, parallel divergent ideation)"
      header: "Find gray areas"
      multiSelect: false
      options:
        - label: "Use the standard set (Recommended)"
          description: "Surface gray areas from the domain catalog only. No extra cost."
        - label: "Add adhd areas"
          description: "Spend 5–10× to surface non-obvious ambiguities the catalog misses; they're added on top of the standard set, which stays intact."
```

The gray-area pick. When adhd ran, send both questions in the **same call**, because a question holds at most 4 options:

```
AskUserQuestion:
  questions:
    - question: "Which of these areas should we clarify first?"
      header: "Gray areas"
      multiSelect: true
      options:
        - label: "[Area name]"
          description: "[Why this area matters and what's ambiguous about it]"
        # ... 3–4 standard-set areas total
    - question: "adhd also surfaced these less-obvious areas — clarify any of them too?"
      header: "adhd areas"
      multiSelect: true
      options:
        - label: "adhd: [area name]"
          description: "[Why this area matters and what's ambiguous about it]"
        # ... 2–4 total
```

For exactly one surviving adhd area, make that question `multiSelect: false` with `adhd: [area name]` and "Skip it". A single-choice design question uses 2–4 options, with the recommendation first and no preselection.
