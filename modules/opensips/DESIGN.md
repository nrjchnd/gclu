# OpenSIPS Module (`modules/opensips/`)

## 1. Integration Type
SIP routing, tenant identification, and admission-control integration (`gclu` OpenSIPS module or script + `rest_client` / `event_route` + `libgclu_core` policy lookup).

## 2. Signalling & Routing Role
- **Tenant & Graph Selection**: Inspects SIP `INVITE` (`R-URI`, `To`, `P-Asserted-Identity`, trunk group) to resolve `(tenant_id, graph_id, graph_revision)` before media server dispatch.
- **Header Injection**: Appends `X-GCLU-Tenant`, `X-GCLU-Graph`, and `X-GCLU-Revision` headers when routing via `dispatcher` / `drouting` to Asterisk, FreeSWITCH, or Janus media nodes.
- **Admission Control**: Enforces per-tenant concurrent session limits and pins active dialogs (`dialog` module) to consistent media backends.

## 3. Independent Test Harness
- **SIPp Routing Test**: OpenSIPS container with `opensips.cfg` + `sipp` UAC/UAS verifying tenant header injection, revision pinning, and failover routing for `demo-bistro` (`restaurant-booking`) and `demo-retail` (`order-status-ivr`).
