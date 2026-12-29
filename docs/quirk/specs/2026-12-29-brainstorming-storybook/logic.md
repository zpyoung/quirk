# Logic spec: Storybook review in brainstorming

## Status & amendments

**Status:** Approved 2026-12-29, including mock v1. Tech spec: [authored](tech.md) (crosses companion, capture and execution boundaries).

**Amendments:** None.

## Conceptual model

A developer reviewing a proposed screen should be able to ship the view they approved. Today, Quirk asks implementation to rebuild a neutral mock. A second layout can drift even when both versions use the same buttons.

For trusted web projects with local Storybook, the reviewer instead tries a full-page story in the brainstorming companion. It renders the proposed view with the project's components, layout, theme and sample data. Implementation keeps that view, connects the product's real behavior and retains the approved stories.

**The visual target is the frozen image of each approved state, not today's version of a story.** Completion requires the actual app screen to match that image pixel for pixel under the agreed conditions.

## Data flow

Questions and approach previews stay lightweight. After the approach pick, Quirk maps the screen inventory to project components and named examples. It prepares the proposed view in a temporary review copy, separate from the working app. The reviewer can navigate the sample flow, jump to a named state or pin feedback. A revision preserves earlier comments and identifies what changed.

Sign-off binds the reviewed view and its runnable examples to a revision, the frozen images, their rendering conditions and the review record. The spec names each state and required view. A reader can inspect the images offline. Running the examples needs the local project.

After the user approves the spec and chooses an execution skill, the implementer brings the approved view into the app. The stories keep the samples; the app supplies real behavior. For verification, the finished route displays the same sample scenario. Quirk compares each result with its approved image and reports any differences in the companion. The comparison never updates its own target.

## Key decisions and rationale

- **Start with the full-page story.** A team can review a new screen before it has a working route. The actual shell matters: missing navigation, fonts or surrounding layout can change every position on the screen.
- **Keep live exploration separate from approval.** The live story answers “How does it behave?” A frozen image answers “What did I approve?” Neither depends on a link continuing to show the same thing.
- **Check the app.** Rechecking a story alone misses differences introduced by app layout or styling. Even one changed pixel blocks completion. A rendering setup that cannot reproduce the agreed conditions yields an unverified result, not a relaxed threshold.
- **Keep a distinct offline path.** The existing HTML mock stays useful for sketches. It carries no exact-match claim and remains disposable.

## Behavior and scenarios

1. **SC-1 · Select a review path**
   - **Given** a product UI brainstorm in a trusted web project using the companion
   - **When** the reviewer picks an approach
   - **Then** use local Storybook by default when available. Otherwise explain the required setup and offer a temporary review copy or the existing offline review. Ask before setup. Leave the working project unchanged during review.
   - **Review choices:**

     - Storybook available: ✓ open Story preview; ✓ allow offline review or Skip review.
     - No local setup: ✓ ask before preparing one; ✗ no silent installation.
     - Setup declined: ✓ offer the offline mock without exact approval.

2. **SC-2 · Review a new state**
   - **Given** the project has a payment button but no example of it processing, and lacks a declined-payment notice
   - **When** the reviewer tries the payment flow or selects a state directly
   - **Then** show the actual button in a new example and mark the new notice as proposed. Use only sample actions. Neither a missing story nor a component name alone establishes which states the project supports.
   - **Data before:** **Checkout**: Ready example; **Payment button**: busy behavior supported; **Payment notice**: absent.
   - **Walkthrough:**
     1. The reviewer chooses Pay $42.00*. The button shows Processing.
     2. The sample card declines. The reviewer inspects the proposed notice.
   - **Data after:** **Checkout**: Ready, Processing and Declined drafts; **Payment button**: reused; **Payment notice**: proposed; ✓ no real charge.

3. **SC-3 · Pin and revise**
   - **Given** a reviewer is interacting with a named state
   - **When** they switch to Comment mode and pin a note
   - **Then** freeze the selected view and bind the note to that revision, state, viewport and target. Keep the thread when a revision moves or removes its target. Never silently move the note to a different element or viewport. Give every pin a reply before closing review.
   - **Data before:** **Declined, mobile**: draft 1*, no pins.
   - **Walkthrough:**
     1. The reviewer pins “Put the error above Try again”* on the notice.
     2. Quirk replies in the thread and shows the change in draft 2*.
   - **Data after:** **Declined, mobile**: one addressed thread linked to its original view; **Declined, desktop**: no new pin.

