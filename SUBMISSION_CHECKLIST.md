# Final submission checklist

The product and review work are implemented and verified, and the submission email has been sent. The submitted snapshot is `cd89a6f341e67e74fe7f544e0903df2d96a0fa78`; subsequent documentation/evidence commits do not change the SHA in that email. Post-chat evidence finalization remains a separate housekeeping step.

## Finalization status and remaining steps

1. **Section 6 received and saved.** The candidate reports independently completing all three answers. Their supplied file is committed verbatim as `written-answers.md` in `b46f1d6`; its content has not been reviewed or edited by AI.
2. **Finalize the completeness declaration in `ai/completeness.md`.** Confirm Section 6 was completed without AI only when that is true. Disclose any additional AI tools, sessions, autocomplete or export limitations outside this chat. Add the required original evidence and one index row per additional session. Do not remove unsuccessful runs or fabricate decisions.
3. **Refresh this chat's native evidence after the chat ends.** Run the command below, then inspect any newly included material for credentials or private third-party information. If redaction is needed, use narrow `[REDACTED: reason]` replacements without changing substance. The current snapshot's exact boundary is in `ai/capture.json`.
4. **Commit the final candidate work and evidence.** Preserve existing history; do not squash it away. Review `git status`, ensure the intended files are committed, and obtain the final SHA using `git rev-parse HEAD`.
5. **Rebuild the package from that clean final commit.** Run `python scripts/package_submission.py`. It creates a new SHA-specific package and verifies the ZIP, hashes, required files and independent Git-bundle restoration. Use the new package, not an older snapshot containing the empty Section 6 file.
6. **Publish the repository and verify reviewer access.** The assessment asks for a repository URL with full Git history and the final commit SHA. Push the submission branch to your chosen repository and confirm the reviewer can open that exact commit. The public repository is https://github.com/kyttndr/ocean-ai-certificate-console. The full Git history has been pushed. The candidate explicitly approved public visibility, and anonymous access has been verified. The ZIP/bundle supplements the required repository URL.
7. **Submission email sent to `michael.wang@teohcapital.com`.** Sent under the candidate's explicit instruction on December 6, 2026 at 16:05:33 America/Toronto. Subject: `Ocean AI Labs Technical Assessment Submission — Kyle Sun`. Gmail message `1a24d2d24bf100b5` was verified with the `SENT` label. It includes the public repository URL, branch, submitted SHA `cd89a6f341e67e74fe7f544e0903df2d96a0fa78`, and `python scripts/start.py`. This follow-up records the completed send; no second email is being sent.

## Post-chat evidence refresh

From the repository root in PowerShell:

```powershell
python scripts/export_evidence.py --final --source 'C:\Users\kyoto\.codex\sessions\2026\12\06\rollout-2026-12-06T15-07-28-01a24cf7-f6e1-7471-beff-51f5072383a9.jsonl'
```

Use `--final` only after you have finished this AI chat. If you continue chatting later, refresh again after that work ends. The command exports this session and regenerates its index; if you have additional sessions, preserve their rows and original exports when finalizing the index.

After independently completing Section 6, updating the declaration, and refreshing/reviewing evidence:

```powershell
git add written-answers.md ai README.md SUBMISSION_CHECKLIST.md
git commit -m "Complete candidate answers and final AI evidence"
git status --short
python scripts/package_submission.py
git rev-parse HEAD
```

Only run the commit command after confirming what you intend to submit. The packaging script requires a clean working tree. Generated packages are ignored by Git to avoid embedding archives inside later archives.

## What the package includes

- `source/`: committed application, pinned dependencies/lockfile, startup and large-data scripts, verification scripts/results, README, original AI evidence, session index, decision log, completeness declaration, instruction files, and the candidate-owned answers file exactly as committed.
- `repository.bundle`: complete reachable history of the submission branch, independently verified by cloning and running `git fsck`.
- `manifest.json`: exact commit/branch, history count, evidence boundary, byte counts and SHA-256 hashes.
- `START-HERE.txt`: startup, history restoration and readiness instructions.

The output directory also contains `SHA256SUMS.txt` and `package-checks.json`. Local databases, installed dependencies, build caches and temporary files are excluded. Demo data is initialized by the startup script.

## Verification already completed

- A1-A7 plus rollback/restart/validation: 10 passing checks.
- Final-review edge cases: 7 passing checks.
- Browser workflows: 8 passing checks.
- Clean startup, persistence after restart, and fresh browser fixture: 3 passing checks.
- 100,000-row export completed below the 60-second requirement, with stable repeated exports and overlapping list requests.

See `verification/final-review.md` and the machine-readable reports for exact evidence and limits. No additional full app test run is required solely because you add your independent written answers or refresh logs. If you change application code, rerun the relevant checks before packaging.

## Submission and follow-up checks

- [x] Candidate-supplied Section 6 file is present and matches the original attachment byte-for-byte; independent authorship is reported by the candidate.
- [x] The candidate confirmed no other AI tools or sessions were used; the declaration records that confirmation.
- [ ] The final evidence includes the last AI reply and any later interactions; necessary narrow redactions are complete.
- [x] README and completeness statements now reflect the supplied answers; recheck if further changes are made.
- [ ] The actual timeline is retained honestly. The assessment's one-hour limit includes planning, documentation and packaging; do not fabricate timestamps or claim compliance without checking the recorded timeline.
- [ ] The final commit contains intended changes and the working tree is clean.
- [ ] The package matches that final SHA, and `package-checks.json` reports PASS.
- [x] Repository published with full Git history; remote commit IDs verified against local history.
- [x] Public access explicitly approved and verified without authentication; the reviewer needs no invitation.
- [x] The submission email was sent under the candidate's explicit instruction; Gmail confirms the `SENT` label (details above).
