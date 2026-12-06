# Certificate Admin Console

A local, multi-tenant training certificate console built with React, Flask, Waitress and persistent SQLite. The API enforces tenant boundaries, durable bulk-request idempotency, atomic audits, tenant-local dates and streaming CSV export.

## Start

Prerequisites: **Python 3.11+**, **Node.js 20.19+ or 22.12+**, and npm on PATH. The first run needs internet access to install the declared dependencies. Tested on Windows with Python 3.12; the bootstrap also supports POSIX paths, but Linux/macOS startup has not been exercised here.

From the repository root:

```sh
python scripts/start.py
```

Open **http://127.0.0.1:8000**. The command creates `.venv`, installs pinned Python dependencies, runs `npm ci`, builds React, initializes `data/demo.sqlite`, and serves the frontend and API on one origin. Stop with Ctrl+C. Restarting retains certificates, operations and audits; demo data is not reset.

Use a separate database or port when desired:

```sh
python scripts/start.py --database data/review.sqlite --port 8001
```

Only `127.0.0.1` is bound. The demo actor selector is intentionally not production authentication.

| Actor | Tenant | Timezone | Authorization header |
|---|---|---|---|
| alice@east.test | East | Australia/Sydney | `Bearer east-demo-token` |
| bob@west.test | West | Australia/Perth | `Bearer west-demo-token` |

These tokens are public demo constants, not credentials for any external service.

## Demo workflow

1. Select Alice or Bob in the top-right actor selector.
2. Choose **Safety 101**, then **Issue eligible learners**. Alex Lee is completed and eligible, another learner is incomplete, and a third is already certified.
3. Inspect the per-learner result and search for Alex in the certificate register.
4. Open **View**, inspect the local issuance time and audit trail, and revoke with confirmation.
5. Search/sort the register, then **Export CSV**. Export includes all matching rows, not just the current page.
6. Switch actors. Both tenants contain Safety 101 and Alex Lee, but their records remain separate.

Default IDs: East course `1`, West course `2`, East Incident Response course `3`; seeded East certificate `1`, West certificate `2`. Both seeded certificates use `2026-01-10T13:30:00Z`. Alice sees `2026-01-11 00:30`; Bob sees `2026-01-10 21:30`, regardless of the browser timezone.

## Verification

After startup has installed dependencies, the second command runs the real-HTTP acceptance suite:

```sh
python scripts/verify.py
```

It launches isolated Waitress servers on ephemeral loopback ports with fresh disk-backed SQLite databases. It does not change the demo database. It runs A1-A7 plus failure rollback, restart persistence and invalid-input/foreign-key checks; writes `verification/results.json`; and exits nonzero on failure. The expected, deliberately injected learner-failure traceback is part of the rollback test, not a failed verification result.

Each scenario can be reproduced separately, for example:

```sh
python scripts/verify.py --scenario A2 --output verification/a2.json
python scripts/verify.py --scenario A6 --output verification/a6.json
```

