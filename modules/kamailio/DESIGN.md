# Kamailio Module (`modules/kamailio/`)

## 1. Integration Type
SIP signalling, load balancing, and policy enforcement integration using Kamailio (`http_async_client` / `evapi` / native C module wrapper around `libgclu_core` metadata).

## 2. Signalling & Routing Role
- **Tenant Resolution**: Maps incoming DID, SIP trunk, or authenticated JWT/digest identity to `(tenant_id, graph_id, revision)` using `htable` / `sqlops` / `redis`.
- **Load Balancing**: Routes calls via `dispatcher` to healthy GCLU-enabled media servers (Asterisk, FreeSWITCH, LiveKit SIP bridge, or Janus).
- **RTP & Policy**: Coordinates with `rtpengine` for media anchoring and enforces rate limits (`pike` / `ratelimit`) per tenant.

## 3. Independent Test Harness
- **SIPp + Kamailio Test**: Isolated Docker test running Kamailio + `sipp` verifying `X-GCLU-*` header enrichment, `dispatcher` failover, and tenant isolation across the example graphs.
