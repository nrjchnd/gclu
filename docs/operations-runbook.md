# Operations, Release, and Pilot Rollback Runbook (R04-R09)

## Release Artifacts and Probes (R04, R05)

- Runtime containers run as non-root with read-only rootfs and pinned dependency digests (`scripts/test-images.env`).
- Readiness probe requires valid tenant secret injection, verified graph revision loaded, and `gclu_engine_set_write_policy(engine, 0)` for read-only pilot.
- Secret rotation reloads credentials without interrupting active pinned sessions.

## Incident Escalation and Rollback (R06, R07, R09)

1. **Trigger**: Any cross-tenant lookup, fabricated success, crash, or SLO breach.
2. **Immediate Action**: Divert new calls to the prior IVR route, keep `allow_writes = false`, and allow active pinned sessions to drain.
3. **Rollback**: Call `gclu_engine_activate_revision(engine, tenant_id, graph_id, previous_revision)` and verify active session preservation.
4. **Pilot Scope**: Read-only `order-status-ivr` only; no writes, no prediction, no external customer traffic without explicit operator approval.