| Scenario | Exact reproduction | Expected assertions |
|---|---|---|
| A1 Tenant isolation | `python scripts/verify.py --scenario A1` | Both actors attempt foreign detail/revoke/issue, list/export with shared learner names, and tenant-query override. Foreign detail/revoke/course return 404, override returns 400, invalid actor returns 401. No unauthorized certificates, operations or audits. After each tenant issues to Alex, list/export still show only its own serial. |
| A2 Retry safety | `python scripts/verify.py --scenario A2` | Eight simultaneous requests share one key; sequential replay returns the identical operation and outcomes. Exactly one new certificate and issuance event. Eight distinct subsequent keys cannot duplicate issuance. |
| A3 Key misuse | `python scripts/verify.py --scenario A3` | Reuse a key for another course and a changed payload: 409, original result unchanged. Race two course requests under one key: one 200 and one 409. |
| A4 Learner outcomes | `python scripts/verify.py --scenario A4` | Completed Alex receives one certificate; incomplete and already-certified learners are skipped with explicit reasons. Exactly one new issuance audit. |
| A5 DST/local date | `python scripts/verify.py --scenario A5` | Exact Sydney/Perth timestamps above, winter Sydney conversion, midnight boundary, date-based ascending/descending order with stable ID ties, identical CSV/list order. |
| A6 Export growth | `python scripts/verify.py --scenario A6` | Generate exactly 100,000 East rows plus adversarial West data. Search Batch, export twice for learner/date/course sorts, and compare every field/ordered serial to an independent Python expectation. Six filtered exports each contain 66,666 rows, repeat byte-for-byte, finish under 60 seconds, and permit a list request while the server export generator is active. Also export all 100,000 East rows. |
| A7 Revocation | `python scripts/verify.py --scenario A7` | Revoke once and repeat with eight simultaneous callers. All receive the same revoked state; precisely one revocation audit exists. |
| Failure rollback | `python scripts/verify.py --scenario failure` | A test-only hook fails after certificate insertion; the learner savepoint removes both certificate and audit effects. A failed outcome is durably replayed. |
| Restart | `python scripts/verify.py --scenario restart` | Restart the HTTP server using the same database: issuance result, revocation and counts remain unchanged. |
| Validation | `python scripts/verify.py --scenario validation` | Reject invalid pages/sorts/payloads/missing keys; treat search wildcards literally; reject cross-tenant foreign keys. |

For manual API exploration (use `curl.exe` in PowerShell):

```sh
curl -H "Authorization: Bearer east-demo-token" "http://127.0.0.1:8000/api/certificates?sort=issue_date&direction=asc"
curl -X POST -H "Authorization: Bearer east-demo-token" -H "Content-Type: application/json" -H "Idempotency-Key: example-1" -d "{}" http://127.0.0.1:8000/api/courses/1/issue
curl -H "Authorization: Bearer west-demo-token" http://127.0.0.1:8000/api/certificates/1
curl -X POST -H "Authorization: Bearer east-demo-token" http://127.0.0.1:8000/api/certificates/1/revoke
```

### Browser verification

From the repository root after bootstrap:

```sh
npm --prefix frontend exec -- playwright install chromium
npm --prefix frontend run test:ui
```

The browser suite launches its own database/server on port 8011 and uses a browser timezone of America/Los_Angeles. It checks search, sort, pagination, empty/loading/error states, server-error retry, actor switching with a delayed old response, double-click prevention, lost-response retry with the same key, revocation confirmation/cancel/audit, successful revocation when later detail reads fail, CSV across pages, and mobile overflow. It writes `verification/ui-results.json` and desktop/mobile screenshots. Tests run in a fixed order against one isolated fixture; the bulk/revoke tests intentionally change that fixture.

The first browser run found a mobile overflow defect and ambiguous test selectors. `verification/ui-first-run.json` preserves that failed run. The final review added a revocation regression test; all eight browser tests now pass. `verification/mobile-before-fix.png` and `verification/mobile.png` show the before/after layout.

### Final-review edge cases

```sh
python scripts/review_checks.py
```

Seven additional isolated checks cover oversized route IDs, changed JSON payload types under an existing key, certificate/audit consistency during a concurrent revocation, mixed learner failures, whole-operation rollback, revoked certificates/empty courses/empty exports, and exact Sydney DST fold/gap boundaries. Results are in `verification/review-results.json`; the deliberately failing pre-fix run is retained in `verification/review-before-fixes.json`. See [the final review](verification/final-review.md) for findings and requirement coverage.

### Clean-start verification

```sh
python scripts/verify_startup.py
```

Creates a temporary source copy with no environment, node_modules, build, or database; runs the documented startup command; fetches the built frontend and its JS asset; issues/revokes; restarts; and verifies persistence. It also starts the browser fixture before any `tmp` directory exists in the copy. It removes only its own temporary copy. Results and installation output are in `verification/startup-results.json` and `verification/startup.log`.

### Observed results

