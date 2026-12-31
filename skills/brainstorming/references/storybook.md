# Local Storybook review: operational reference

Use this protocol for trusted local web projects only. Quirk supplies capture, review and proof,
not components, Storybook or a framework scaffold. Keep the actual project view and its named
stories together. The [offline sketch loop](ux-review.md#writing-the-screen-inventory) remains
available even when Storybook works; its neutral style rules do **not** apply to product captures.
A sketch/simulation is not an exact baseline for a different project.

## 1. Inspect, choose and ask before setup

Paths below are absolute shell variables: `QUIRK` is the installed Quirk checkout, `PROJECT` the
trusted project's Git root, `COPY` a **new sibling** temporary path, `SESSION` the companion
session and `SPEC` the chosen spec directory. Use `127.0.0.1` with explicit ports everywhere.

```bash
S="$QUIRK/skills/writing-html-artifacts/scripts"
WORKSPACE="$QUIRK/skills/brainstorming/scripts/story-workspace.py"
COMPANION="$S/companion.py"
python3 "$WORKSPACE" inspect "$PROJECT"
```

Inspection reads bounded local package/config/Git evidence, never runs the project. Review its
scripts, lockfile, Storybook config, actual views, shell, fixtures and fonts; declared dependencies
or a component name alone prove neither installed Storybook nor supported states. Check local
packages and the static build's `/index.json` before claiming availability.

- For prototyping, always use the project's installed Storybook on the user's device. Give the user
  its full manager UI, including the sidebar and configured addons. A hosted build, a remote
  agent's loopback address, an isolated canvas, or screenshots alone do not meet this requirement.
  If the user cannot reach local Storybook, explain why and offer local setup, Offline sketch or Skip.
- Without setup, publish an existing `questions` step offering **Prepare temporary review copy**,
  **Offline sketch**, and **Skip review**. Explain the exact checkout path, package changes,
  install/build/serve commands, dependencies, ports and cleanup **before asking permission**.
  Offer **Prepare images** through questions if no capture exists yet. No silent setup/install.
- New/uncommitted or dirty projects require an explicit, user-approved clean snapshot first.
  Do not auto-commit, stash, reset, or guess which edits to include. Otherwise use offline review.

After consent:

```bash
python3 "$WORKSPACE" prepare "$PROJECT" "$COPY"
```

This makes an independent detached copy of the current clean revision, without hardlinks,
borrowed objects, remotes or setup. It rejects an existing destination (even an empty directory or
dangling link), nested destinations, dirty/staged/untracked inputs, hidden index flags, tracked
ignored files, symlinks and submodules. Pass the explicit Git root for a monorepo, never silently
expand a nested project. Ignored working files, credentials and node_modules are not copied.
Inputs are rechecked after copying; a failed copy is removed. The helper is not a sandbox.

Keep raw screen/story drafts in `COPY` until spec sign-off. Use the target stack and inspect its
commands rather than inventing a generic scaffold. Use python3, pnpm and local packages. If
installation is required and approved, use `pnpm --dir "$COPY" install --frozen-lockfile --ignore-scripts`;
a missing lockfile/dependency needs a separately explained, approved setup change, not a guessed
install. No lifecycle scripts, browser downloads or implicit network installation. Execute only
reviewed project commands. Quirk's verify package needs its local playwright-core/PNG dependencies
and a working local Chrome/Edge/Chromium (or configured `CHROME_PATH`); absence is not a pass.

## 2. Author reproducible project cases and serve

Author the real shared view, isolated sample stories and app fixture entry points in the project's
stack. Reuse supported components; label absent UI as proposed in `proposed`, and distinguish a
new example from a new component. Sample Pay/Processing/Declined actions never make real charges.
Directly select each named state, not an unreproducible click history. Restore the real shell,
local fonts, theme, assets and content. Freeze the clock, dates, randomness and sample data in
fixtures. Keep fixtures/actions out of production behavior; use the same deterministic sample
outcome on a local app route later. No credentials, live backend or external assets.

Each case's `ready` selector must be visible **only** in that named state after the real shell is
ready. Fonts and images must settle. For non-default themes set Storybook `globals` and a visible
`themeReady` CSS marker that also matches on the app route. Retain the default theme as well.

Build static Storybook with the project's discovered command. For example, **only if inspection
confirms this script and option**, `pnpm --dir "$COPY" run build-storybook --output-dir "$STATIC"`.
Build the full manager, not a preview-only build. `STATIC` must contain `index.html`, `index.json`
and `iframe.html`. Start the app-mode companion using the [normal protocol](../visual-companion.md#starting-the-session),
take its returned loopback origin as `COMPANION_ORIGIN`, and choose a different free port for Storybook:

```bash
node "$S/verify/story-preview.mjs" "$STATIC" --port 6011 --companion "$COMPANION_ORIGIN"
```

**Share the interactive prototype before capturing it.** From the returned `url` and the story ID
in `/index.json`, give the user a direct link such as
`http://127.0.0.1:6011/?path=/story/checkout--declined` via `say` or the terminal. Append the
selected variant's URL-encoded `args` and `globals` if present. Verify that the sidebar selects
the intended story and the canvas accepts interaction. Invite the user to switch stories, try
configured Controls and exercise sample actions. Keep this server running while they explore,
including during revisions. If a control change should become part of the design, save it as a
named case or variant and capture a fresh revision. Interactive changes alone never update evidence.

For terminal-only exploration without a companion, use the installed project's reviewed
loopback-only Storybook command with consent, or reuse its already-running local manager if it
serves these exact drafts. Share and check the same manager link. Do not guess the port, start
a public listener or stop a server you didn't start. Exact approval still needs the companion.

For companion review, serve the trusted static build only; never weaken a Storybook dev server's
security. Preview binds loopback and restricts assets/network to self. The local manager and the
exact companion origin can frame the story canvas. Keep tokens out of story URLs, referrers and
messages. The companion mounts a separate-origin,
true-size sandboxed product frame. Live paths append `#quirk=<encodeURIComponent(view.ready)>`;
the injected bridge, not iframe load, establishes readiness. It emits `quirk-story-ready` with
`path: location.pathname+location.search` to the exact companion origin after settling, then a
1s heartbeat; UI revokes readiness after 6s of loss. Interaction need not keep the initial marker
visible. Loading/error/retry controls stay outside the product viewport.

## 3. Freeze a complete revision

Write a local review input, for example `INPUT.json` (replace example paths/IDs with real ones):

```json
{
  "revision": "checkout-r1",
  "origin": "http://127.0.0.1:6011",
  "sourceRoot": "/absolute/path/to/temporary-review-copy",
  "sources": ["src/Checkout.tsx", "src/review/Checkout.stories.tsx", "src/review/Checkout.fixture.tsx"],
  "cases": [{
    "id": "checkout-declined", "screen": "Checkout", "state": "Declined",
    "storyId": "checkout--declined", "ready": "[data-review-state='declined']",
    "proposed": ["Payment notice"],
    "variants": [
      {"id": "desktop", "width": 1440, "height": 900, "theme": "default"},
      {"id": "mobile", "width": 390, "height": 844, "theme": "default"}
    ]
  }]
}
```

Add a case for **every** required screen/state (e.g. Ready, Processing and Declined = six default
views). Each case gets desktop 1440×900 and mobile 390×844 in theme `default`, plus every explicitly
requested variant. Optional extra variant fields are `args`, `globals`, `themeReady` (strings).
IDs/revision/variant IDs match `[a-z0-9-]{1,40}`; `storyId` matches `[a-zA-Z0-9_-]+` and must exist in
`/index.json`. Names/selectors are nonblank, sizes positive integer CSS pixels, no duplicate case,
screen/state pair or per-case variant ID. Origin is exactly `http://127.0.0.1:PORT`, port 1–65535.

`sources` is an explicit list of safe project-relative **text** files: actual view, stories,
fixtures and necessary styles for later reuse. Review this list yourself. Never bundle credentials,
dot paths, absolute/traversing paths, symlinks, binaries or unrelated untracked files. Source text
is private (`sources.json`), never in the public report or an image endpoint.

```bash
node "$S/verify/storybook.mjs" capture "$INPUT" "$REVIEW_DIR"
```

Use a fresh revision ID and **new** output directory for every attempt, including retries. Post
stderr progress (case, variant and count) using companion `status` or SDD `report` status before
and during work. stdout is a JSON summary; exit **0** = all ready/all matching, **1** = recorded
changed/unverified views, **2** = invalid input, unavailable prerequisites or fatal failure.
Do not reinterpret a missing browser, result or subset as success.

The capture fixes browser environment (actual browser version, OS, locale, timezone, scale 1,
reduced motion), fresh context per view, blocked service workers and selected loopback origin
only: no external requests, redirects, popups or sockets. It requires intended final URL, named
ready marker, successful assets, resolved fonts/images and two stable viewport captures. It never
substitutes another layout. An unstable/wrong-environment/missing-asset view stays `unverified`.

`REVIEW_DIR` contains immutable `report.json`, `sources.json` and `images/<sha256>.png`:
- Report: `{v:1, revision, mode:"review", origin, environment, inventory, views}`. `inventory` is
  the declared cases array **unchanged**, independent of outcomes. Exactly every expanded pair
  must appear with matching identity/conditions. `environment` is the rendering fingerprint.
- View: `{id, screen, state, storyId, ready, proposed, variant, storyPath, status, expected?,
  actual?, diff?, error?, changedPixels?}`. `id` is the case ID; `variant` is the full variant.
  `storyPath` is `/iframe.html?id=<encoded-id>&viewMode=story` plus optional args/globals.
  Image fields are lowercase SHA-256 digests, never paths. Review `ready` requires `expected`;
  `unverified` requires an error. Preserve failure status even with a prior image.
- Sources: `[{path, text}]`, only the selected text. Keep the complete bundle locally; never upload.

## 4. Register, review and export approval

```bash
python3 "$COMPANION" storybook "$SESSION" "$REVIEW_DIR"
python3 "$COMPANION" step "$SESSION" "$STEP_JSON"
# STEP_JSON: {"v":1,"kind":"storybook-review","stage":"ux-review","title":"Review Checkout","revision":"checkout-r1"}
python3 "$COMPANION" next "$SESSION" --after "$CURSOR" --timeout 1800
```

Registration atomically pins a private copy and does **not** publish a step. A step binds one
registered current revision. Commands emit one JSON object, exit 0 success/2 invalid input.
Use **Open in local Storybook** to explore the selected example in a separate tab. Use the
companion's fixed-size preview to check the requested viewport, then switch to immutable
Approval images to comment. Review every
state/variant; no incomplete-coverage override. Read public evidence through the protected
`/_quirk/storybook/<revision>/report.json` and `images/<digest>.png` endpoints, never source files.

Pins are ordinary `comment` events with
`block_id = story:<revision>/<case-id>/<variant-id>/x<X>-y<Y>`; X/Y are integer thousandths 0–1000.
Reply with `python3 "$COMPANION" reply "$SESSION" THREAD_ID --text "..."` (and the normal resolve
flag when appropriate). Give every pin a reply **after its last user message** before approval.
Keep older threads at their frozen tuple; never move them across revision/state/size/theme.

Act on the normal accepted `submit` payload `{verdict, comment?}`:
- `looks-right`: only complete ready coverage with replied pins; the server-authored accepted
  submit and pinned receipt are authoritative, not a client flag or agent assertion.
- `needs-changes`: reply, revise the isolated drafts and recapture under a fresh revision.
- `retry`: diagnose and make a fresh capture/step, never mutate an existing registered bundle.
- `offline`: return to the existing sketch loop, without exact approval. `skip`: continue design,
  record skipped review, retain open questions and export **no** approval.

On rejected/stale actions keep feedback and inspect the current step/nonce/evidence; never forge
an event or manufacture a receipt. Before final spec sign-off set `SPEC` to the session-local
`$SESSION/spec/<final-slug>` directory, not the permanent destination. Export approved evidence
into a **new** revision directory. Create its parent, never the revision directory itself:

```bash
mkdir -p "$SPEC/storybook"
python3 "$COMPANION" storybook-export "$SESSION" --revision checkout-r1 --out "$SPEC/storybook/checkout-r1"
```

Only an approved review exports: not compare, skipped, rejected, unanswered or incomplete.
The export carries report, images, selected sources and
`approval.json = {v:1, revision, reportSha256, sourcesSha256, threads}` (plus server pin/event details).
Hashes cover original bytes; don't rewrite them. This offline bundle stands alone after the
companion or temporary project stops; local project history is its trust boundary.

## 5. Carry acceptance into either spec and import project code

For markdown **Screens**, or interactive **verification constraints** (existing schema unchanged),
link spec-relative `storybook/<revision>/approval.json`, the report, every image by named
state/variant (`storybook/<revision>/images/<digest>.png`), and runnable project source examples.
Record sample inputs, shell/fonts/theme, viewport and environment conditions, proposed components,
coverage and exact app-route comparison acceptance. For a staged review, link the approved
source examples in `storybook/<revision>/sources.json` and name the intended project paths
as text. Never link a disposable checkout or pretend an unimported file exists. Once imported,
link runnable examples at their actual spec-relative project paths in a dated amendment.
Interactive links live in constraint text;
update `logic.json` and regenerate `logic.md`, never edit the generated file. Spec sign-off is
separate from visual approval. A skipped/offline review never becomes an exact approval.

After spec sign-off, review the frozen `sources.json` and transplant the approved view/stories as
normal project code, resolving imports, shell and styles in context, not blind file writes.
Retain every approved state as a runnable project story and use the shared view on the real app
route. Never import demo actions, review controls or fixture-only production behavior. Keep behavior
tests separate; image identity proves only the named viewports.

## 6. Verify the built app in both execution paths

Both **executing-plans** and **subagent-driven-development** run this before completion and again
after relevant fixes. Use the approved directory as baseline; do **not** capture another rendering
of the story as the app. Build/serve the actual local app with the reviewed project commands and
same deterministic sample inputs. Storybook need not be running. Write `APP.json`:

```json
{"revision":"app-check-r1","origin":"http://127.0.0.1:6012","routes":[
  {"id":"checkout-declined","variant":"desktop","path":"/checkout?sample=declined","ready":"[data-review-state='declined']"},
  {"id":"checkout-declined","variant":"mobile","path":"/checkout?sample=declined","ready":"[data-review-state='declined']"}
]}
```

Supply exactly one origin-relative route per approved pair (all states, not just this example).
Reproduce the approved theme marker as well. Use a fresh revision and output every time:

```bash
node "$S/verify/storybook.mjs" compare "$APPROVED_DIR" "$APP_JSON" "$COMPARE_DIR"
python3 "$COMPANION" storybook "$SESSION" "$COMPARE_DIR"
python3 "$COMPANION" step "$SESSION" "$COMPARE_STEP_JSON"
# Same step shape; revision is app-check-r1.
```

Comparison validates receipt/hashes/every referenced PNG before checking the app. Output has
`mode:"compare"`, the new revision, original story origin/path, unchanged inventory and expected
PNGs, and **no sources.json**. `match`/`changed` require expected and actual; `changed` also requires
a highlight `diff` and reports `changedPixels`. Require identical dimensions and **every decoded
RGBA channel**, zero changed pixels: no perceptual tolerance, masks, baseline replacement or
absence-as-pass. `unverified` with a reason blocks completion independently of other matches.

Use the existing companion or start a fresh local one with `start SESSION --app` if it stopped;
print its URL. SDD uses its **one existing run listener and cursor**, not a competing `next` loop:
see [live-view.md](../../subagent-driven-development/live-view.md#6-listen-for-tab-actions).
Outside the run view, including executing-plans, use a separate local companion and the same
protocol. A `--no-view` run must not silently start one; offer an explicit separate review.
With no reachable UI, preserve a **blocked** result and present local report/images; an unavailable
UI grants no pass or approval for changes.

Comparison submits are normal verdicts: `continue` only for complete matches; changed views offer
`restore` or `revise`; failed capture offers `retry`. Restore approved code and rerun, or reopen
affected design, get explicit new visual sign-off/export, update the spec amendment and recheck.
Never accept a one-line departure note as replacement for exact reapproval.

## 7. Scoped reapproval and recovery

If discovery adds or removes a state or variant, show the inventory change and ask for explicit
scope approval. Start a **new full review** of the resulting inventory, not a scoped comparison.
Retain the old receipt and record which pairs were added or retired and why. After spec publication
this also requires an amendment. Never use this path to bypass an unchanged pair's acceptance.

For scoped changes within an unchanged inventory, keep the last signed baseline readable.
A revised review must still be a **single complete
signed report**, with the same full inventory/pair set; no silent dropping or relaxing unaffected
targets. Use `PAIRS.json`, an explicit array such as
`[{"id":"checkout-declined","variant":"mobile"}]`, approved for change. After new sign-off/export:

```bash
node "$S/verify/storybook.mjs" compare "$NEW_APPROVED_DIR" "$APP_JSON" "$NEW_COMPARE_DIR" --previous "$PRIOR_APPROVED_DIR" --updated "$PAIRS_JSON"
```

Both receipts are checked. Outside the listed pairs expected digests, identity and conditions must
remain unchanged. Record **both revision links** and explicit changed pairs in a dated markdown
amendment or interactive `logic.json` amendment and regenerate; preserve unrelated acceptance.
Then compare the real app again. A fresh export is never an in-place update.

A disconnected preview, wrong shell, missing font/asset, unstable view or incompatible environment
is an explained blocker. Keep comments and the last good image read-only; it cannot approve the
current failure. If needed, manually copy a prior expected PNG **only for the identical case and
variant** into a new unverified result and reference its digest without clearing its error/status;
never edit a registered revision. Retry captures the intended state anew and restores full coverage.
If recovery is unavailable, offer offline or Skip, with no exact approval or approved export.

## 8. Cleanup

Before deleting temporary work, verify the durable spec-relative export, receipt, all images and
safe source examples exist and can be read without Storybook. After spec sign-off/import, stop only
the preview/app processes you started and remove only the recorded `COPY` and disposable build
outputs. Do not remove the user's project, companion history, prior approvals or spec evidence.
The copy is an independent clone, not a registered worktree; no source worktree removal/prune is
needed. A declined/skipped setup leaves the working project unchanged and follows the neutral
offline mock rules separately.
