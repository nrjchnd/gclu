# Write Operations Rollout, Freeze, and Reconciliation Runbook (W06)

## Preconditions

1. Writes are disabled by default (`gclu_engine_set_write_policy(engine, 0)`).
2. Durable operation ledger (`gclu_operation_ledger.py`) must be healthy and reachable before enabling writes.
3. Backend endpoint must support idempotent `operation_id` deduplication and `/operations/{operation_id}` status lookup.

## Freeze Procedure

1. Set write policy to `0` (`allow_writes = false`) on all active engine instances.
2. Read-only lookup routes (`order-status-ivr`) remain active during write freeze.
3. Drain in-flight write operations and record all `pending` / `unknown` operation IDs from `pending_operator_queue(tenant_id)`.

## Reconciliation Drill

1. Run `reconcile_unknown(tenant_id, querier)` against the backend status endpoint for every `unknown` or `pending` `operation_id`.
2. Verify that every `operation_id` in the ledger resolves to `confirmed` or `rejected` with zero unqueued `pending` IDs before resuming writes.
3. Confirm backend effect count equals `1` per `confirmed` operation and `0` per `rejected` operation.
