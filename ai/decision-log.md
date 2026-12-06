# Decision log

All entries refer to original Codex session **01a24cf7-f6e1-7471-beff-51f5072383a9**, preserved in [the session JSONL](sessions/01a24cf7-f6e1-7471-beff-51f5072383a9.jsonl). The transcript contains the actual suggestions, commands, failures and corrections; this log is an index, not replacement evidence.

## 1. Accepted: durable idempotency and atomic audits

Accepted the planning recommendation to store the canonical request fingerprint and original per-learner response in SQLite, in the same transaction as certificates and issuance audits. Recomputing outcomes would incorrectly turn the first response's `issued` into `skipped` on replay. Unique certificate and audit constraints provide a second defense.

- Implementation commit: `8ba9bdc` (`backend/app.py`, `backend/db.py`).
- Verification: [A2/A3/restart results](../verification/results.json); eight simultaneous callers return the same logical operation; conflicting reuse returns 409; original response survives restart.
- Browser evidence: [UI results](../verification/ui-results.json), test `bulk issue disables double submission; failed transport reuses the key`. The first request commits but its browser response is deliberately lost; the UI retries with the same key.

## 2. Corrected: mobile overflow in AI-generated CSS

The first browser run found a real layout defect: the visually hidden Actions label was absolutely positioned relative to the page instead of the horizontally scrollable table. At a 390px viewport it expanded document scroll width to 629px. Corrected `.table-wrap` to establish a relative positioning context. The table still scrolls horizontally, but the whole page no longer overflows.

- Correction commit: `3861c17`.
- Before: [first UI results](../verification/ui-first-run.json), [mobile screenshot](../verification/mobile-before-fix.png).
- After: [passing UI results](../verification/ui-results.json), [mobile screenshot](../verification/mobile.png).
- The original failed test and DOM diagnostic are in the same session log. Three other first-run failures were ambiguous test locators matching both the learner cell and the View button, not tenant-isolation defects; these were corrected without weakening the behavior assertions.

## 3. Tradeoff: synchronous SQLite writes, streamed exports

Selected one synchronous transaction per course issuance rather than adding a queue and job service. SQLite serializes writers, while WAL and eight Waitress threads allow separate export/list reads. Large-course bulk issuance is explicitly outside the measured performance claim; the 100,000-row requirement applies to export. Export uses a read snapshot, batches of 500 and a stable ID tie-breaker.

- Implementation: `8ba9bdc`; strengthened export-overlap observation: `3861c17`.
- Verification: [A6 results](../verification/results.json) compare all 66,666 filtered records for each of six exports and all 100,000 unfiltered records. A test-only observer confirms the server generator is active when concurrent list requests begin. No external request can enable test hooks.
- Limitations documented in [README](../README.md): one writer, synchronous bulk requests, 30-second busy timeout, browser Blob memory proportional to the downloaded file.

## 4. Corrected: bootstrap runner and dependency version

The initial verification launcher used `os.execv`; the Windows workspace path contains a space and the invocation failed. Replaced it with list-argument `subprocess.call`, then ran the full HTTP suite successfully. The first network and loopback attempts were blocked by the sandbox; reran the same scoped operations with approved escalation, rather than substituting mocked checks.

The initially selected Vite version produced an npm audit warning. Updated to the compatible patched version reported by npm (`7.3.8`) before the first successful build; npm then reported zero vulnerabilities. Python direct/transitive dependencies and the npm lockfile are pinned.

- Launcher/Vite correction: `8ba9bdc`; complete Python pinning and clean-start evidence: `3861c17`.
- Verification: [clean-start results](../verification/startup-results.json), [startup log](../verification/startup.log), [HTTP results](../verification/results.json).
- The clean-start test installs into a fresh copied source tree with no environment/build/database, serves the frontend, then restarts and confirms persisted issuance/revocation.

## 5. Final review: fix demonstrated consistency and validation gaps

The user requested an additional final review in the same session. Added deterministic regressions before changing application behavior. They reproduced three backend issues: mixed-snapshot certificate/audit detail, changed JSON type returning 400 instead of an idempotency conflict, and oversized IDs returning 500. A browser regression also reproduced ACTIVE remaining visible after a successful revoke followed by a failed detail refresh.

- Failing-check checkpoint: `4fb24c8`; fixes and final regression evidence: `37e4b5c`.
- Fixed detail reads with a transaction snapshot and returned certificate plus audit directly from the revoke transaction. React now applies that committed result rather than depending on another GET.
- Moved new-payload validation after stored-key fingerprint comparison and bounded route IDs to SQLite's integer domain.
- Also corrected fresh-checkout test harnesses to create their ignored temporary directory; an isolated startup check now proves this path.
- Evidence: [final review and requirement matrix](../verification/final-review.md), [original backend failures](../verification/review-before-fixes.json), [original browser failure](../verification/review-ui-before-fixes.json), [passing review checks](../verification/review-results.json), [passing browser results](../verification/ui-results.json).
- Additional checks confirmed mixed per-learner rollback, whole-operation rollback/retry, revoked/empty behavior and exact DST transition boundaries without requiring application changes.

## 6. Submission packaging: include portable history and disclose readiness

The user requested a submission package while reserving Section 6. A source-only ZIP would omit the assessment's required Git history, so the package includes both the exact committed source tree and a self-contained Git bundle. The packaging script requires a clean tree, checks required files, verifies every manifest hash, clones the bundle into an isolated directory, verifies its commit/history count and runs `git fsck`.

The package records the source SHA, AI snapshot boundary and Section 6 hash. It is explicitly a snapshot pending candidate finalization; it does not claim that the blank answers or live-session evidence are complete. Generated archives are excluded from Git to prevent recursive packaging. `SUBMISSION_CHECKLIST.md` explains the final export, candidate confirmations, regeneration and required repository URL/final SHA submission.

The first packaging run completed the archive and independent restore assertions but failed while removing read-only Git pack files from the temporary clone on Windows. Corrected cleanup to remove the read-only attribute only within that verified temporary directory, then reran the full packaging checks. The original failure remains in the native AI log.
