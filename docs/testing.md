# Testing and verification

## Automated suite

Run the backend suite from `backend/`:

```powershell
..\..\.venv\Scripts\python -m pytest tests -q
```

The suite is intended to cover bootstrap and dashboard data, family scoping,
firewall policy, approval and mandate binding, payment idempotency, mock callbacks,
UNKNOWN status verification, recovery, post-purchase sandbox refunds, injection
handling, demo reset, and the MCP stdio transport. The test files are the source of
truth for the current assertions.

## Verification boundaries

The automated tests do not establish that a remote LLM supports tool calling, that
TBC sandbox credentials or account settings are valid, or that a live merchant
catalog is accurate. The app has no browser E2E suite or load/concurrency testing.
PostgreSQL is an optional local deployment target and must be checked separately.

No result in this document should be read as a test run performed today. Record the
date, command, environment and result when running verification for a release.

## Manual demo checks

1. Start the API and web client, then open the dashboard and confirm values load
   from the backend.
2. Submit a Georgian shopping request and inspect the planner label and timeline.
3. Confirm a basket over the autonomous limit waits for approval.
4. Approve the exact proposal and verify the mock provider status before calling
   the order completed.
5. Trigger a payment timeout and verify status lookup occurs before any retry.
6. Exercise a recovery toggle and confirm the rebuilt basket passes the firewall.
7. Report a delivery issue and confirm the UI distinguishes a user claim from
   verified evidence and labels refunds as sandbox.
8. Inspect Security Center for the audit entries and verify the chain status.

## Release checklist

- [ ] Backend pytest suite passes.
- [ ] Frontend production build completes.
- [ ] Mock-only demo completes without real payment credentials.
- [ ] LLM path is exercised with the exact configured provider/model, or the demo
      explicitly shows deterministic fallback.
- [ ] TBC remains disabled unless sandbox credentials and the official sandbox base
      URL are supplied and separately verified.
- [ ] All retail source prices have a source URL and observation date; stale prices
      are explicitly marked as such or removed from comparison.
- [ ] PostgreSQL and Docker claims are marked unverified until their setup is run.
