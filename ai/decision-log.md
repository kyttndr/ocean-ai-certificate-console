# Decision log

Entries will link actual sessions, commits and verification evidence. No fabricated AI errors.

1. Accepted: SQLite with explicit transactions and durable operation responses. This makes retries replay the original issued/skipped/failed results, rather than recalculating a different result. Verification: A2 and A3, pending implementation.
2. Design tradeoff: one synchronous transaction per bulk operation, with SQLite serializing writes. This is deliberately small; no job queue is introduced for this assessment. Exports use separate read connections and bounded streaming batches. Verification: A2 and A6, pending implementation.
3. Correction to the planning scope: verify the real HTTP server and disk-backed database, not only handler functions; simultaneous requests and restart persistence are part of verification. Verification pending. This is a verification decision, not a claim that an AI bug occurred.