The committed reports contain actual measurements, machine/runtime details and timestamps. On the implementation machine, all ten acceptance scenarios, seven additional review checks and eight browser tests passed. The latest full 100,000-row export took approximately 0.66 seconds; filtered exports took 0.33-0.57 seconds; overlapping list requests took 0.06-0.08 seconds. Clean startup took about 18 seconds and restart about 7 seconds; the fresh browser fixture also passed. These are local measurements, not a performance guarantee on other hardware.

## Generate a large dataset manually

```sh
python scripts/seed_large.py --database data/large.sqlite --count 100000
python scripts/start.py --database data/large.sqlite --port 8002
```

Use a new database path. The generator creates exactly the requested total of East certificates (including the seeded East row), issuance audits, completed enrollments, equal sort keys, CSV quoting edge cases and matching West records. It refuses `data/demo.sqlite` and refuses to append the large fixture twice. The quick-start dataset is unchanged.

In the UI on port 8002, search **Batch**, select a sort, and export twice. In a second browser tab request the list while the export is downloading. The automated A6 check verifies overlap and exact contents more reliably than manual timing.

## API contract

All `/api` routes require `Authorization: Bearer <demo-token>`. Tenant IDs never come from request bodies, query strings or route IDs. Unknown/foreign certificate and course IDs return the same 404 form. Errors have `{"error":"message"}` bodies.

| Method/path | Input/result |
|---|---|
| `GET /api/me` | Current actor, tenant and timezone |
| `GET /api/courses` | Current tenant's courses |
| `GET /api/certificates` | `search`, `sort`, `direction`, `page`, `page_size`; returns `items,total,page,page_size` |
| `GET /api/certificates/{id}` | Certificate, tenant-local timestamp and audit events from one read snapshot |
| `POST /api/courses/{id}/issue` | Empty JSON object `{}` and required `Idempotency-Key` header; returns operation ID, completed status, counts, per-learner outcomes |
| `POST /api/certificates/{id}/revoke` | No body required; returns committed certificate and audit events; repeat returns the unchanged revoked certificate |
| `GET /api/certificates/export.csv` | Same search/sort as list; pagination does not limit the exported rows |

Sort fields: `learner`, `course`, `serial`, `issue_date`, `status`. Directions: `asc`, `desc`. Default: local `issue_date desc`. Every sort adds `certificate.id asc` as its final tie-breaker. Pages start at 1; page size is 1-100 (API default 20, UI 10). Search matches learner name or serial, trims surrounding whitespace, treats `%`/`_` literally, and uses SQLite's ASCII case-insensitive matching. Full Unicode case folding is not implemented.

CSV columns: `learner_name,course_title,serial_number,issue_date`. `issue_date` is `YYYY-MM-DD` in the tenant timezone. Details/list also show `issued_local` with hour/minute, the timezone name and the UTC source timestamp.

## Correctness choices

- **Tenant integrity:** Every entity is tenant-bound; composite foreign keys enforce tenant-safe enrollment/certificate/audit relationships. Every connection enables foreign-key checks.
- **Retry durability:** A key is scoped to `(tenant,actor,key)`. A canonical fingerprint includes the course and entire JSON payload. Reuse with a different well-formed JSON request is 409, including changes to the JSON type. New operations still require an empty JSON object. The original response is persisted, including issued/skipped/failed outcomes, and replayed after restarts.
- **Atomicity:** `BEGIN IMMEDIATE` serializes issuance/revocation writes. One operation transaction contains certificate changes, audits and result storage. Per-learner integrity failures roll back to a savepoint. Infrastructure errors roll back the whole operation and do not report success.
- **Constraints:** Unique tenant/course/learner certificates and unique certificate/action audit events defend against duplicate side effects independently of the UI.
- **Detail consistency:** Certificate state and audit events are read in one database snapshot. Revocation returns both from its write transaction; the UI applies that committed response directly, so a failed follow-up read cannot leave it displaying ACTIVE.
- **Eligibility:** Completed and never certified. A revoked certificate remains an existing certificate; automatic reissue is not supported. Incomplete learners are skipped with `incomplete`; existing certificates with `already_certified`.
- **Dates:** UTC is authoritative. IANA timezone conversion derives display timestamps and a materialized local calendar date. Tenant timezones are fixed in this demo; there is no timezone-edit workflow.
- **Exports:** Shared SQL filter/order construction, whitelist-only sort identifiers, parameterized search, separate read connection/snapshot, fetch batches of 500, CSV writer for correct escaping, generator response and cleanup on close. The browser downloads a Blob, so browser memory grows with the CSV; server-side Python does not build the full CSV in memory.
- **Concurrency tradeoff:** SQLite WAL plus eight Waitress threads allows overlapping reads/exports, but only one database writer at a time. Bulk issuance is synchronous and intended for modest course sizes; 100,000-row support is specifically for exports. Busy timeout is 30 seconds, with retryable 503 on lock exhaustion. Retry with the same key.
- **UI retry:** A failed transport retains the operation key and selected course until retry succeeds. A full browser reload resets that in-memory retry state, but database uniqueness still prevents duplicate certificates/audits.

