# Action execution contract

`action-contract.schema.json` defines contract version `1.0`. Every message is correlated by tenant, graph, pinned revision, operation ID, and correlation ID. These identity fields are copied unchanged into results, errors, and retry directives. `operation_id` is stable across every attempt and is the backend idempotency and reconciliation key.

## Request

A request identifies the graph action, its absolute RFC 3339 deadline, authority mode (`read` or `write`) and policy decision, and normalized `inputs`. `input_validation` must be `validated`; adapters must validate and normalize values against the action/entity contract before constructing a request. A denied authority decision is a refusal record and must never be dispatched. The deadline bounds the complete operation, including retry delays.

## Result and error

Result outcomes have distinct meanings:

- `pending`: accepted for asynchronous work; no business success has been established.
- `confirmed`: the backend has confirmed business success; validated `outputs` are required.
- `rejected`: the backend has definitively declined or failed the operation.
- `unknown`: the effect may have occurred, but its outcome is not known. Reconcile by the same operation ID before retrying a write.

Only `confirmed` may drive success messaging. `pending`, `rejected`, and `unknown` cannot carry outputs. Errors carry a stable code, category, retryability, and an optional rejected or unknown outcome. Validation and authority failures are terminal. A timeout after possible dispatch is `unknown`, not proof of rejection.

## Retry

A retry directive is allowed only for a retryable condition, before the original deadline, and with `same_operation_id: true`. `attempt` is one-based and cannot exceed `max_attempts`; attempts and delay are bounded by the request deadline. A retry must not create a fresh operation ID. For an uncertain write, reconcile first; do not blindly replay. Backend idempotency support is required for any write retry.

This contract describes messages and constraints. It does not grant write authority: pilot policy denies writes at dispatch even when a graph requests them.
