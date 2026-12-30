# Discovery rounds

1. Agree on the intended outcome, consumers and explicit exclusions. Read relevant repo files, docs and tests before asking. State verified facts with their sources; distinguish current and desired behavior when they conflict. Ask which observable outcome should change, not what the repo already does.
2. Seed the decision list from the request, catalog, research, examples and optional divergent discovery. Classify terms, scenarios, decisions, exclusions and deferred work. Record vague in-scope areas as unknowns; look for facts and examples that turn them into precise questions, even if those questions are blocked. Give build-only work a `[tech-spec]` deferral.
3. Derive the ready set: an in-scope open decision, term or scenario with no hold and all prerequisites settled (`confirmed` or `assumed`). Never ask unknowns, exclusions or deferrals as if they were ready cards. When a prerequisite rules out a branch, keep its stable ID, make it open with `hold: "inactive"` and record why; an inactive branch cannot satisfy a dependency. If it becomes relevant again, clear the hold and ask it afresh.
4. Send all ready questions in one round; group by `header` and put the highest-impact topics and strongest forks first. Use the record ID as the question ID. Set `context` to a concrete situation and `why` to the observable stakes. Prefer named outcomes to yes/no; give each of the 2–4 options a benefit and cost and explain why the first is recommended. Never preselect. Preserve Other, text answers and Skip. Kickoff, UX setup, recap and format prompts do not create decision records.
5. After the round, save answers, rationale, agreed definitions and scenario outcomes immediately through `decide`. Clarify ambiguous or contradictory answers rather than settling them. For Skip, keep the item open with `hold: "skipped"`; finish processing independent answers. Revisit skips only on the user's return to the item or an explicit dependency or scope review. Keep stable IDs; never reuse one for a different question.
6. Probe what could falsify the answers: terms with two meanings, failure or empty cases, boundaries just before and after a transition, and interactions between decisions. Record new questions with their prerequisites; prune irrelevant branches and revisit vague unknowns. Material discoveries from approach or UX review return here before approval; rerun only the affected reviews.
7. If no question is ready but in-scope work remains, name the dependency, hold or unknown stopping progress. Resolve it with evidence or review it with the user; pause if it cannot be resolved. Do not loop on skips or call an empty round completion. At completion, recap the outcomes, definitions, concrete examples, assumptions and exclusions and ask the user to confirm. Follow the [coverage and fast-track gate](essential-coverage.md) before proposing or returning to the design.

## Worked card: cancellation

Send this as one question in a `questions` step. Compare both outcomes on the same calendar: open a date with Enter or Space. The native `<details>` disclosures need no form controls, scripts or network calls. The option previews show both policies for Morgan's original date; the experiment shows the boundary without picking an answer.

```json
{
  "v": 1,
  "kind": "questions",
  "stage": "questions",
  "title": "Subscription decisions",
  "questions": [
    {
      "id": "cancellation-effective-date",
      "header": "Subscription access",
      "type": "single",
      "prompt": "When does a cancellation take effect?",
      "context": "Morgan paid for April and cancels on April 12. Should Morgan lose access that day or keep it through April 30? Refunds are a separate decision.",
      "why": "This determines what Morgan sees when signing in tomorrow and what the confirmation can promise. End of paid period is recommended because Morgan keeps the time they paid for.",
      "recommended": "period-end",
      "content_html": "<p>Open a cancellation date to compare sign-in the next day.</p><details name=\"cancellation-calendar\" open><summary>April 12</summary><p>April 13: Paid-period access is active; immediate cancellation has ended access.</p></details><details name=\"cancellation-calendar\"><summary>April 29</summary><p>April 30: Paid-period access is still active; immediate cancellation has ended access.</p></details><details name=\"cancellation-calendar\"><summary>April 30</summary><p>May 1: Access has ended under either policy.</p></details>",
      "options": [
        {"id": "period-end", "label": "End of paid period", "description": "Morgan keeps the time they paid for. The account must distinguish renewal off from access ended.", "preview_html": "<p>April 13: Renewal off · Access through April 30</p>"},
        {"id": "immediate", "label": "Immediately", "description": "Access can be revoked at once. Morgan loses paid days unless a separate credit policy covers them.", "preview_html": "<p>April 13: Renewal off · Access ended April 12</p>"}
      ]
    }
  ]
}
```

Record `restore-renewal` with `depends_on: ["cancellation-effective-date"]`. Hold it inactive if Morgan's access ends immediately; if access continues, ask in the next round whether renewal can be restored before expiry. If cancellation timing was skipped and no other question is ready, say that restoration depends on timing, then offer to revisit timing or pause. Do not ask about restoration yet or treat the interview as finished.

If a repository test already proves access ends immediately but the user requested access through April, cite the test and ask whether the new behavior replaces immediate revocation for self-serve cancellation or whether an exception must remain. Do not ask what the current behavior is. Settle the terms **renewal** (billing for another period) and **access** (ability to use the service); carry Morgan's sign-in before and after expiry into spec review with the agreed outcome.