4. **SC-4 · Approve a complete set**
   - **Given** each state can be reproduced with the real project shell
   - **When** the reviewer signs off
   - **Then** keep a runnable example per state and freeze each required product viewport without Quirk or Storybook controls. Include desktop 1440 × 900 and mobile 390 × 844 in the default theme, plus explicitly requested variants. Retain the approved conditions and original images even if the story changes later.
   - **Data before:** **Checkout**: three draft stories, two required views per story.
   - **Walkthrough:**
     1. The reviewer inspects Ready, Processing and Declined on desktop and mobile.
     2. The reviewer approves that revision.
   - **Data after:** **Checkout**: three runnable stories, six frozen images and their review record.

5. **SC-5 · Recover or skip**
   - **Given** the preview disconnects, a required asset is missing, or the story cannot reproduce the real shell or intended state
   - **When** a reviewer returns to that view
   - **Then** explain the blocker, retain comments, show the last good image read-only if available and allow review elsewhere. Retry must restore the intended state and complete its captures before exact sign-off. Skip review records no approval and exports no approved mock.
   - **Recovery choices:**

     - No image: identify what failed and offer retry.
     - Last good image: ✓ inspect it; ✗ approve it as the current view.
     - Retry succeeds: ✓ resume the affected view with feedback intact.

6. **SC-6 · Carry the view into the product**
   - **Given** the user approved the Storybook review and spec and chose either execution skill
   - **When** implementation connects the feature to the app
   - **Then** keep the reviewed view and layout, including approved new components. Retain approved screen states as runnable project stories. Keep sample actions, fixtures and review controls out of the shipped view. Check the implemented route, not a second rendering of the story.
   - **Handoff example:**

     - **Checkout story**: shared view with a reproducible declined sample card.
     - **Checkout route**: same view with product behavior. Verification uses the sample outcome without a live transaction.

7. **SC-7 · Match, correct or reapprove**
   - **Given** a recorded state, sample data, browser and rendering environment, fonts, theme and viewport
   - **When** Quirk compares a stable capture of the finished app in those conditions
   - **Then** require identical dimensions and every pixel identical for every required view. Show mismatches side by side. Restore and recheck, or explicitly approve a new revision for the affected views and recheck. Preserve unrelated approvals. An unstable or incompatible capture stays unverified and blocks completion. Behavior still needs separate verification.
   - **Data before:** **Checkout**: six approved images.
   - **Walkthrough:**
     1. The implementer runs the app check. Five images match; Ready on mobile has a rounder button.
     2. The reviewer requests the approved look. The implementer restores it and reruns the check.
   - **Data after:** **Checkout**: ✓ six matched images with zero changed pixels; ✓ original targets unchanged.

## Scope and non-goals

The integration covers local Storybook in trusted web projects, from companion UX review through the app comparison. Use sample data only. Keep review material in the local workspace and normal project history. Do not upload it, use production credentials, send live transactions or weaken preview protections.

Native apps, hosted-only catalogs, unrelated generated reports and terminal-only sessions keep their existing review paths. Non-UI work gets no Storybook prompts. A passing comparison covers only the approved views in the agreed environment. It does not certify every browser, device, interaction or live data combination.

## Screens

The [approved mock v1](mock/mock.html), [screen inventory](mock/screens.md) and [pin record](mock/review.json) describe Quirk’s review experience. The checkout is illustrative. This offline simulation is not a live Storybook integration or a visual baseline for another project. Each state below must match the corresponding mock behavior.

### Story preview

- **ready**: Try a sample payment, reset it or inspect coverage.
- **processing**: Show the busy button and identify the new example.
- **declined**: Show the failed payment and distinguish the proposed notice from existing UI.
- **empty**: Offer setup or an offline sketch when local Storybook is missing.
- **loading**: Explain what is being prepared without accepting approval.
- **error**: Keep the last good view read-only and allow retry.

### Approval images

- **ready**: Inspect each state and size with its capture conditions.
- **empty**: Show that no images exist and offer preparation.
- **loading**: Show capture progress and pause approval.
- **error**: Identify the failed capture, retain prior images and offer retry.

### App comparison

