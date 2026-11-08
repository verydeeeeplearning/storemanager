# First-send workflow preparation — scratch patch

Original W is unchanged. Do not apply this patch until the parent releases the full-gate source freeze.

Patch: `workflow-chat-prepare.patch` (eight files). `git apply --check` against W passed without applying it. The final patch hash and individual source hashes are in `evidence/patch-source-manifest.json`.

The Studio contributes an optional `prepare` callback through the existing conversation context. If a first send has no selected workflow, the callback persists a blank using the existing workflow API. The conversation builds its typed pending envelope from the returned server ID and revision before saving the durable draft and posting the message. No backend mode, prompt prefix, column, or chat store is added.

Creation and first-send flights suppress duplicate submits. Failed or unknown creation retains the text and original command/body for retry; a message cannot be posted before a known receipt. Store, conversation, context, identity-remount, and unmount changes invalidate the waiting send. Existing selected-workflow and ordinary manager sends retain their previous targets and intake behavior. An explicit Task target excludes local workflow selection, preparation, and the durable workflow metadata spread.

The current upstream source already makes `targetCaseId` undefined whenever `workflowContext` exists. Its `selectedWorkflow` and `draftContent` also exclude active Task targets. This upstream behavior is unchanged; the send guard additionally preserves the Task branch defensively. The regression uses the supported Task selection path, without introducing an impossible product UI state.

Production files:
- `web/components/ManagerConversationPanel.tsx`: optional typed preparation callback.
- `web/components/StoreWorkflowStudio.tsx`: shared persistent-blank preparation, stable create retry, one flight, scoped completion.
- `web/components/ManagerConversationSurface.tsx`: receipt-gated first send, durable typed envelope, scoped cancellation, preparation label.
- `web/app/manager/page.tsx` and `web/app/work/page.tsx`: remove only the whole-props `= {}` defaults that made Next's generated production `PageProps` contain an invalid `undefined` union. `searchParams` remains optional, and WorkPage retains its property-level empty-query default. These build repairs were separately authorized by the parent after the failures below.

Tests:
- New `ManagerConversationSurface.workflow-prepare.test.tsx`: ten cases covering a natural request without the word workflow; create→typed message order; stale React context; failure/unknown retention and stable retry; duplicate submit; store/identity/unmount; existing selection; ordinary manager behavior; accepted Task-only envelope and durable root/pending fields with no workflow creation/preparation/pair.
- Existing `ManagerConversationSurface.workflow-failure.test.tsx`: retains the blank-context failure observer regression by introducing a new failed message through history/focus. A blank send without a preparation callback now correctly fails closed and cannot be used to manufacture that old message.
- `web/app/manager/page.test.tsx`: the single direct no-argument call now supplies `{}`. Source-wide `rg` found only this direct ManagerPage call and two existing WorkPage direct calls; the latter already supply objects and require no edits.

Validation:
- Before the final Task guard: relevant Vitest bundle 23 files / 217 tests passed, web TypeScript, standalone browser-spec TypeScript, and changed-file ESLint exited 0.
- After the final Task guard: focused four-file workflow/Task bundle 20 tests passed (including the ten-case preparation file); web TypeScript and changed-file ESLint exited 0. The broad bundle was not repeated.
- After both minimal page-props repairs: focused six-file bundle 33 tests passed, web TypeScript including generated production route types and changed-file ESLint all exited 0. Log: `evidence/final-page-contract-validation.log`.
- Before the final Task guard: isolated browser preview on 33391 had two HTTP-fixture cases pass. Desktop auto-open cannot bypass preparation; duplicate first-send clicks create/send once; lost creation receipt preserves text and retries the same command/body before one message. Browser cases were not repeated for the Task-only delta.
- Nine original source hashes still match: `evidence/original-source-unchanged.json` (original six-file baseline plus three frozen page-source hashes). New test does not exist in W.
- Owned 33391 preview stopped. Original 33381 was untouched.
- Exact `pnpm --dir web build` exited 1 before compilation: Turbopack rejects the permitted dependency junction pointing outside scratch's filesystem root. Failure is preserved.
- The first `pnpm --dir web build --webpack` compiled successfully then exited 1 on existing ManagerPage's whole-props default; at discovery the file was byte-identical scratch/W (SHA256 `4e58ee1c6cfcf0b9c9cdbd49d87f2fc6af4dc318e5980fade850b719ce4ca0de`). After its authorized repair, a second build exposed the identical WorkPage default issue; this was the only remaining app page with that pattern. Both failures and the generated-type-check failure are retained. No checker was weakened.
- Final `pnpm --dir web build --webpack` PASSED (exit 0): compilation, TypeScript, static generation (86/86), optimization, and tracing. Log: `evidence/production-build-webpack-final.log`.
- `evidence/final-web-source-manifest.json` hashes 1,072 web files against `evidence/final-page-build-source-before.json`; all 1,072 source bytes stayed unchanged during the final successful build. The manifest records exact scratch/W differences: the eight intended patch files plus Next-generated `web/next-env.d.ts`. That generated file and build artifacts are excluded from the patch.

Evidence:
- `evidence/focused-validation.log`
- `evidence/task-priority-validation.log`
- `evidence/page-contract-validation.log` (intermediate discovery of unchanged WorkPage issue)
- `evidence/final-page-contract-validation.log`
- `evidence/validation-summary.json`
- `evidence/production-build.log`
- `evidence/production-build-webpack.log`
- `evidence/production-build-webpack-page-fix.log`
- `evidence/production-build-webpack-final.log`
- `evidence/final-web-source-before-build.json`
- `evidence/final-page-build-source-before.json`
- `evidence/final-web-source-manifest.json`
- `evidence/patch-source-manifest.json`
- `evidence/browser-results.json`
- `evidence/fixture-request-order.json`
- `evidence/fixture-idempotent-retry.json`
- `evidence/browser/first-send-desktop-auto-op-a3916-duplicate-first-send-clicks/prepared-first-natural-request.png`
- `evidence/browser/first-send-unknown-creatio-851e3-command-before-sending-once/unknown-create-recovered.png`

This verifies frontend ordering and persistence-contract handling using HTTP fixtures and a successful isolated webpack production build. It does not add a real API/model run or replace the parent full release gate. The default Turbopack command remains blocked by scratch's external dependency junction; webpack success is stated separately. After applying, run the required full web/release checks; no backend change is included. The scratch contains no copied environment files, auth state, Git metadata, or installed dependencies; existing dependency directories are junction references.