## Repository map

- `backend/db.py`: schema, constraints, connections, timezone conversion and demo seed.
- `backend/app.py`: actor-scoped API, transactions, exports and frontend serving.
- `frontend/src/`: React workflows and responsive styles.
- `scripts/`: bootstrap, large fixture, acceptance runner, clean startup check and original-log export.
- `verification/`: machine-readable results and visual evidence.
- `ai/`: original session evidence, index, decisions, capture boundary and completeness declaration.
- `AGENTS.md`: repository AI instructions.
- `written-answers.md`: candidate-supplied independent Section 6 answers, copied verbatim without AI content review or editing.

## AI evidence and remaining submission work

See [SUBMISSION_CHECKLIST.md](SUBMISSION_CHECKLIST.md) for the ordered finalization steps and post-chat commands. `python scripts/package_submission.py` packages a clean committed tree, full Git history in a bundle, and verification manifests under `output/submission/<commit>/`. It never edits Section 6. The package is a snapshot until the candidate-owned checklist is complete.

See `ai/completeness.md` and `ai/decision-log.md`. Original session JSONL includes the planning chat, implementation, failed commands, corrections and verification. It is not replaced by screenshots or a curated summary. All timestamps in the evidence index are UTC.

The session is still live while its snapshot is written. `ai/capture.json` records the exact final captured record. After this chat ends, rerun the export script with the original JSONL path described in `ai/completeness.md`, then commit the refreshed snapshot/index. This captures the final reply and final housekeeping without pretending they were present in an earlier snapshot.

The candidate has supplied Section 6 and stated that it was completed independently. Remaining housekeeping: refresh final evidence after the chat ends and review any necessary redactions. The repository is now public, so reviewer access does not require an invitation. Full Git history has been pushed to the public repository. The candidate confirmed that no other AI tools or sessions were used. The public submission repository is https://github.com/kyttndr/ocean-ai-certificate-console. The approved submission email was sent to `michael.wang@teohcapital.com` on December 6, 2026, referencing commit `cd89a6f341e67e74fe7f544e0903df2d96a0fa78`. Gmail confirmed its `SENT` status. Later documentation/evidence commits preserve that submitted snapshot.

## Known limitations / unfinished work

No known failing A1-A7 case in the committed verification suite. The operational limitations above (demo tokens, one SQLite writer, synchronous bulk requests, fixed tenant timezone, ASCII case folding, browser Blob export) are explicit scope choices. Large-course bulk issuance, production deployment and broader load testing were not attempted. Automated checks cannot prove behavior on all machines or every failure mode. The repository URL and submitted SHA have been emailed; Section 6 is present as supplied by the candidate. Post-chat evidence finalization remains subject to the live-snapshot limitation above.

The assessment allocates one hour including planning, documentation and packaging. The original session records the actual start and all subsequent activity; no time-limit compliance claim is fabricated.