- **changed**: Identify the changed state and view, highlight the difference and offer restore or re-review.
- **match**: Show completion of all required comparisons with zero changed pixels.
- **empty**: Explain that the app screen is not available yet.
- **loading**: Show which app view is under comparison.
- **error**: Show why the comparison is unverified and offer retry.

## Open questions

The inventory identified five gaps in Quirk’s current controls. These are implementation questions for the tech spec; they do not change the approved behavior.

- **Story preview / Full-page story surface**: How should the full-page story surface fit into the existing review frame while keeping trusted project content separate?
- **Story preview / Proposed component label**: Where should the proposed component label live so it stays outside the approved product image?
- **Approval images / Story and image coverage**: Which control should show story and image coverage, including incomplete sets?
- **Approval images / Inspect a sample image**: How should the image inspector preserve state and viewport while the reviewer examines a capture?
- **App comparison / Approved versus implemented image**: Which comparison control should align the approved and implemented images and highlight changes?

## Decisions Locked

### Review to production

- Ship the same screen and components; replace sample behavior with real behavior.
- Keep approved screens and states as runnable project stories.
- Review visual drift before accepting a changed target.

### Interaction

- First show real project UI after the approach pick.
- Review and pin feedback in the companion.
- Support interactive sample flows and direct selection of named cases.
- Use a full-page story as the source of approval images.

### Approval and comparison

- Keep a runnable story and frozen images for each state.
- Cover desktop and mobile in the default theme plus explicit variants.
- Compare the implemented app route under the same conditions.
- Require zero changed pixels.

### Missing or unavailable previews

- Offer temporary setup with permission or the existing offline mock.
- Draft a missing story with the real component.
- Label a new component as proposed.
- Preserve feedback and block exact approval until recovery; allow Skip review.

### Scope and sign-off

- Default to local Storybook for product UI in trusted web projects.
- Keep all review material local to the workspace and normal project history.
- UX review: v1 approved, all three screens visited, no open pins.
- Spec format: Markdown.

## Industry Insights

- [Storybook’s page guide](https://storybook.js.org/docs/writing-stories/build-pages-with-storybook) shows how stories and app routes can share a screen with different data sources. [UI Verify’s full-page examples](https://uiverify.ai/blog/one-storybook-story-per-page) illustrate why a page exposes layout issues isolated components miss.
- The [story index](https://storybook.js.org/docs/api/main-config/main-config-indexers) lists examples, not every component capability. [Story args](https://storybook.js.org/docs/writing-stories/args) cannot represent every interaction. [Story IDs](https://storybook.js.org/docs/configure/user-interface/sidebar-and-urls#permalink-to-stories) can change with renames. Keep the reviewed revision and sample scenario.
- [Storybook’s framework documentation](https://storybook.js.org/docs/get-started/frameworks/nextjs-vite) describes differences in routing and fonts. [Storybook’s real-app example](https://storybook.js.org/blog/storybook-10-4/) shows the importance of the shell and providers. Verify the actual route separately.
- [Storybook security settings](https://storybook.js.org/docs/api/main-config/main-config-security) restrict how previews are shared. [Chromatic’s pinned discussions](https://www.chromatic.com/blog/comment-on-ui-changes/) distinguish live inspection from comments on fixed images. Quirk keeps that distinction local.
- [Playwright’s visual comparison guide](https://playwright.dev/docs/test-snapshots) and [Deckwatch’s production-build checks](https://github.com/alexconrey/deckwatch/pull/351) describe rendering variability. The [image comparator](https://github.com/microsoft/playwright/blob/main/packages/utils/comparators.ts) can discount small differences. Literal equality cannot grant those exceptions.

## Deferred Ideas

No additional product scope. The tech spec inherits the five component gaps above and these build decisions:

- [tech-spec] How to isolate temporary review work and carry only the approved product view and stories into each supported project.
- [tech-spec] How to reproduce local state and rendering conditions, identify instability and compare exact pixels without changing approved images.

## Glossary

- **View**: the screen layout and components shared by the sample and the product.
- **Shell**: the app layout around the screen, including navigation and global styles.
- **Story**: a named, runnable example of the view in a particular state.
- **Approval image**: the frozen product viewport for a specific revision, state and set of rendering conditions.
- **App route**: the screen reached through the finished app, including its surrounding layout.
