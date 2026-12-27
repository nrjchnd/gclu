# GCLU production readiness review and delivery plan

[Implementation tracker and agent dispatch instructions](./production-readiness-tracker.md) · [Detailed contracts and gates](#implementation-contracts-and-release-gates)

Reviewed revision `fa7f39a` against [specification 0.3](../SPECIFICATION.md). The findings below describe that baseline. Implementation is underway in the shared working tree. The [tracker](./production-readiness-tracker.md) is authoritative for current task state, independent review, test evidence and remaining gaps.

**Hold production deployment.** The interpreter can replay the example calls, recover from missed input and pin revisions. The current integrations can tell a caller that a reservation succeeded without a backend confirmation. Start by making that outcome impossible and by proving which runtime each test exercises.

Implementation checkpoint: isolated Debug and Release builds, ABI and packaging checks, deterministic matching, bounded JSON parsing, guard evaluation and trusted Python routing now have regression coverage. FreeSWITCH and LiveKit are being changed to require explicit action dispatch and route missing dispatch through failure handling. These adapter hooks do not establish production backend integration, durable operation tracking or real host/media qualification. Confirmation, lifecycle, compiler graph analysis and the remaining tracker work must pass their full acceptance gates before release.

## Recommended first release

Use one Asterisk deployment, the deterministic core and preverified packages. Start with a read-only order lookup using synthetic records, then pilot with authorized users. Add booking writes only after the action and confirmation gates pass. Asterisk is a proposed starting point because it already has channel hooks and two adapter paths. Keep prediction off and the compiler offline for the first pilot. Qualify each additional host separately. These are planning assumptions pending deployment and volume requirements.

## Evidence and limits

| Check | Observed result | What it establishes |
|---|---|---|
| Fresh WSL build with GCC/G++ and C++17, assertions enabled | 4 core tests and 7/7 core conformance cases passed | Example conversations, retry/escalation, pinning, rollback and selected rejection paths work. CMake was unavailable, so this used direct compilation. |
| Native adapter test executables | Asterisk, FreeSWITCH, Janus and UniMRCP passed | Local hooks and simulated events work. Two linker warnings flagged executable stacks in the Asterisk and FreeSWITCH test builds. No live host or media path was exercised. |
| Windows Python 3.11 with compiler/src and jepa/src on PYTHONPATH | 9 passed, 1 failed | The existing DLL lacks `gclu_engine_load_graph_memory`. The LiveKit test passed when invoked against a fresh Linux library. A clean Windows build remains unverified. |
| Compiler | Both example graphs passed static verification with cycle warnings. An offline wheel build succeeded but omitted the graph schema. | Source-tree verification works. The installed package lacks the default schema resource. No paid providers or recordings were used. |
| Standalone [prediction evaluation](../jepa/tests/test_jepa_e2e.py) on fresh Linux core | 9/10 matched, 2 predictions accepted. Timeout and unavailable checks passed. A delayed response raised BrokenPipeError in the server. | Small functional smoke test. Neither population accuracy nor worst-case elapsed time is established. |

No production traffic, provider accounts, real SIP/WebRTC sessions, backend transactions or deployment infrastructure were tested. Scope covers the tracked compiler, runtime, adapters, test and benchmark code. Local ignored website and roadmap files are outside the release baseline.

### Reproducible conversation failures

Start a new session per row with [restaurant-booking](../modules/examples/restaurant-booking.gclu.json), prediction disabled, and submit each item as speech. Observed on the existing Windows DLL. The corresponding logic is also present in [engine.cpp](../modules/core/src/engine.cpp) in `edge_matches`, `try_extract_entity` and `gclu_session_step`. Repeat on fresh builds before fixing.

| Inputs in order | Observed | Required regression assertion |
|---|---|---|
| comfortable | Enters party-size collection because “table” matches inside the word | Stay at greeting or recover. Preserve “book a table” as a positive control. |
| book → eight → 99 | Asks to confirm a table at 99 | Reject invalid hours and minutes. Stay in time collection. Test noon, midnight and valid locale-specific times. |
| book → eight → eight → change → not sure | Asks to confirm the old time of 8 again | Require a newly captured time after a correction. Preserve party size and allow a subsequent valid replacement. |

## Delivery sequence

P0 blocks exposure to real callers. P1 blocks general availability for the selected deployment. P2 applies before enabling the corresponding optional feature. Owners are proposed by role. Start A and B together, use A to enforce the remaining gates, then integrate C and D before the pilot. Profile in parallel, but merge performance changes only against the corrected behavior.

### A · P0 · Make release tests trustworthy — build and QA

- **A1.** In [CI](../.github/workflows/conformance.yml), use fresh container builds and pass the exact library path to every suite. Check required exports before running tests. Run all Python and native suites. Convert the standalone JEPA evaluation into a collected test and remove machine-specific temporary paths. Keep test checks active in Release. [Core tests](../modules/core/tests/test_core.cpp) put calls inside assertions that disappear under NDEBUG. Replace side-effecting assertions in the LiveKit worker with explicit error handling and cleanup. Keep Windows cross-build evidence separate from execution.
- **A2.** [The runner](../conformance/runner.py) uses `--runtime` only in printed output. Dispatch to the selected adapter or reject it explicitly. Record runtime, library version, graph digest, fixture IDs and counts in reports. Fail empty runs and unrecognized case types. Prove an adapter-only failure fails its own job while core remains green.
- **A3.** Bundle the schema as package data and use package resources in [graph_ir.py](../compiler/src/gclu_compiler/models/graph_ir.py). Install the wheel outside the checkout, verify both examples, reject an invalid graph and load the resulting package in a fresh core. Run this alongside editable-install tests.

**Exit** requires passing clean installs and debug/release runs, including a deliberate failing assertion check and a missing-export check that fail CI as expected.

### B · P0 · Enforce conversation rules — runtime and compiler

- **B1.** Add the three regression rows above to conformance. Match whole tokens or phrases, validate typed entities, distinguish fresh captures from retained values and clear dependent confirmations when values change. Resolve all valid matches at the best priority. Equal-priority conflicts must trigger clarification or recovery independent of edge order. Today the core stops at the first match and [verification](../compiler/src/gclu_compiler/stages/s5_verify.py) checks only duplicate exact and DTMF strings.
- **B2.** Define one transition validator for deterministic matches, prediction, subgraph returns and action completions. Unknown guard atoms currently default to true, subgraph returns check only the first guard, and the core reads `requires_confirmation` and `required_entities` without enforcing them. Reject unsupported guards at compile/load time. Require all guards, typed inputs and explicit confirmation bound to current values before dispatch. Reject stale, duplicate and unsolicited results.
- **B3.** Validate subgraph references and recursion, cap stack depth and automatic transitions per turn, and route exhaustion to safe recovery. Replace exhaustive `nx.simple_cycles` enumeration with strongly connected component analysis and bounded diagnostics. Check implicit recovery, transfer and return paths. Keep errors within the C ABI and return documented status codes.

**Exit** requires identical results across supported builds, no action for ambiguous, incomplete or unconfirmed input, and bounded completion of cyclic graph tests. Include denied second guards, corrections, repeated events and invalid action payloads.

### C · P0 · Deliver one real call path — integrations and backend

- **C1.** [Asterisk](../modules/asterisk/src/app_gclu.c) and Stasis pass an action ID and empty JSON to an HTTP hook. The [default dispatcher](../modules/asterisk/src/http_action.c) returns success for non-HTTP URLs including HTTPS, reads once and ignores status. [FreeSWITCH](../modules/freeswitch/src/mod_gclu.c), its ESL path and [LiveKit](../modules/livekit/src/livekit_gclu_worker.py) synthesize success. Isolate mocks in tests. Expose a resolved action contract with method, destination, validated entity payload, deadline and operation ID. Missing dispatchers must take an explicit failure path.
- **C2.** Use a maintained HTTPS client with endpoint policy, bounded response sizes, full response handling and end-to-end deadlines. Validate status and business response before announcing success. Persist idempotency keys across retries and reconcile uncertain writes. Test rejection, slow responses, partial bodies, duplicate delivery, hangup and backend success followed by a lost reply.
- **C3.** [Asterisk CMake](../modules/asterisk/CMakeLists.txt) builds a static adapter. [Compose](../modules/asterisk/docker-compose.demo.yml) runs CTest and a file server. Add host SDK module targets, registration, real prompt/input handling, transfer and cleanup. Run scripted SIP calls through a pinned Asterisk image and a recording test API that checks requests. Require caller authorization before disclosing order details.

**Exit** requires call traces correlated with backend records, exactly one effect per confirmed operation, zero false success prompts and verified transfer or recovery on failure. Test DTMF and speech separately. Do not advertise unqualified platforms as deployable.

### D · P0 · Control package promotion and routing — platform

- Bind resolved packages to trusted tenant and graph identity. [SQLite routing](../modules/common/gclu_config_resolver.py) accepts DID or tenant, and LiveKit starts with identifiers from the returned graph. Define conflict handling and reject mismatches. Test conflicting routes, empty identifiers and identical graph IDs in different tenants across resolver implementations.
- Require a trusted digest manifest at deployment. [Loading](../modules/core/src/engine.cpp) currently replaces the revision mapping and immediately activates it. Separate staging from promotion, reject changed bytes under an existing revision, bound retained revisions and preserve pinned sessions. Test failed activation, rollback, concurrent calls and memory after repeated reloads.
- Keep compiler access private. Before exposing it, enforce authentication, tenant authorization, request and job limits, redaction before provider calls, retention controls and audit records without caller text. Verify with synthetic sensitive data and a recording provider double.

**Exit** requires zero mismatched routes, unchanged active state after rejected deployments and a rehearsed rollback with calls in progress.

### E · P1 · Close compiler workflow gaps — compiler

- Align [CLI](../compiler/src/gclu_compiler/cli.py), [API](../compiler/src/gclu_compiler/api.py) and [guide](how-to-compile-graphs.md). CLI scans only TXT transcripts. The audio helper labels every segment as caller. Explicitly reject unsupported formats or wire in JSON/JSONL, audio and speaker attribution. Report file counts and fail on unintentionally empty input.
- Document the current API as graph normalization and verification or implement source compilation as a separate job. It requires an existing graph and discards decomposition output. Validate generated identity and actions against the requested manifest. Gate promotion on simulation through the actual runtime and archive the report with the package.

**Exit** requires a repeatable offline fixture from source through package, simulation and activation, plus an isolated contract test for every provider adapter. Update README capability claims alongside each release.

### F · P1 · Optimize measured costs — runtime and performance

One WSL run of [bench_core.cpp](../benchmarks/src/bench_core.cpp) with G++ -O2 measured the following microseconds per synthetic “next” turn.

| Nodes | p50 | p95 | p99 |
|---:|---:|---:|---:|
| 10 | 0.11 | 0.13 | 0.15 |
| 100 | 0.20 | 0.28 | 0.37 |
| 1,000 | 0.87 | 1.69 | 1.84 |

The eight-thread run completed 10,000 short session sequences at about 430,000 per second. It does not establish simultaneous live-call capacity. The benchmark ignores return codes, holds sessions in batches and measures Linux peak RSS deltas. Treat these numbers as provisional.

1. Assert correct outputs and count errors before timing. Separate startup, graph load, exact, miss, entity, recovery, action and prediction paths. Use fixed hardware, warmups and at least five repetitions. Record p50/p95/p99, CPU, live sessions and current/peak memory.
2. Index outgoing edges by source at load time, preserving priority and ambiguity semantics. Normalize input once per turn and literals once per graph. Replace the 13 regex constructions per spoken-number normalization with a tested token map. Profile entity-map copies before introducing an overlay.
3. Reuse engines and verified revisions across rooms where isolation allows. LiveKit currently loads and serializes a graph per invocation. Measure cold-start and steady-state separately.
4. Proposed merge gate is identical golden outcomes, demonstrable improvement on the targeted workload and no greater than 10% median-of-runs p99 regression elsewhere. Calibrate against runner noise. Establish live-call targets using expected peak, audio mix and backend latency before committing to capacity.

### G · P2 · Qualify prediction and additional hosts — ML and integrations

The active [predictor](../jepa/src/gclu_jepa/predictor.py) uses token embeddings and indexes by graph ID. The core sends HTTP JSON, uses per-socket timeouts and can take a predicted edge without fresh entity extraction. The ONNX wrapper and proto alone do not establish a deployed model or gRPC service.

- Key indexes by tenant, graph, revision and model. Validate candidate constraints through B2. Apply one monotonic deadline including connection, reads and validation. Discard late results and handle client disconnects quietly. Test delayed, unavailable and mismatched responses with elapsed-time assertions against the configured 50 ms budget and documented scheduler tolerance.
- Compare deterministic and assisted outcomes on held-out multi-turn calls, including ambiguous speech, noise and unrelated requests. Report false actions, false acceptance, recovery and coverage by tenant. Require zero unconfirmed writes and agreed quality thresholds before enabling prediction behind a kill switch.
- Run real host lifecycle, signaling/media where applicable, disconnect and parity tests for each additional integration. Distinguish SIP routing tests from interpreter tests. Publish only the tested host/version matrix.

## Rollout and rollback

1. **Before pilot**, archive A–D evidence, approve the graph and backend contract, and assign an on-call owner. Instrument per-revision outcomes, action attempts/results, recovery, transfer failures, turn latency, active sessions and memory. Use opaque correlation IDs. Rehearse fallback to the prior IVR.
2. **Staging**, run a proposed 24-hour soak at expected peak with bursts to twice peak, revision changes and backend outages. Require no crashes, no unexplained sustained memory growth, no lost sessions during promotion and agreed latency and error budgets. Record hardware, workload and confidence limits.
3. **Canary**, start with internal read-only calls. After E and F pass for the release scope, expand eligible traffic in proposed steps of 1%, 10%, 50% and 100%. Review a representative peak period and successful backend reconciliation at each step. Qualify writes separately.
4. **Stop immediately** on wrong-tenant data, false confirmation or duplicate effects. Pause expansion on latency, recovery or error budget breaches. Disable writes and prediction, divert new calls to the last known good route, safely transfer affected sessions, reconcile pending operations and preserve redacted evidence before resuming.

## Implementation contracts and release gates

Use the [agent tracker](./production-readiness-tracker.md) as the execution queue. The earlier A–G summaries describe findings. The two-digit IDs below are the work orders. T expands Asterisk, W isolates write authorization, S/O/K/J/L/U expand the other six modules, R covers pilot operations and H covers platform qualification and release. An enabled feature inherits its dependencies even if it appears later in this document.

### Scope decisions

| Decision | Evidence required before approval |
|---|---|
| Internal read-only pilot | Complete the Pilot rows except portability-only A18, plus H01–H02 and all prerequisites. R09 is a synthetic rehearsal. An authorized operator decides whether real callers may enter. |
| General availability for Asterisk | Pilot plus E, F, H01–H02 and H09–H17. Repeat conformance and soak after any relevant binary, graph, dependency or configuration change. |
| Writes | W01–W06 per operation and backend, plus the relevant platform gate. Keep the write switch off until reviewed. |
| Prediction | G01–G08 and G11–G12 plus G09 for ONNX, G10 for gRPC and G13 for either optional path in the enabled configuration. No weights or remote services are assumed. |
| Additional hosts | FreeSWITCH S + H03, OpenSIPS O + H04, Kamailio K + H05, Janus J + H06, LiveKit L + H07, UniMRCP U + H08. S08 includes U for the advertised MRCP path. Apply H09 and the operational rehearsals to each enabled platform. |
| Windows and external services | A18 is a portability check only. Native Windows execution and external provider interoperability remain unverified by local Docker fixtures. Keep these claims out of the release matrix until separately approved evidence exists. |

Full project completion requires every row, including deferred hosts. Record a disabled capability as deferred with an owner and reason. It may be outside a particular release, but cannot be marked done. The complete plan targets the tracked GCLU product and its deployment artifacts. The ignored website and local roadmap are outside the software release.

### Test environment and evidence policy

Run **all tests through WSL in throwaway Linux Docker containers**, including document lint, build probes, unit tests, integration tests, performance and soak work. Never use host Python, a host compiler or an old repository build for a test. Historical measurements above predate this policy. Use the same container recipes in automation. If a required environment is unavailable, leave its gate blocked. Production promotion is a separate human decision.

- Inventory free space and local images first. Prefer a cached image at a recorded digest. Avoid new layers, repository copies, persistent volumes and caches. For routine tests use a read-only checkout, a bounded tmpfs for builds and scratch, a read-only root filesystem and automatic container removal. Exclude old build trees from discovery. Keep generated data and dependencies off the host.
- Set a per-run byte budget and minimum free-space floor before starting. Default to one resource-heavy job at a time. Stop on unexpected growth. Reuse one short-lived fixture topology per integration run. Only local synthetic peers belong on an internal Docker network. No production endpoints, live credentials, customer data or published public ports.
- Give each run an exclusive project name and resource label. Install cleanup before setup. On success, failure, cancellation or timeout, remove only that run's containers, volumes, networks and newly created temporary images. Recheck inventory and disk use. Never use global prune or remove pre-existing images. Keep only a small redacted result summary and the reviewed source changes.
- Record commit, task ID, toolchain and image IDs, configuration, fixture or graph digest, observed versus expected result, elapsed time, resource peak, exit status and cleanup verification. CI evidence references must survive container deletion. A failed cleanup blocks handoff.

### Acceptance by work package

Each range links to its corresponding tracker section. Tests include failure behavior, teardown and repeatability. Changes to shared contracts require compatibility vectors before consumers adopt them.

#### A contract

**Reproducible builds and conformance**

[A01–A18](./production-readiness-tracker.md#a-tasks) · Pilot

An adapter report is valid only if the selected adapter executed. Distinguish contract fixtures, simulated event tests and host calls in every result. The runner must identify the loaded binary, fail on skips in a required suite and publish sanitized counts on failure. Use a versioned export list for FFI consumers. Exercise Release with optimization enabled. A cross-build can check Windows symbols, but native Windows behavior stays unqualified under the Linux-only test policy.

#### B contract

**Conversation semantics and bounded execution**

[B01–B21](./production-readiness-tracker.md#b-tasks) · Pilot

Adopt one sequence for every path. Normalize once, collect candidates, extract into an isolated overlay, validate all guards and typed values, resolve priority, then commit exactly once. A tie between distinct valid outcomes must never depend on file order. Unknown syntax fails at verification and load. A correction invalidates dependent consent. Confirmation comes from a fresh explicit input, never a prediction. Bound both graph structure and time spent in automatic transitions. Keep the C ABI stable by versioning extensions.

#### C contract

**Action execution and reconciliation**

[C01–C14](./production-readiness-tracker.md#c-tasks) · Pilot

Resolve an action from the pinned graph and tenant policy. Bind operation ID, call correlation, revision, normalized inputs, authority, deadline and allowed result schema before dispatch. Distinguish validation failure, denied, pending, confirmed, rejected and unknown outcome. Only confirmed business success can select success text. Retry transient failures within one deadline only with supported idempotency. A lost reply to a write requires reconciliation. The pilot must deny writes at dispatch even if a graph requests them.

#### W contract

**Booking and other write operations**

[W01–W06](./production-readiness-tracker.md#w-tasks) · Writes

Qualify each side effect independently. A durable operation ledger must survive process loss, backend deduplication must be demonstrated, and ambiguous outcomes must be assigned to an operator. An unavailable ledger disables writes. Keep the read-only route usable during reconciliation.

#### D contract

**Tenant isolation, retrieval and promotion**

[D01–D18](./production-readiness-tracker.md#d-tasks) · Pilot

Derive tenant from authenticated deployment context. Cross-check DID, graph, environment, revision and package digest before session creation. A mismatch is an error, never a reason to try another tenant. Verify bytes against a separately trusted manifest before staging. Promote atomically per tenant and graph. Existing sessions retain a reference to their original revision. Cache only verified packages and document expiry, permitted offline use and rollback.

#### E contract

**Compiler, inputs and distribution**

[E01–E22](./production-readiness-tracker.md#e-tasks) · GA

The source compiler and the graph normalization API need distinct documented contracts. Record accepted, rejected and skipped input counts. Bind every generated result to requested identity and approved actions. Keep provider credentials out of prompts and artifacts. Freeze inputs and model metadata for replay with recorded synthetic responses. Deterministic packaging applies to the same verified IR. Release only after simulation through the exact runtime and artifact digest.

#### F contract

**Performance and capacity**

[F01–F10](./production-readiness-tracker.md#f-tasks) · GA

Measure a correct baseline first. Pin CPU and memory budgets, build type, compiler, image, graph digest, warm-up, repetition count and input distribution. Compare the same fixtures before and after each change. Report per-path p50, p95, p99, errors, CPU time, peak and steady resident memory and concurrent sessions. A speedup with wrong outputs fails. Retain a rejected optimization as a measured decision, without shipping it.

#### G contract

**Predictive fallback**

[G01–G13](./production-readiness-tracker.md#g-tasks) · Prediction

Keep prediction disabled by default. The current lexical baseline, optional ONNX path and gRPC transport require separate evidence. Bind each request to tenant, graph, revision, model, node and allowed candidates. Admit only safe unresolved speech with enough remaining budget. A prediction cannot generate consent, actions or missing entity values. Timeout, ambiguity, invalid response or stale context must enter deterministic recovery. Compare the same held-out utterances with prediction disabled and enabled.

#### T contract

**Asterisk**

[T01–T09](./production-readiness-tracker.md#t-tasks) · Pilot

Build and load real resource and application modules against a pinned host SDK. Keep dialplan and Stasis evidence separate. Resolve the exact revision before any prompt. Correlate channel events with one core session and one pending operation. Test with local synthetic media, SIPp and an isolated recording backend. The existing Compose CTest path remains a harness until this evidence exists.

#### S contract

**FreeSWITCH**

[S01–S08](./production-readiness-tracker.md#s-tasks) · FreeSWITCH

The native application and ESL integration are separate entry points. Both require real UUID-scoped state, bounded command and event handling, and verified transfer completion. A transfer outcome must initiate a host operation. Validate against a pinned FreeSWITCH instance and local media peer.

#### O contract

**OpenSIPS**

[O01–O06](./production-readiness-tracker.md#o-tasks) · OpenSIPS

Treat this module as signaling and admission control. Replace demo routing with trusted trunk and DID mapping. Strip external routing headers, emit verified metadata to approved media nodes and release capacity exactly once on every dialog exit. Compare signaling outcomes with a routing oracle instead of synthesizing conversation turns.

#### K contract

**Kamailio**

[K01–K06](./production-readiness-tracker.md#k-tasks) · Kamailio

Replace the in-memory dispatcher demonstration with a host-tested policy. Resolve identity once, bind a permitted media pool and keep an established dialog on its pinned route. Verify health changes, RTP relay teardown and safe behavior when telemetry is unavailable.

#### J contract

**Janus Gateway**

[J01–J06](./production-readiness-tracker.md#j-tasks) · Janus

The current entry points handle session start and DataChannel input. Qualify a real plugin lifecycle, authenticated control channel, media processing and asynchronous cleanup. The media thread must never wait for an external action. Require evidence for both data and audio before advertising both.

#### L contract

**LiveKit**

[L01–L06](./production-readiness-tracker.md#l-tasks) · LiveKit

A list of synthetic turns exercises FFI but cannot demonstrate a room worker. Require an authenticated worker with independent participant state and deterministic cleanup. Cache verified engines only at the appropriate tenant and revision scope. Keep asynchronous media tasks separate from blocking FFI and action work.

#### U contract

**UniMRCP**

[U01–U06](./production-readiness-tracker.md#u-tasks) · UniMRCP

Replace fixed confirm-only SRGS and literal input substring extraction with state-specific grammars and bounded NLSML parsing. Associate channel and request IDs with the current node. Speech recognition reports input to the controlling application, which remains the sole action owner.

#### R contract

**Operations, release and rollback**

[R01–R09](./production-readiness-tracker.md#r-tasks) · Pilot

Operate the pilot with synthetic data first. Declared limits include accepted calls, call duration, processing latency, downstream latency, error and recovery rates, transfer success and resource ceilings. No unfilled budget may pass a release review. Emit low-cardinality metrics and sanitized traces. A release record binds graph and image digests to the test matrix, owner, approval, rollback target and outstanding restrictions. Operators retain control of production changes.

#### H contract

**Cross-platform proof and general availability**

[H01–H17](./production-readiness-tracker.md#h-tasks) · GA

Publish the release matrix per platform version and feature. Run core vectors only where the host owns conversation state. For SIP proxies check signaling against expected tenant, revision, destination, admission and cleanup. For speech resources compare grammar and completion events. Evidence must include actual host identity, lifecycle counts and failure behavior. Upstream feature completion alone never qualifies an adapter.

### Release decision record

Each candidate must record the release owner, approved tenant and environment, host and SDK versions, graph and image digests, compiler version, action policy, enabled transports, limits, evidence links, unresolved risks and rollback destination. For every measured threshold record a numeric target, measurement window, minimum sample size, observed value and owner. Include these decisions in the deployment runbook.

| Signal | Decision rule | Immediate response |
|---|---|---|
| Cross-tenant lookup, disclosure, fabricated success, unauthorized or repeated effect | Zero allowed on any route | Stop expansion, disable affected actions, divert new calls, reconcile and open incident |
| Core or host crash, session loss during promotion, unbounded memory or storage growth | Zero allowed during rehearsals | Stop run, clean resources, isolate revision and rerun affected gates |
| Error, recovery, transfer, latency and saturation | Compare each route with owner-approved budgets at representative peak | Pause expansion on breach, investigate and roll back if unresolved |
| Missing evidence, missing owner, failed cleanup, unavailable rollback | Hold | Restore the missing control before a new decision |

For the proposed staged rollout, identify the eligible cohort and baseline before each step. Record start and stop times, operator, sample size, peak window, backend reconciliation, transfer completion and stop decision. Advance only after approval. Never execute live traffic changes as an agent test.
