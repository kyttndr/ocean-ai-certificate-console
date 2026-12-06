# Final assessment review

Reviewed on 2026-12-06 against the supplied assessment, version 20261102. The review covers the product, A1-A7, startup, demo data, evidence and packaging. Section 6 answers were not read, generated or modified.

## Outcome

No known failing required product or acceptance scenario remains in the exercised checks. Four application edge cases and one fresh-checkout test-harness issue were found and fixed. The pre-fix failures are retained; passing results are not substituted for the original evidence.

Reproduction checkpoint: `4fb24c8`. Fix and regression-evidence checkpoint: `37e4b5c`.

## Findings and fixes

| Finding | Reproduction / impact | Fix | Evidence |
|---|---|---|---|
| Detail could combine different database states | Commit revocation between the certificate SELECT and audit SELECT. The response said ACTIVE but included a revocation audit. | Read certificate and audits within one snapshot transaction. A read that overlaps revocation can return the consistent original state; a later request returns REVOKED with its audit. | `detail_snapshot` in [before](review-before-fixes.json) and [after](review-results.json). The race is coordinated with events and a SQLite trace callback, not timing sleeps. |
| Successful revocation could still look ACTIVE | Let the POST succeed, then fail the follow-up detail GET. The dialog retained its old ACTIVE state and offered revocation again. | Return committed certificate plus audit from the revoke transaction and apply that response directly in React. | [Failing browser regression](review-ui-before-fixes.json), then test `successful revocation stays revoked if subsequent detail reads fail` in [passing browser results](ui-results.json). |
| Changed JSON type returned the wrong conflict status | Reuse a successful idempotency key with `[]`, a string, a number or a boolean. Early shape validation returned 400 rather than A3's 409. | Compare the full canonical request fingerprint before validating the shape of a new operation. Fresh invalid operations remain rejected. | `changed_json_type` in [before](review-before-fixes.json) and [after](review-results.json). Original stored result and database counts remain unchanged. |
| Oversized route IDs caused 500 | Request certificate ID `9223372036854775808`; Python's integer could not bind to SQLite's signed 64-bit integer. | A bounded route converter accepts only positive SQLite IDs and returns 404 for nonexistent/out-of-domain routes before querying or mutating. | `oversized_ids` in [before](review-before-fixes.json) and [after](review-results.json), covering detail, revoke and course issuance. |
| Fresh browser-test checkout depended on ignored local state | Inspection found `TemporaryDirectory(dir=ROOT/'tmp')` without creating its parent. `tmp` was ignored by Git, so running browser checks immediately after startup could fail. | Both harness entry points create their temporary parent. Add a clean-copy browser-fixture launch before any temporary directory exists there. | `browser_fixture` in [startup results](startup-results.json). This finding was detected by inspection, not by the earlier UI failures. |

## Requirement coverage

| Assessment area | Review result / evidence |
|---|---|
| Approved stack and persistent store | React, Flask/Waitress, file-backed SQLite. Dependency versions and lockfile committed. |
| One-command startup | `python scripts/start.py` exercised in an isolated copy without environment, dependencies, build or database. Frontend and API load; restart preserves changes. |
| Required seed data | East/Sydney and West/Perth, prescribed admins, shared Safety 101/Alex Lee names, complete/incomplete/already-certified enrollments and the exact UTC date fixture. |
| Actor selection and A1 isolation | Both directions tested for list, detail, issue, revoke and export. Same-named learners resolve to distinct tenant records. Unauthorized attempts leave no certificate/audit/operation side effects. |
| List workflow | Search by learner or serial, pagination, allowlisted sorts, stable tie-breaker, loading/empty/error states and retry. Browser tests cover actor changes with delayed old responses. |
| Bulk issue and A2/A3 | Eight concurrent same-key callers, sequential replay, distinct-key duplicate prevention, conflicting request race, changed payload/type conflicts, and replay after server restart. UI prevents double submission and preserves its key after a lost response. |
| Eligibility and A4 | Completed learners only; explicit incomplete/duplicate skip reasons. Added mixed-course test proves a failed middle learner does not remove successful neighbors and can be retried under a new key. |
| Detail and A7 | Full certificate fields, tenant-local date, status, confirmation/cancel, audit display, repeat/concurrent revoke without duplicate events. Snapshot and failed-refresh edge cases now covered. |
| A5 timezone/date behavior | Exact Sydney/Perth expected values, winter offset, local-midnight and date-tie ordering. Added exact Sydney DST backward/forward transition boundaries. Browser uses an unrelated timezone. |
| CSV and A6 | Correct columns/escaping, search/sort shared with list, all pages exported, 100,000-row isolated fixture, matching West adversarial data, deterministic equal-key ordering, repeated exact exports and successful concurrent list requests while export generator is active. |
| Failure atomicity | Test-only failure after a certificate insert rolls back that learner; an infrastructure failure after earlier successful work rolls back the entire operation including stored key. Same-key retry can then succeed. |
| Empty/revoked cases | Empty courses return durable zero-count outcomes; empty exports contain the CSV header; revoked certificates are skipped rather than silently reissued. |
| Git and AI evidence | Chronological checkpoints, native session snapshots, index, original instruction files, actual corrections and verification links. Live-snapshot boundary remains explicitly disclosed. |
| Section 6 at the time of code review | Untouched. File SHA-256 was `E3B0C44298FC1C149AFBF4C8996FB92427AE41E4649B934CA495991B7852B855` (empty file). Candidate work remains pending. |

## Verification results

- [Acceptance suite](results.json): all 10 checks passed, including A1-A7, rollback, restart and validation.
- [Additional review checks](review-results.json): all 7 passed.
- [Browser suite](ui-results.json): all 8 passed.
- [Clean startup](startup-results.json): initial startup, restart persistence and fresh browser-fixture startup all passed.
- Full 100,000-row export: **0.663 seconds**. Six filtered 66,666-row exports: **0.333-0.568 seconds**. Concurrent list requests: **0.056-0.080 seconds**. These are local measurements, not cross-machine guarantees.
- The actual local app was restarted with the fixes. Before/after comparisons found its existing 3 certificates, 4 audit events and 1 operation unchanged, including all stored field values. No review test mutated the user's demo data.

## Remaining boundaries

The application intentionally retains the documented assessment scope: public demo tokens, fixed tenant timezones, one SQLite writer, synchronous bulk issuance, ASCII case-insensitive search and browser Blob downloads. No production-authentication/deployment claim is made, and no broader capacity claim is inferred from A6.

At the time of this code review, the candidate's Section 6 answers were pending. They have since been supplied and saved verbatim (see the update below). At that review stage, external publication and email had not been requested or performed. Subsequently, the repository was published with explicit approval and the submission email was sent with snapshot SHA `cd89a6f341e67e74fe7f544e0903df2d96a0fa78` (see `../SUBMISSION_CHECKLIST.md`). A final post-chat evidence refresh remains separate housekeeping. The native session timestamps retain the actual assessment/review timeline.

The live AI snapshot cannot contain the future final reply. [Completeness instructions](../ai/completeness.md) provide the exact final-refresh command; the capture metadata identifies what is currently included.

## Subsequent candidate-answer update

The candidate supplied their independently completed answers after the code review. Commit `b46f1d6` stores the supplied file verbatim. Its SHA-256 is `3a5288f953a315e2bbf57c229ae7adefd0b809031eb66d158a7668370d3cbd51` (7,273 bytes), matching the original attachment. This is a file-integrity check, not AI review of the answer content. The earlier empty-file hash above records the historical review state.
