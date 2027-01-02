# Essential Coverage and the Fast-Track

Cover all six items and get explicit recap confirmation before final design approval. The gate
still precedes non-UI approach proposals. UI prototyping and iteration start earlier through
[`quirk:design`](../SKILL.md#ui-experiments-start-as-soon-as-direction-is-known).

This list exists to **generate questions**. It is never written into `logic.md` as a section, a
checklist, or a score. A checklist the model is later measured against gets padded; one that can
only emit questions to a human cannot be.

## The Essential Six

Reverse-engineered from what `logic.md`'s required sections cannot be written non-vacuously
without. **This list is original** — it is not taken from research. Published completeness
frameworks all assume a bounded domain with a predefined element set, and no evidence exists for
applying one to open-ended design work. It is grounded in a document that already exists, not in
an experiment.

| Essential item | The question it answers | Section it feeds |
|---|---|---|
| **Purpose** | Why is this being built — what changes if it exists? | Conceptual model |
| **Consumers** | Who or what uses it, and in what context? | Behavior & scenarios |
| **Success criteria** | How do we know it works? | Key decisions |
| **Hard constraints** | What must stay true for the consumer — imposed, not chosen? | Key decisions, Scope |
| **Scope boundary** | What is deliberately excluded? | Scope & non-goals |
| **Primary behavior** | What is the main path through it? | Behavior & scenarios |

Other in-scope behavior still needs resolution. Some questions have a defensible default that can
be accepted through the user-initiated fast-track. An unknown is not a defaultable question.

**Judge coverage by substance, not by whether a question was asked.** An item is covered when the
answer is established well enough to write its section without inventing anything — whether it came
from the user's original request, an answered question, or the existing codebase. Re-asking what the
user already told you is its own failure.

## Running the coverage gate

Run these steps in order before proposing non-UI approaches or presenting the final UI design.
Trying prototypes, choosing a visual variant or signing visual evidence does not clear this gate.

1. Walk all six. For each, ask: *could I write its section right now without inventing anything?*
2. For every item where the answer is no, that gap becomes a question.
3. Ask the ready gaps alongside other ready questions, not as a separate questionnaire.
4. When the six are covered, also check for unresolved in-scope behavior and unexplored unknowns.
   Inactive branches do not count. Skips are unresolved; name the blocker and resolve it or pause.
5. Recap the outcomes, definitions, concrete examples, assumptions and exclusions. For UI, include
   which surfaces are in scope and which the selected prototype covers. Wait for explicit
   confirmation. When an approach, prototype or review exposes a material change, reopen the
   affected questions and reconfirm the updated recap before proceeding.

Recap confirmation is separate from final design approval and written spec sign-off. All three
must be in place before invoking an execution skill.

Every gate question is observable-level because the six are defined that way: each is about what the
thing does and for whom, never how it is built. Hard constraints means the consumer-visible kind. An
imposed build-only constraint — "the existing schema must remain", whether volunteered or surfaced —
is recorded in Deferred Ideas under `[tech-spec]` like any build-only question. It neither counts
toward coverage nor opens a gap, so it never blocks the gate.

## The fast-track

**What it is.** The user electing to accept recommended defaults for remaining questions that
can be safely defaulted, so the final design can proceed sooner.

**When it is legal.** Only once all six Essential items are covered. Below that, the fast-track is
declined — name the specific items still open, ask them, and do not skip. Declining is not refusing
the user's instruction; it is reporting which decisions cannot be made on their behalf, and then
asking them so the instruction can be honored.

**What happens when it fires.**

1. State each proposed default and its consequences; get the user's acceptance unless their steer
   already explicitly accepts that stated list. Do not waive an unknown or contradict settled
   answers. Recompute branches as defaults settle; newly relevant defaults need acceptance too.
2. Record each accepted item as `<decision> — assumed — fast-tracked` in Decisions Locked and
   [save it in the session decision list](frontier.md#saving-the-decision-list) with
   `status: "assumed"` and no hold. Use `decide` only in initialized app mode.
3. Resolve anything that could not safely be defaulted, then get confirmation of the recap.
   Neither design approval nor final written spec approval is waived.

The tag is what makes this safe. An assumed decision that reads identically to an approved one is
exactly what Decisions Locked exists to prevent.

**How it is triggered.** A recognized free-text steer — "enough, design it", "go with your
recommendations", "stop asking and build it", or a clear paraphrase. Recognize the intent, not a
literal string. In a companion session the steer arrives as a chat message. The fast-track skips
the remaining questions, never the design presentation or its approval — the hard gate against
implementation still holds.

**What it is never.** Never an option inside an `AskUserQuestion` call or a companion question.
It is an unsolicited user steer, not an offered delegation.

## The line this does not cross

The Checkpoint Rules forbid the skill *offering* to decide. They do not constrain the user
*electing* to accept stated defaults. The skill may never propose "you decide"; the user may always
say "use your recommendations." The `assumed — fast-tracked` tag keeps the result auditable either
way.
