# Data handling and privacy defaults

This document defines proposed operational defaults for compiler input, provider calls, runtime telemetry, and test evidence. They are design targets, not evidence that the current implementation enforces them. Deployments must configure and verify these controls before receiving caller data. Keep the compiler private until authentication, tenant authorization, limits, redaction, deletion, and audit controls are implemented.

## Data classes

| Class | Examples | Handling |
|---|---|---|
| Direct identifiers | Caller name, phone number, email, account or payment number | Collect only when required. Redact before provider requests, logs, traces, and analytics. Do not persist raw values in compiler artifacts. |
| Conversation content | Caller utterances, transcripts, audio, agent responses | Treat as sensitive even when no identifier is detected. Do not send to a provider unless the deployment explicitly permits it and the configured provider contract has been reviewed. Never place raw content in logs or telemetry. |
| Tenant and operational identifiers | Tenant, graph, session, operation, and request IDs | Use opaque, scoped identifiers. Keep tenant association in access-controlled operational stores. Avoid caller-derived identifiers. |
| Compiled and knowledge data | Graphs, prompts, knowledge base sections, manifests | Treat as tenant-confidential. Store only in the tenant's authorized scope; provider transmission follows the same allowlist and redaction gate as other input. |
| Secrets and credentials | API keys, tokens, authorization headers | Never include in prompts, fixtures, logs, traces, or artifacts. Inject from a secret store and rotate independently. |
| Security and audit metadata | Actor, tenant, operation, outcome, timestamp, policy version | Store the minimum needed to establish access and deletion actions. Exclude utterances, audio, and direct identifiers. |
| Synthetic test data | Clearly artificial fixture values and opaque IDs | May be retained in source control when it cannot identify a person or be mistaken for production data. |

## Permitted sinks

| Sink | Permitted content | Required controls |
|---|---|---|
| Provider request | Minimum task input after redaction, only for an explicitly approved provider | Redact before serialization and again at the provider boundary. Deny by default when provider or tenant policy is absent. Do not transmit secrets or raw audio unless separately approved. |
| Application logs and traces | Event type, policy version, coarse outcome, duration, opaque IDs | Redact before formatting. No raw prompts, utterances, transcripts, audio, credentials, or direct identifiers. Bound size and access. |
| Audit store | Actor and tenant opaque IDs, action, result, timestamp, policy version | Append-only access controls; no caller content. Record deletion requests and completion without retaining deleted payloads. |
| Tenant data store | Explicitly required compiler jobs or approved operational records | Tenant isolation, encryption, access checks, expiry, and deletion propagation to derived data and backups according to documented backup expiry. |
| Test artifacts and source control | Synthetic vectors, redacted summaries, code | Reject raw production samples. Review fixtures for secrets and realistic personal data before commit. |

Redaction is a gate before every outbound or persistent sink, not merely an ingestion option. Preserve only the stable marker needed for the task. If a value cannot be confidently classified, block the provider request and omit it from logs; do not pass it through as unclassified text.

## Proposed retention and deletion windows

These are conservative starting defaults for a private pilot. An operator may shorten them. Longer windows require a documented purpose, owner, and access policy. Expiry is measured from creation or last necessary use, whichever is stated below.

| Data | Proposed maximum | Deletion behavior |
|---|---:|---|
| Raw uploaded transcript or audio | 0 hours after successful in-memory extraction; otherwise delete within 24 hours of failed or abandoned job | Do not stage in durable storage. Remove temporary copies on success, failure, cancellation, and timeout. |
| Redacted compiler job input and intermediate prompts | 24 hours after job completion | Delete job payloads and intermediate files; keep only sanitized result metadata if needed. |
| Provider request/response payloads | 0 hours in application storage | Do not persist payloads. Provider-side retention must be disabled or contractually reviewed before use. |
| Job status and result metadata | 7 days | Retain opaque job ID, tenant ID, state, timestamps, and result digest; delete payload-bearing fields. |
| Runtime conversation content and audio | 0 hours after the active session | Keep only explicitly approved business records under their own retention policy. |
| Redacted operational logs and traces | 30 days | Rotate and delete on schedule; restrict access and prevent payload fields. |
| Access and deletion audit records | 1 year | Retain minimal actor/tenant opaque IDs, action, outcome, and timestamp; no content. Reassess against applicable obligations. |
| Tenant graphs and knowledge artifacts | Until replacement or tenant deletion; delete within 30 days of a verified deletion request | Remove active, staged, cached, and derived copies. Expire backup copies within 35 days and prevent restoration from reintroducing deleted data. |
| Synthetic fixtures | No expiry while demonstrably synthetic | Remove if later found to contain real or linkable personal data. |

Deletion must cover primary storage, caches, temporary files, derived artifacts, and provider-held data where the provider supports deletion. Return a verifiable completion record containing scope and timestamps, not deleted content. A restore procedure must reapply deletion records before serving restored data.

## Redaction fixture contract

`../compiler/tests/fixtures/privacy.json` contains synthetic-only input and exact expected redaction markers. The fixture is a contract for tests: a sink marked `deny` must receive no value, while an `allow_redacted` sink may receive only the listed redacted value and permitted metadata. These vectors cover the current transcript scrubber's email, phone, and payment-card markers; they do not claim coverage for names, addresses, free-form secrets, or every identifier format.

