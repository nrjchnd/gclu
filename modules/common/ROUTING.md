# Shared route identity contract

This contract applies before graph bytes are selected or loaded by the Python and native resolvers. The resolver receives a `trusted_identity` from the authenticated deployment or ingress adapter. Request supplied headers, URL parameters, database rows, and flat file keys do not establish tenant identity.

## Trusted identity and selection

The authoritative identity is the tuple `(tenant_id, did, graph_id, environment, revision, package_digest)`. `tenant_id` comes only from authenticated deployment context. DID, graph, environment, revision, and digest are constraints on that identity; a mismatch is an error. Never switch tenant or fall through to another route after a mismatch. A deployment may omit optional constraints only when the caller explicitly does not pin them; omitted and empty values are distinct.

Collect all records matching the trusted DID or the trusted tenant key, including both sets when present. Validate **every** applicable record against trusted identity before applying precedence. Reject the whole lookup on any conflict. Among consistent records prefer the exact DID, then the tenant key. Reject ambiguous matches at the selected priority. Empty strings, whitespace-only keys, nulls and missing values never match a route. A trusted tenant is mandatory. Never use a global default to resolve missing identity or a failed lookup.

The selected package metadata must agree with every supplied trusted identity constraint before graph loading. Graph bytes must later be checked against the separately trusted package digest and release manifest (D06). A source result that lacks required metadata or disagrees on tenant, DID, graph, environment, revision, or digest is rejected.

## Header handling

The default metadata allowlist consists of `X-Request-ID` and `X-Trace-ID` only. Compare names case-insensitively, reject control characters and duplicate names, and serialize the accepted names with canonical casing. Caller-supplied authorization credentials must never become credentials for a resolver request.

Headers are metadata and template inputs only. `X-GCLU-Tenant`, `X-GCLU-Graph`, `X-GCLU-Revision`, `X-GCLU-Environment`, and `X-GCLU-Package-Digest` supplied by a caller are untrusted and cannot override or create trusted identity. An ingress adapter may strip caller copies and inject canonical values after authentication; only those adapter-produced values may be forwarded as context, and the trusted identity object remains the source of authority. Forward only an explicit adapter allowlist; do not forward arbitrary headers or use header values as route keys. Missing, duplicate, malformed, or conflicting identity headers must not trigger another tenant or route.

## Source parity

The same selection and validation rules apply to flat-file configuration, SQLite/DB lookup, and HTTP lookup. The backend may encode a route differently, but it must produce one candidate plus its identity metadata. No source may silently fall back to another source or to `default` after a mismatch, empty key, missing record, or invalid response. HTTP must receive only allowlisted headers and return a bounded, validated candidate. File, DB, and HTTP outcomes for equivalent records must match the vectors in `conformance/fixtures/routing/identity.json`.

