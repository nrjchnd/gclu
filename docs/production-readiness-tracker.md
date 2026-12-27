# Production readiness implementation tracker

[Detailed plan and findings](./production-readiness.md) · [Release scope and evidence policy](./production-readiness.md#implementation-contracts-and-release-gates)

**Implementation in progress** — 195 tasks across 17 work packages. The queue below records reviewed state. See the coordinator log for assignments and verification evidence.

## Coordinator launch instruction

Checkpoint `gclu-test-20261227T151641Z-3335-2874` passed all seven native CTest checks in Debug and Release, the deliberate failure probe, ABI checks, wheel/editable installation, all 12 conformance cases and 130 Python tests. Two confirmation test assumptions failed and are under correction. A10 now checks typed expectations including action completions and positive controls for negative loading tests. B17 exact parser boundaries passed in both native modes. C11 and C12 passed missing/failed dispatcher regressions, including real-core LiveKit failure routing. B12 remains Review pending corrected bypass fixtures and complete entity-generation binding. Every owned container was removed, with a shared workspace free-space delta of −1,953,792 bytes. The earlier `151347-26703` run caught a FreeSWITCH failure-path bug and also cleaned up.

Verification batch `gclu-test-20261227T150914Z-632-10898` passed native Debug/Release checks, packaging, ABI and all 12 conformance cases. Python passed 105 tests and caught a missing date-format enforcement dependency in the action contract. Added the validator dependency and UTC syntax constraint. Follow-up `151010-11157` passed all three action contract tests and a Release parser test with always-on checks, including safe integer conversion. Both runs removed every owned container. B11 centralizes guard checks but still needs a complete four-path regression matrix. B17 bounds parsing and validates UTF-8, duplicates and surrogates, with exhaustive boundary acceptance tests still pending. Neither is marked Done. B14/B15 still need complete implicit-return and recovery modeling.

Latest verification checkpoint uses run `gclu-test-20261227T150535Z-606-9424`. Debug and Release native checks, ABI, wheel and editable installation, and all 12 conformance cases passed. The Python run passed 92 cases and found one signature-compatibility assertion. Making runtime selection keyword-only preserved the existing positional default. The targeted follow-up `150615-6257` passed all 8 runner contract and selection tests. Both runs confirmed zero remaining owned containers. B14/B15 remain incomplete because implicit return and recovery modeling still needs work. New loader tests passed in the broader run. Implementation continues from this checkpoint.

> Act as the GCLU readiness coordinator. Read the plan and this tracker. Instantiate one small worker agent per ready row, named for its task ID and role, with the worker instruction below. Start with A01, B01 and D01 if three slots are available. Next prioritize A02, B02 and D14. Use fewer workers if space is tight. Give each worker only its assigned row, relevant plan section, dependency outputs, exact file ownership and test policy. Keep dispatching ready tasks in the selected scope. Assign an independent reviewer to each completed batch. Update this tracker after each reviewed handoff. Do not deploy, connect to production or change traffic. Stop when the requested scope is complete or all remaining work is blocked. Report evidence, blockers, cleanup and next ready IDs.

### Agent instances and scheduling

| Instance | Initial assignment | Write boundary |
|---|---|---|
| coordinator | Maintain the queue and integration order | Tracker, assignment log and conflict resolution |
| A01-infra | Inventory cached tooling and propose limits | Test environment definition |
| B01-fixtures | Encode the three reproduced failures | New booking fixture files only |
| D01-route | Specify authoritative routing and conflicts | Routing contract and separate route vectors |
| reviewer-{batch} | Reproduce checks independently and compare against plan | Read-only review, report to coordinator |

Each subsequent row declares an instance as `{ID}-{role}`. The role maps to a default location below. Agents are temporary. Release a worker at handoff and reuse the slot. The coordinator alone edits shared status. Keep one authoritative task state here. Historical checklists in the review are scope summaries.

1. Resolve every dependency ID to a reviewed Done row. A dash means no code prerequisite. All tests additionally require A02 or the equivalent disposable command below for bootstrapping. A test fixture can be accepted with a documented expected failure on the unfixed baseline and a positive control. The dependent fix must turn the regression green.
2. Select ready rows with disjoint write sets. Reserve exact files before spawning. Shared headers, the engine translation unit, runner, workflows, schemas, test manifests and documentation each have one writer at a time. Split independent helpers and test files first. Reserve integration of shared files for a single follow-up writer. Never overwrite another worker's changes.
3. Prefer one behavior, one focused test group and a reviewable patch per worker. If a task cannot fit one small context, add child IDs such as B10.1 and B10.2 with explicit dependencies and ownership. The parent stays open until every child and the integrated acceptance check pass.
4. Allow up to three small agents initially, subject to available slots and disk budget. A single coordinator-issued test lease serializes builds, host stacks and soak jobs. Other workers may read, design or edit disjoint files. Check free space before granting the next lease. A coordinator integrating code reruns affected suites on the combined tree.
5. Use Open → Active → Review → Done. Blocked requires an owner, exact cause and next action. Deferred requires release scope and review date. Reopen dependent tasks if a contract changes. A role identifies a proposed agent, never evidence of completion.
6. A release requires the full dependency closure and every row in its gate, including independent rows. H03–H08 follow their respective hosts. A18 covers cross-build qualification only. G09, G10 and G13 follow enabled optional features. The [scope table](./production-readiness.md#scope-decisions) controls release selection. All rows remain in scope for full project completion.

### Worker instruction

> You are {ID}-{role}. Implement only {change} within {reserved files}. Read {plan section} and the reviewed outputs of {dependencies}. Add or update focused positive, negative and cleanup tests. Preserve unrelated work and public contracts. Ask the coordinator to split or reassign conflicting files. Use WSL and disposable Docker for every test, including document checks. No host tests, persistent test data, global prune or external services. Request the test lease before building. Demonstrate {acceptance}. Return ID, files, evidence, limitations, resources removed and any follow-up. Do not edit the tracker, deploy, publish, or declare your own work Done.

### Test lease and cleanup

Run from WSL at the repository root. Use a cached image after confirming its identity and available space. This example is a basic read-only documentation smoke check. Substitute the assigned suite and pinned image for each task. Use a unique run ID for each attempt.

```bash
set -eu
run="gclu-doc-$$"
df -h .
docker image inspect python:3.11-slim --format '{{.Id}}'
docker run --rm --pull=never --name "$run" --label "gclu.run=$run" \
  --network none --read-only --tmpfs /tmp:rw,size=32m \
  --mount "type=bind,src=$PWD,dst=/src,readonly" -w /src \
  python:3.11-slim python -B -c 'from pathlib import Path; assert all(Path("docs", f).is_file() for f in ("production-readiness.md", "production-readiness-tracker.md"))'
docker ps -a --filter "label=gclu.run=$run"
df -h .
```

- Keep build directories, temporary package installs and caches on bounded scratch. No volume for ordinary tests. For service stacks use private isolated networking, uniquely scoped Compose projects and disposable volumes only when needed. Disable automatic pulls and unbounded logs. Avoid copying the entire checkout into an image.
- Before starting a stack, register an exit and interrupt trap to run `docker compose -p "$run" -f "$file" down --volumes --remove-orphans` for that new, exclusively owned project. Do not attach shared volumes. Track any separately created images by ID and remove only run-created ones after teardown. Verify containers, networks, volumes and disk delta even after a failed command. Never delete pre-existing images, caches, files or other projects.
- If storage or a required image is unavailable, report Blocked. Do not silently substitute a host test. Keep only a compact redacted summary or CI evidence link. Before Done, the reviewer verifies the exact acceptance outcome and cleanup on the integrated candidate.

### Coordinator log

Add one row per assignment and update at handoff. Link evidence by task ID. Store only sanitized metadata.

| ID | Agent and reviewer | Reserved files | Dependency revisions | Run ID and image digest | Command, result and evidence | Cleanup and free-space delta | Blocker or next action |
|---|---|---|---|---|---|---|---|
| A01 | a01_infra / coordinator | scripts/test-environment.md and test-images.env | fa7f39a | 144808-31773, image pins in env | G++ 12.2, CMake 3.31.6 and pytest 8.4.2 verified | No containers, +36,864 bytes free | Stream temporary tools into offline test job |
| B01 | b01_fixtures / reviewer_first | booking fixtures and runner assertions | fa7f39a | booking-baseline, node 7c400d78 | 7 prior passes and 4 expected failures on fresh build | No remaining container | B04–B06 turn cases green |
| D01 | d01_route / reviewer_first | ROUTING.md and routing/identity.json | fa7f39a | Python 70328419 | JSON checked, precedence clarified after review | Auto-removed | Apply vectors in D02 and D04 |
| B02 | b02_contract / reviewer_first | SPECIFICATION §5.1 and semantics/guards.json | fa7f39a | Python 70328419 | Reviewed grammar and vectors, preserved symbolic operators | Auto-removed | B07 and B08 enforce |
| D14 | d14_privacy / reviewer_first | data-handling.md and privacy.json | fa7f39a | Python 70328419 | Checked synthetic sink and redaction expectations | Auto-removed | D15 enforcement pending |
| A02 | a02_runner / reviewer_second | scripts/test-container.sh | A01 | 144807, 144808, 144900, 145458 | Success, exit 23, interrupted sleep exit 143, combined suite | Zero containers | Use suite profile |
| A03 | coordinator / reviewer_second | scripts/check-core.sh | A02 | 145458 | Both examples load in Debug and Release from scratch | Clean | Extend to adapters |
| A04 | a04_abi / coordinator | C probe, ABI manifest, check-abi.py | A03 | 145458 | 13 exports and layout checks passed | Clean | Rerun call smoke |
| A06 | a06_native / reviewer_second | core CMake and tests | A03 | 145458 | Both modes pass forced failure and unit test | Clean | — |
| A07 | a07_harnesses | adapter tests, modules/CMakeLists.txt | A06 | In review | Release stack checks | Pending | — |
| A14 | a14_wheel / reviewer_second | compiler packaging, check-wheel.sh | A02 | 145458 | Isolated wheel loads bundled schema, rejects invalid input | Clean | — |
| A15 | coordinator | check-wheel.sh | A14, A05 pending | Partial | Editable and wheel check in progress | Pending | Recheck consolidated ABI |
| B03 | b03_entities / reviewer_second | schema, IR, entity tests | B02 | 145458 | Strict bounds and example round-trip pass | Clean | — |
| B04 | b04_match / reviewer_second | engine matching and booking fixtures | B01 B02 | 145458 | Both intent cases and enum boundaries pass | Clean | — |
| B05 | b05_entity, b05_tests / reviewer_second | typed extraction and limits tests | B03 | 145458 | Time and numeric boundaries pass on speech and keypad | Clean | — |
| B06 | b06_capture / reviewer_second | fresh state, example, IR, schema | B05 | 145458 | Corrected time and preserved party size pass | Clean | — |
| B07 | b07_guard / reviewer_second | compiler guard parser and tests | B02 | 145458 | Invalid syntax and references rejected by edge | Clean | — |
| B08 | b08_guard | native guard parser and tests | B07 | Pending | Native parity | Pending | — |
| B09 | b09_overlap | static overlap analysis | B02 | Pending | Rule conflicts | Pending | — |
| D02 | d02_pyroute / reviewer_second | Python resolver and identity tests | D01 | 145458 | Trusted template, SQLite and path conflict tests pass | Clean | HTTP transport deferred to D03 |
| A10 | coordinator / c12_worker | runner and runner-contract tests | A09 | 151641-2874 | Typed fixtures, post-action expectations, negative-case positive controls and 12-case provenance passed | Zero owned containers | Real adapter drivers remain A11/A12 |
| B12 | b12_confirm / coordinator | engine confirmation gate and confirmation tests | B11 partial, B03 | 151641-2874 | Direct exact consent, absent entities and mutation rejection implemented; two test assumptions need correction | Zero owned containers | Complete generation binding and bypass proof before Done |
| B17 | c11_fs / coordinator | JSON boundary tests | B17 parser implementation | 151641-2874 | Depth, decoded string, document size, number range and UTF-8 boundaries passed Debug/Release | Zero owned containers | ABI allocation containment remains B18 |
| C11 | c11_fs / coordinator | FreeSWITCH native/ESL adapters, additive headers and harness | C01 | 151641-2874 | Explicit dispatch, failure routing and unterminated callback buffers passed both build modes | Zero owned containers | Real host and backend lifecycle remain separate tasks |
| C12 | c12_worker / c11_fs, coordinator | LiveKit worker and tests | A08 C01 | 151641-2874 | Strict explicit callback result, serialization failure cleanup and actual-core no-dispatch escalation passed | Zero owned containers | Optimized rerun after confirmation fixture corrections |

Batch 145458 ran in `gclu-test-20261227T145458Z-640-14150` using [pinned images](../scripts/test-images.env) and `bash scripts/test-container.sh suite bash /src/scripts/check-core.sh` followed in-container by ABI, wheel and pytest checks for compiler, conformance, common, OpenSIPS and Kamailio. Debug and Release passed, with 62 Python tests and one upstream deprecation warning. The runner confirmed zero owned containers and a workspace free-space delta of −1,585,152 bytes. The checkout is shared, so this delta includes concurrent changes.

## Role locations

Paths are relative to the repository. Compiler Python modules are under `compiler/src/gclu_compiler`. Locations include proposed new files where functionality is missing. The coordinator narrows each assignment before dispatch.

| Role | Default source or deliverable |
|---|---|
| infra ci | .github/workflows and test runner scripts |
| build native abi | modules/core/CMakeLists.txt, include and tests, module C harnesses |
| ffi | Python library bindings and importing call sites |
| runner fixtures matrix | conformance/runner.py, fixtures and reports |
| wheel | compiler/pyproject.toml and packaged resources |
| contract | SPECIFICATION.md, compiler/schema and models/graph_ir.py |
| core match entity | modules/core/src/engine.cpp and focused runtime helpers |
| json | modules/core/src/json.* and parser tests |
| verify guard | compiler/src/gclu_compiler/stages/s5_verify.py |
| quality | conformance/tests and release evidence |
| http | modules/asterisk/src/http_action.c and shared HTTP client |
| backend ledger | action service contract, local backend fixtures and operation store |
| route | modules/DESIGN.md and resolver fixtures |
| pyroute | modules/common/gclu_config_resolver.py |
| cpproute | modules/core/src/resolver.cpp and include/gclu_resolver.h |
| cache | verified package cache under modules/core |
| package | compiler stages/s6_package.py and manifest schema |
| privacy | compiler ingestion and provider redaction layer |
| api cli | compiler/src/gclu_compiler/api.py or cli.py respectively |
| ingest audio | compiler ingest/audio.py and CLI input discovery |
| kb openapi | compiler ingest/markdown_kb.py or ingest/openapi.py respectively |
| provider | compiler providers/base.py and factory.py |
| gemini openai anthropic ollama | compiler providers/<role>.py |
| s1 s2 s3 s4 | compiler stages/<role>_*.py |
| bench perf | benchmarks/src, evaluation scripts and reports |
| proto index ml mlserver | jepa/proto, indexer.py, predictor.py or server.py respectively |
| mltest | jepa/tests and benchmarks/eval_baseline_accuracy.py |
| onnx grpc | jepa ONNX wrapper or gRPC bindings and integration |
| transport | core predictor client and deadline handling |
| astbuild astres ast stasis siptest | modules/asterisk build, res_gclu, app_gclu, stasis_gclu or host tests respectively |
| fsbuild fs esl fstest | modules/freeswitch build, mod_gclu, esl_gclu or host tests respectively |
| os oshost ostest | modules/opensips policy, host config or tests |
| kam kamhost kamtest | modules/kamailio policy, host config or tests |
| janbuild jan janmedia jantest | modules/janus build, plugin, media or tests |
| live lkhost lkmedia lktest | modules/livekit worker, host, media or tests |
| mrcpbuild mrcp grammar nlsml mrcptest | modules/unimrcp build, channel, SRGS, NLSML or tests |
| telemetry monitor | shared event schema, instrumentation and alerts |
| release ops | release manifests, deployment and incident runbooks |
| soak | benchmarks load driver and soak summary |
| feedback | reviewed fixtures and improvement workflow |
| docs | README.md, docs, module designs and wiki |

## Work queue

| Package | Tasks | Primary gate |
|---|---:|---|
| [A · Reproducible builds and conformance](#a-tasks) | 18 | Pilot |
| [B · Conversation semantics and bounded execution](#b-tasks) | 21 | Pilot |
| [C · Action execution and reconciliation](#c-tasks) | 14 | Pilot |
| [W · Booking and other write operations](#w-tasks) | 6 | Writes |
| [D · Tenant isolation, retrieval and promotion](#d-tasks) | 18 | Pilot |
| [E · Compiler, inputs and distribution](#e-tasks) | 22 | GA |
| [F · Performance and capacity](#f-tasks) | 10 | GA |
| [G · Predictive fallback](#g-tasks) | 13 | Prediction |
| [T · Asterisk](#t-tasks) | 9 | Pilot |
| [S · FreeSWITCH](#s-tasks) | 8 | FreeSWITCH |
| [O · OpenSIPS](#o-tasks) | 6 | OpenSIPS |
| [K · Kamailio](#k-tasks) | 6 | Kamailio |
| [J · Janus Gateway](#j-tasks) | 6 | Janus |
| [L · LiveKit](#l-tasks) | 6 | LiveKit |
| [U · UniMRCP](#u-tasks) | 6 | UniMRCP |
| [R · Operations, release and rollback](#r-tasks) | 9 | Pilot |
| [H · Cross-platform proof and general availability](#h-tasks) | 17 | GA |

## A tasks

**Reproducible builds and conformance** · Pilot · [Plan contract](./production-readiness.md#a-contract)

| ID | State | Agent role | Depends on | Implementation change | Required proof |
|---|---|---|---|---|---|
| A01 | Done | infra | - | Specify pinned, minimal builder and test images plus temporary space budget | Record image digests, versions and measured free space |
| A02 | Done | infra | A01 | Add WSL Docker runner with run labels, read-only inputs, bounded scratch and cleanup trap | Success, failure and interruption leave zero owned resources |
| A03 | Done | build | A02 | Build core Debug and Release in separate scratch directories | Both load examples from outside the checkout |
| A04 | Done | abi | A03 | Add export manifest, struct layout and calling convention probe for C and ctypes | Omit one required symbol in a test double and require a clear failure |
| A05 | Done | ffi | A04 | Centralize Python ABI declarations and explicit library selection across consumers | Compiler, worker, runner and evaluations load the selected binary without temp-path fallbacks |
| A06 | Done | native | A03 | Move core test side effects out of assert and add always-on checks | Injected failure is visible in Release and Debug |
| A07 | Done | native | A06 | Apply always-on checks to four C harnesses and remove nested test callbacks | All four run in Release without executable-stack warnings |
| A08 | Done | live | A05 | Replace worker asserts with checked errors and guaranteed cleanup | Optimized Python runs turns and frees sessions after start or step failure |
| A09 | Done | runner | A05 | Split runner into runtime drivers and reject unavailable runtimes | Unknown driver exits nonzero before fixtures |
| A10 | Done | runner | A09 | Validate fixture types, required counts and report provenance | Empty, unknown and skipped required fixtures fail with reason |
| A11 | Open | runner | A10 C12 | Implement LiveKit driver with room-event assertions | Worker-only failure changes only LiveKit result |
| A12 | Open | runner | A10 C09 | Add Asterisk driver through application hooks | Hook-only failure leaves core result green |
| A13 | Done | mltest | A05 | Collect JEPA evaluation with pytest and parameterize baseline binary | Collection includes evaluation and outage cases |
| A14 | Done | wheel | A02 | Ship compiler schema as package resource and resolve via importlib.resources | Built wheel contains schema and validation works outside source |
| A15 | Done | wheel | A14 A05 | Test clean wheel and editable install against both examples and invalid input | Valid outputs load in core and invalid graph fails |
| A16 | Open | ci | A07 A10 A13 A15 B19 | Wire isolated builds, all Python suites and native harnesses into required CI | Missing suite, stale artifact or failed test blocks release |
| A17 | Open | ci | A16 A11 A12 | Require per-driver reports and verify counts against declared matrix | Reports distinguish actual adapter from direct core |
| A18 | Open | build | A04 | Add disposable Windows cross-build and inspect DLL export table | Record symbol parity and explicitly mark native execution unverified |

## B tasks

**Conversation semantics and bounded execution** · Pilot · [Plan contract](./production-readiness.md#b-contract)

| ID | State | Agent role | Depends on | Implementation change | Required proof |
|---|---|---|---|---|---|
| B01 | Done | fixtures | - | Encode the three booking regressions and positive controls as golden cases | Record affected node, slots, prompt and action count at every turn |
| B02 | Done | contract | - | Specify guard grammar, priority, ambiguity and correction semantics with examples | Shared vectors cover nested logic, missing values and equal ranks |
| B03 | Done | contract | B02 | Define entity type, locale, range, DTMF and confirmation semantics in schema and IR | Old examples round-trip or have documented migrations |
| B04 | Done | match | B01 B02 | Use token boundary and phrase matching for synonyms and enumerations | Comfortable misses and book a table matches |
| B05 | Done | entity | B03 | Implement typed time and numeric validation for speech and DTMF | Reject 99 as hour, invalid minutes and out-of-range sizes |
| B06 | Done | entity | B05 | Track fresh versus retained captures on correction | Unclear replacement retains party size without confirming stale time |
| B07 | Done | guard | B02 | Parse and verify all guard atoms in compiler | Unknown operators, names and malformed predicates fail with edge ID |
| B08 | Done | core | B07 | Implement equivalent guard evaluation and rejection at native load | Compiler and native vectors agree including false second guard |
| B09 | Done | verify | B02 | Detect ambiguous normalized exact, synonym and DTMF overlaps with priority | Reject conflicting literals and flag unresolved pattern overlaps |
| B10 | Done | core | B04 B06 B08 B09 | Evaluate all best-priority candidates without side effects | Reordering equal-rank edges cannot change outcome or leak slots |
| B11 | Review | core | B10 | Centralize all-guards validation for direct, return, action and predicted edges | Identical invalid transition fails on all four paths |
| B12 | Review | core | B11 B03 | Bind explicit confirmation to action and current entity generation | Changed values, absent required fields or predicted yes never dispatch |
| B13 | Open | core | B12 | Handle interruption, resume, retry exhaustion and terminal input consistently | No replay or slot leakage across sessions and nested returns |
| B14 | Review | verify | B07 | Replace exhaustive cycles with SCC and bounded diagnostics including implicit routes | Dense graph finishes within fixture budget and unreachable exits fail |
| B15 | Review | verify | B14 | Validate subgraph targets, recursion, fallback uniqueness and terminal reachability | Missing references and unbounded automatic cycles fail |
| B16 | Open | core | B13 B15 | Enforce stack, automatic step and total turn limits at runtime | Boundary succeeds and over-limit returns controlled recovery |
| B17 | Done | json | B03 | Define graph size, depth, string, number and UTF-8 limits in native parser | Boundary corpus rejects invalid encodings and duplicate keys consistently |
| B18 | Open | abi | B17 A04 | Map parse and allocation failures to stable ABI errors and document lifetimes | C harness sees no exception or dangling result on failure |
| B19 | Open | quality | B16 B18 A10 | Run shared corpus with sanitizers and deterministic replay | No diagnostics, wrong actions or divergence in repeated fixtures |
| B20 | Open | core | B11 | Validate event types, inactive sessions and input lengths before mutation | Unknown events and oversized turns leave state unchanged |
| B21 | Open | quality | B19 B20 | Replay concurrent calls and revision changes under thread checks | No race, cross-call slots or premature graph destruction |

## C tasks

**Action execution and reconciliation** · Pilot · [Plan contract](./production-readiness.md#c-contract)

| ID | State | Agent role | Depends on | Implementation change | Required proof |
|---|---|---|---|---|---|
| C01 | Done | contract | B03 | Define action request, result, error and retry schemas including read versus write | Versioned fixtures cover approved, denied and indeterminate results |
| C02 | Open | abi | C01 B18 | Expose versioned action descriptor and correlated result API | Existing callers remain binary compatible and unsupported versions fail |
| C03 | Open | core | C02 B12 | Issue descriptors only for allowed actions with typed inputs and authorization | Unauthorized lookup and disabled write make no request |
| C04 | Open | core | C03 | Validate pending operation ID, payload schema and terminal status before commit | Duplicate, late, unsolicited and malformed results cannot advance |
| C05 | Open | http | C01 | Replace raw HTTP helper with maintained HTTPS client and approved origins | Reject unsupported schemes and unavailable dispatchers explicitly |
| C06 | Open | http | C05 | Bound connect, send, read, redirects and total response size | Split replies parse fully and slow or oversized responses fail within budget |
| C07 | Open | http | C06 | Map HTTP and business results to typed outcomes | Non-success status, invalid body or business rejection cannot confirm |
| C08 | Open | backend | C01 | Build local recording API with deterministic fault cases and synthetic orders | Record redacted request shape and effect count by operation |
| C09 | Open | ast | C04 C07 C08 | Wire dialplan action hook to resolved request and failure routes | Payload, method, destination and timeout match graph |
| C10 | Open | stasis | C04 C07 C08 | Use same dispatch protocol in Stasis with cancellation on hangup | No callback publishes success after channel destruction |
| C11 | Done | fs | C01 | Remove synthetic success from native FreeSWITCH and ESL paths | Missing dispatcher produces safe failure in both harnesses |
| C12 | Done | live | A08 C01 | Remove synthetic worker success and inject explicit test-only backend | Unavailable action never reaches done in worker |
| C13 | Open | backend | C08 | Enforce scoped caller authorization before returning order data | Wrong caller and expired authorization disclose no data |
| C14 | Open | quality | C09 C10 C11 C12 C13 | Audit mock separation and disabled-write policy across adapters | Test doubles absent from release paths and no write under read-only policy |

## W tasks

**Booking and other write operations** · Writes · [Plan contract](./production-readiness.md#w-contract)

| ID | State | Agent role | Depends on | Implementation change | Required proof |
|---|---|---|---|---|---|
| W01 | Open | ledger | C04 C08 | Persist tenant-scoped operation ID and pending status before first attempt | Restart restores the same key and pending record |
| W02 | Open | ledger | W01 | Apply bounded retry policy with backend deduplication | Repeated request and simultaneous duplicate produce one effect |
| W03 | Open | ledger | W02 | Reconcile lost replies using backend status and operator queue | Committed-but-unanswered request resolves without a second effect |
| W04 | Open | backend | W03 C09 | Connect confirmation, cancellation and unknown-outcome prompts | No promise on denial, timeout or uncertain outcome |
| W05 | Open | quality | W04 T08 | Run booking calls with restart, disconnect and duplicate delivery | Exactly one effect per approved booking and zero for denied cases |
| W06 | Open | ops | W05 R09 | Draft write-specific rollout, freeze and reconciliation drill | Dry run accounts for every pending ID before resumption |

## D tasks

**Tenant isolation, retrieval and promotion** · Pilot · [Plan contract](./production-readiness.md#d-contract)

| ID | State | Agent role | Depends on | Implementation change | Required proof |
|---|---|---|---|---|---|
| D01 | Done | route | - | Specify trusted route fields, precedence, header allowlist and conflict vectors | Same DID, empty keys and cross-tenant conflicts have explicit expected results |
| D02 | Done | pyroute | D01 | Apply identity validation to flat file, template and SQLite selection | Conflicting DID and tenant rejected with no fallback |
| D03 | Open | pyroute | D02 | Restrict HTTP forwarding, enforce authenticated HTTPS and size and deadline limits | Only approved headers forwarded and invalid responses rejected |
| D04 | Open | cpproute | D01 | Validate file roots, template expansion, DB callback lengths and identities | Native output matches Python route vectors |
| D05 | Open | cpproute | D04 C06 | Replace native raw HTTP retrieval with bounded authenticated transport | HTTP failures and wrong tenant fail before graph load |
| D06 | Open | package | D01 | Define trusted release manifest with tenant, environment, revision and digest | Unknown issuer, changed bytes and environment mismatch rejected |
| D07 | Open | core | D06 B18 | Separate immutable staging from activation and prevent revision overwrites | Failed staging leaves current and pinned revisions unchanged |
| D08 | Open | core | D07 | Add atomic promotion, rollback and bounded revision eviction | Concurrent sessions retain original revision through rollback |
| D09 | Open | cache | D08 | Implement verified cache with expiry and explicit offline policy | Cold miss, stale cache and unreachable origin follow documented fallback |
| D10 | Open | cpproute | D05 D09 | Use verified staging and exact revision lookup for native routes | Resolving a call cannot implicitly change deployment |
| D11 | Open | pyroute | D03 D09 | Use verified identity and exact revision in Python consumers | Wrong returned graph rejected before room creation |
| D12 | Open | quality | D10 D11 | Run shared file, DB and HTTP parity matrix across both resolvers | No mismatch accepted or silent cross-source fallback |
| D13 | Open | ops | D12 | Exercise multi-instance rollout, partial failure and rollback | All healthy nodes converge while in-flight calls stay pinned |
| D14 | Done | privacy | - | Define data classes, permitted sinks, retention and deletion windows | Synthetic identifiers assigned explicit redaction expectations |
| D15 | Open | privacy | D14 | Implement pre-provider and pre-log redaction with audit events | Recording double and logs contain no raw sensitive fixture values |
| D16 | Open | api | D14 | Limit compiler to private deployment with tenant authentication and authorization | Anonymous and wrong-tenant requests denied before work |
| D17 | Open | api | D16 | Limit request size, concurrency, job duration and retention | Over-quota work rejected and expired job data removed |
| D18 | Open | quality | D15 D17 | Exercise offline compiler boundary and audit deletion behavior | No external provider traffic or sensitive payload in retained records |

## E tasks

**Compiler, inputs and distribution** · GA · [Plan contract](./production-readiness.md#e-contract)

| ID | State | Agent role | Depends on | Implementation change | Required proof |
|---|---|---|---|---|---|
| E01 | Open | ingest | D14 | Enumerate input files deterministically and report unsupported and empty sets | No silent TXT-only filtering or successful empty build |
| E02 | Open | ingest | E01 | Wire TXT, JSON and JSONL with speaker, source and turn validation | Equivalent transcripts produce identical normalized turns |
| E03 | Open | audio | E01 D15 | Gate optional audio dependencies and supported media formats | Synthetic WAV, MP3 and Opus accepted or explicitly rejected per capability |
| E04 | Open | audio | E03 | Preserve diarized speaker roles or require labeled transcript when unavailable | Mixed speakers never silently become all callers |
| E05 | Open | kb | E01 | Validate Markdown, SOP and policy sections with provenance and conflicts | Duplicate headings and contradictory policies yield actionable diagnostics |
| E06 | Open | openapi | C01 | Validate supported OpenAPI and JSON Schema actions and references | Unknown methods, missing parameters and unsupported types fail |
| E07 | Open | provider | D15 | Validate provider profile, roles, credentials and offline mode | Missing settings fail before processing sensitive data |
| E08 | Open | provider | E07 | Bound provider retries, output size, structured validation and cancellation | Local double exercises timeout, rate limit and invalid model output |
| E09 | Open | gemini | E08 | Verify Gemini adapter request and structured response mapping | Local contract fixtures cover success, refusal and failure |
| E10 | Open | openai | E08 | Verify OpenAI adapter request and structured response mapping | Local contract fixtures cover success, refusal and failure |
| E11 | Open | anthropic | E08 | Verify Anthropic adapter request and structured response mapping | Local contract fixtures cover success, refusal and failure |
| E12 | Open | ollama | E08 | Verify Ollama URL, local model selection and structured output | Local contract fixtures cover unavailable model and invalid response |
| E13 | Open | s1 | E02 E05 E06 E08 | Validate domain manifest coverage and source provenance | Known input intents and constraints survive stage 1 |
| E14 | Open | s2 | E13 | Validate decomposition, entity types and required policies | Missing constraints block stage 2 |
| E15 | Open | s3 | E14 B03 | Bind generated graph to requested identifiers, locale and approved actions | Changed identity and invented action fail stage 3 |
| E16 | Open | s4 | E15 | Merge linguistic mappings by known edge ID with deterministic normalization | Unknown edge, empty pattern and duplicate rules diagnosed |
| E17 | Open | verify | E16 B15 B09 A05 | Run static verification and actual core simulation as mandatory stage 5 gates | Wrong outcome or invalid graph prevents packaging |
| E18 | Open | package | E17 D06 A15 | Publish revision-scoped graph, digest, provenance and simulation report atomically | Same IR yields identical bytes and conflicting revision cannot overwrite |
| E19 | Open | cli | E04 E18 | Expose input options, stage diagnostics and deterministic CLI exit codes | Clean installed CLI runs from unrelated directory with explicit config |
| E20 | Open | api | D17 E17 | Specify normalization API separately and remove unused source work | Verify and compile endpoints report exact supported behavior and errors |
| E21 | Open | quality | E19 E20 E09 E10 E11 E12 D12 | Replay offline source-to-activation fixtures and provider matrix | Both example domains compile, simulate, promote and recover |
| E22 | Open | docs | E21 | Align provider examples, CLI guide and API reference with demonstrated capabilities | Every documented offline command works in disposable environment |

## F tasks

**Performance and capacity** · GA · [Plan contract](./production-readiness.md#f-contract)

| ID | State | Agent role | Depends on | Implementation change | Required proof |
|---|---|---|---|---|---|
| F01 | Open | bench | A03 | Check every benchmark load, session, step and expected result | Broken fixture aborts without publishing misleading latency |
| F02 | Open | bench | F01 | Split cold load, exact, miss, entity, action, recovery and fallback workloads | Each path reports distinct timing and output counts |
| F03 | Open | bench | F02 | Measure active session concurrency, current and peak memory and CPU | Distinguish completed calls from simultaneous held sessions |
| F04 | Open | perf | F03 B19 | Capture five or more warmed repetitions on fixed container resources | Archive compact baseline, variance and raw percentile summaries |
| F05 | Open | core | F04 B20 | Index outgoing edges per source while retaining priority and tie handling | Unrelated edges no longer scale lookup cost and golden traces match |
| F06 | Open | match | F04 B04 | Normalize graph literals at load and utterance once per turn | Normalization call counts fall with no matching change |
| F07 | Open | entity | F04 B06 | Replace per-call number regex construction with token lookup | Spoken numbers, boundaries and locale vectors stay equivalent |
| F08 | Open | core | F05 | Profile candidate entity copies and trial overlay only if material | Document allocation delta and keep simpler path if gain is noise |
| F09 | Open | perf | F06 F07 F08 | Run paired regression comparison across workloads | No wrong outcomes and proposed p99 threshold met or change reverted |
| F10 | Open | perf | F09 T08 | Measure end-to-end calls with representative media mix and backend delays | Publish sustainable concurrency and saturation point with resource budget |

## G tasks

**Predictive fallback** · Prediction · [Plan contract](./production-readiness.md#g-contract)

| ID | State | Agent role | Depends on | Implementation change | Required proof |
|---|---|---|---|---|---|
| G01 | Open | proto | B02 D06 | Version predictor request and response across proto and HTTP | Contract includes context, request ID, allowed targets and pinned identity |
| G02 | Open | index | G01 | Build and verify indexes scoped by tenant, graph, revision and model | Same graph ID across tenants cannot share targets |
| G03 | Open | ml | G02 | Filter candidates and validate finite scores, ranking and OOD floor | Empty, unrelated, duplicated and disallowed candidates rejected |
| G04 | Open | mlserver | G03 | Bound HTTP and Unix socket requests, queues, health and disconnect handling | Delayed client disconnect causes no traceback or leaked worker |
| G05 | Open | core | G01 B11 | Build candidate set from eligible transitions only and revalidate returned choice | No prediction supplies consent or bypasses typed slots |
| G06 | Open | transport | G04 | Enforce absolute monotonic timeout over lookup, connect, send and receive | Slow fragments, unavailable service and oversized body reach recovery |
| G07 | Open | core | G05 G06 | Enforce configured confidence, margin, request freshness and retry budget | Boundary vectors at 0.72 confidence and 0.15 margin behave per policy |
| G08 | Open | mltest | G07 A13 | Check elapsed time, kill switch, late results and outages | 50 ms default plus recorded scheduler tolerance, no late mutation |
| G09 | Open | onnx | G02 | Validate optional INT8 model metadata, dimensions and tokenizer against index | Missing or incompatible weights disable model without silent substitution |
| G10 | Open | grpc | G01 G04 | Implement optional gRPC service and client contract parity | Generated bindings and deadlines match HTTP fixtures |
| G11 | Open | mltest | G08 | Expand held-out multi-turn cases by tenant, corrections, noise and OOD | Record dataset split, coverage, false acceptance, recovery and false actions |
| G12 | Open | perf | G11 | Compare deterministic and assisted latency and quality per tenant | Require agreed quality limits and zero unauthorized actions |
| G13 | Open | mltest | G09 G10 G11 | Qualify optional transports and model using approved local assets | Mark unavailable assets blocked and keep corresponding capability off |

## T tasks

**Asterisk** · Pilot · [Plan contract](./production-readiness.md#t-contract)

| ID | State | Agent role | Depends on | Implementation change | Required proof |
|---|---|---|---|---|---|
| T01 | Open | astbuild | A02 | Add SDK discovery and shared resource and application module targets | Load and unload both modules on pinned Asterisk |
| T02 | Open | astres | T01 D10 | Handle engine startup, configuration reload and graceful channel drain | Reload preserves active revisions and releases references on shutdown |
| T03 | Open | ast | T02 C09 | Register dialplan application with lifecycle and error propagation | Channel answers, opens one session and cleans up on failure |
| T04 | Open | ast | T03 | Handle real prompt, speech, DTMF, barge-in, no-input and retries | Only final input advances a turn and cancellation stops audio |
| T05 | Open | ast | T04 | Implement validated transfer and failed-transfer recovery | Caller is bridged or receives explicit recovery |
| T06 | Open | stasis | T02 C10 | Connect Stasis and ARI event lifecycle, playback and channel slots | Duplicate events, late replies and disconnect free one slot exactly once |
| T07 | Open | siptest | T01 C08 | Replace demo file server with disposable Asterisk, SIPp and recording API topology | Health checks ready before traffic and teardown removes project resources |
| T08 | Open | siptest | T05 T06 T07 C13 A12 | Run authorized and denied order calls through both paths | Correlated SIP, media, action and transfer outcomes match fixtures |
| T09 | Open | siptest | T08 | Run hangup, timeout, transfer failure and parallel tenant calls | No session leaks, false success, wrong data or unhandled callback |

## S tasks

**FreeSWITCH** · FreeSWITCH · [Plan contract](./production-readiness.md#s-contract)

| ID | State | Agent role | Depends on | Implementation change | Required proof |
|---|---|---|---|---|---|
| S01 | Open | fsbuild | A02 | Build and register mod_gclu with host SDK and sample dialplan | Module loads, reloads and unloads cleanly |
| S02 | Open | fs | S01 C11 D10 | Attach verified revision and core lifetime to UUID | Parallel channels retain distinct sessions through hangup |
| S03 | Open | fs | S02 | Wire speech, mod_unimrcp, DTMF and interruptible prompts | Final speech advances once and DTMF cancels playback |
| S04 | Open | fs | S03 C04 C07 | Dispatch authorized actions and execute transfer with recovery | Failure and transfer traces match core and backend |
| S05 | Open | esl | C11 | Parse framed ESL messages and validate command serialization | Fragmented, combined and invalid frames handled deterministically |
| S06 | Open | esl | S05 D10 | Correlate authenticated ESL stream, reconnect and hangup by UUID | Replayed frames cannot create duplicate sessions |
| S07 | Open | esl | S06 C04 C07 | Map ESL action and transfer results through shared contract | Timeout and rejection produce explicit recovery |
| S08 | Open | fstest | S04 S07 U06 | Run native and ESL live calls in disposable topology | Both entry points pass media, reload, failure and disconnect cases |

## O tasks

**OpenSIPS** · OpenSIPS · [Plan contract](./production-readiness.md#o-contract)

| ID | State | Agent role | Depends on | Implementation change | Required proof |
|---|---|---|---|---|---|
| O01 | Open | os | D11 | Replace static fallback with trusted trunk and DID route resolution | Unknown DID denied and inbound tenant hints cannot select graph |
| O02 | Open | os | O01 | Strip untrusted headers and stamp verified tenant, graph and revision | Only approved downstream metadata reaches media node |
| O03 | Open | os | O02 | Add atomic per-tenant admission with dialog idempotency | Retransmits do not double count and over-limit gets 503 |
| O04 | Open | os | O03 | Release on CANCEL, BYE, failure and expiry with bounded event publication | Counters return to baseline after duplicate teardown and bus outage |
| O05 | Open | oshost | O04 | Install host routing script and integration bridge with configuration reload | Pinned OpenSIPS loads configuration and emits route and denial events |
| O06 | Open | ostest | O05 T08 | Replay SIPp admission, routing, failover and cleanup scenarios | Downstream revision correct and no capacity leak across tenants |

## K tasks

**Kamailio** · Kamailio · [Plan contract](./production-readiness.md#k-contract)

| ID | State | Agent role | Depends on | Implementation change | Required proof |
|---|---|---|---|---|---|
| K01 | Open | kam | D11 | Bind authorized tenant route to allowed dispatcher pool and headers | Conflicting tenant and pool rejected |
| K02 | Open | kam | K01 | Implement health-aware selection and bounded pre-answer failover | All targets down gives 503 and no repeated target loop |
| K03 | Open | kam | K02 | Preserve established dialog affinity and revision through target refresh | Re-INVITE and BYE use original route |
| K04 | Open | kamhost | K03 | Wire native routing config, dispatcher probes and EVAPI event publication | Config loads and event outage leaves call handling available |
| K05 | Open | kamhost | K04 | Manage rtpengine offer, answer and delete lifecycle | CANCEL, failed setup and BYE release relay state |
| K06 | Open | kamtest | K05 T08 | Run real proxy, relay and two-target SIPp suite | Health transitions, media flow and revision affinity verified |

## J tasks

**Janus Gateway** · Janus · [Plan contract](./production-readiness.md#j-contract)

| ID | State | Agent role | Depends on | Implementation change | Required proof |
|---|---|---|---|---|---|
| J01 | Open | janbuild | A02 | Build loadable Janus plugin with sandboxed host configuration | Host loads and destroys plugin without orphan handles |
| J02 | Open | jan | J01 D10 | Bind authenticated handles to pinned sessions and free failed starts | Attach, detach and early failures balance references |
| J03 | Open | jan | J02 | Validate DataChannel message type, size, sequence and response encoding | Malformed and repeated messages leave session unchanged |
| J04 | Open | janmedia | J02 | Implement negotiated audio, ASR final events, TTS and interruption | Loopback speech and silence produce expected turns |
| J05 | Open | jan | J03 C04 C07 | Queue actions off media callback and map transfer and terminal outcomes | Detach cancels pending work and stale callback is dropped |
| J06 | Open | jantest | J04 J05 | Exercise WebRTC negotiation, reconnect and concurrent handles against host | Data and audio traces agree and all handles are released |

## L tasks

**LiveKit** · LiveKit · [Plan contract](./production-readiness.md#l-contract)

| ID | State | Agent role | Depends on | Implementation change | Required proof |
|---|---|---|---|---|---|
| L01 | Open | live | C12 D11 | Bind room grants and participant identity to verified graph | Unauthorized participant creates no core session |
| L02 | Open | live | L01 | Implement bounded engine and revision reuse with reference accounting | Repeated rooms reuse graph without session or tenant leakage |
| L03 | Open | lkhost | L02 | Connect real worker lifecycle, subscriptions and reconnect handling | Join, leave and reconnect create no duplicate sessions |
| L04 | Open | lkmedia | L03 | Wire VAD, final ASR, cancellable TTS and keypad events | Interim transcripts cannot advance or duplicate turns |
| L05 | Open | live | L02 C04 C07 | Schedule real action, transfer and terminal handling with room events | Timeout or disconnect suppresses stale replies and frees tasks |
| L06 | Open | lktest | L04 L05 A11 | Run isolated LiveKit host with simultaneous synthetic participants | Host traces match core and cold versus warm startup is reported |

## U tasks

**UniMRCP** · UniMRCP · [Plan contract](./production-readiness.md#u-contract)

| ID | State | Agent role | Depends on | Implementation change | Required proof |
|---|---|---|---|---|---|
| U01 | Open | mrcpbuild | A02 | Build SDK adapter and register recognition and synthesis channels | Pinned host opens and closes both resources |
| U02 | Open | mrcp | U01 D10 | Track session, channel and request IDs with cancellation and cleanup | Late completion after STOP cannot advance |
| U03 | Open | grammar | B03 | Generate escaped SRGS from permitted node expressions with size checks | Different states yield distinct valid grammars and oversize fails |
| U04 | Open | nlsml | B03 | Parse bounded XML with namespaces, confidence and no-match handling | Malformed input never reaches core as raw speech |
| U05 | Open | mrcp | U02 U03 U04 | Implement DEFINE-GRAMMAR, RECOGNIZE, SPEAK, STOP and barge-in | No-input, timeout and interruptions produce one completion |
| U06 | Open | mrcptest | U05 | Run real MRCPv2 exchanges with isolated client and server | Grammar changes follow pinned revision and teardown leaves no channels |

## R tasks

**Operations, release and rollback** · Pilot · [Plan contract](./production-readiness.md#r-contract)

| ID | State | Agent role | Depends on | Implementation change | Required proof |
|---|---|---|---|---|---|
| R01 | Open | telemetry | D14 | Define versioned redacted turn, action, routing and lifecycle events | Examples contain opaque IDs without utterances or caller numbers |
| R02 | Open | telemetry | R01 | Instrument core, resolver and dispatcher latency, errors and outcomes | One call trace reconciles turn, transfer and operation counts |
| R03 | Open | monitor | R02 | Create dashboards, per-revision alerts and bounded event queues | Simulated outage triggers alert without blocking calls |
| R04 | Open | release | A16 | Pin runtime dependencies and produce minimal non-root release artifacts | Record inventory, build provenance, licenses and image digests |
| R05 | Open | release | R04 | Define secret injection, rotation, configuration checks and readiness probes | Missing secret prevents readiness and rotation preserves active calls |
| R06 | Open | ops | D13 R03 R05 | Document ownership, prior IVR diversion, restore and incident escalation | Named roles, thresholds, contact procedure and rollback target recorded |
| R07 | Open | ops | R06 T09 | Rehearse rollback under live synthetic calls and dependency outage | New calls divert and existing calls drain with no abandoned operations |
| R08 | Open | quality | A17 B21 C14 D18 R07 H02 | Assemble read-only pilot packet and verify disabled features | Every mandatory pilot result tied to same release candidate |
| R09 | Open | ops | R08 | Rehearse internal pilot and stop criteria with synthetic traffic | No write, real data or external traffic and decision recorded |

## H tasks

**Cross-platform proof and general availability** · GA · [Plan contract](./production-readiness.md#h-contract)

| ID | State | Agent role | Depends on | Implementation change | Required proof |
|---|---|---|---|---|---|
| H01 | Open | matrix | A10 | Define driver capability registry, common trace format and mandatory case sets | Unknown and unsupported cases explicitly reported |
| H02 | Open | matrix | H01 T09 | Register real Asterisk host traces separately from hooks | Adapter and host results have distinct provenance |
| H03 | Open | matrix | H01 S08 | Register native and ESL FreeSWITCH parity runs | Driver failure isolated to correct host path |
| H04 | Open | matrix | H01 O06 | Register OpenSIPS signaling oracle | Route, headers and admission outcomes checked |
| H05 | Open | matrix | H01 K06 | Register Kamailio signaling and relay oracle | Pool, affinity and cleanup outcomes checked |
| H06 | Open | matrix | H01 J06 | Register Janus data and media parity | Session and disconnect evidence retained |
| H07 | Open | matrix | H01 L06 | Register LiveKit room and media parity | Worker identity and participant isolation checked |
| H08 | Open | matrix | H01 U06 | Register MRCP grammar and completion oracle | Cancellation and timeout outcomes checked |
| H09 | Open | ci | H02 A17 | Generate required host jobs from enabled capability registry | Missing enabled host or mismatched image fails release |
| H10 | Open | perf | F10 R09 | Set workload, sample size, acceptable variance and per-route SLOs | Document agreed peak rate, error budget and thresholds before soak |
| H11 | Open | soak | H10 | Build bounded synthetic soak with periodic summaries and abort limits | Dry run stops cleanly at disk, memory and error thresholds |
| H12 | Open | soak | H11 | Run proposed 24-hour peak and 2x burst simulation including outages and reloads | No crash, sustained growth, dropped pinned call or budget breach |
| H13 | Open | release | H09 H12 E22 | Collect compatibility, installation, upgrade and rollback evidence | Rebuild packet from exact release identifiers and verify clean restore |
| H14 | Open | docs | H13 | Update README, guides, designs, wiki and benchmark claims against matrix | All claims linked to versioned evidence and gaps visible |
| H15 | Open | ops | H14 | Prepare staged release checklist and human decision log | Dry run 1, 10, 50 and 100 percent steps plus pause and diversion |
| H16 | Open | feedback | R03 D15 | Turn reviewed redacted misses into synthetic regression fixtures | No raw calls retained and changes require a new verified revision |
| H17 | Open | release | H15 H16 | Review readiness packet and record go or hold for exact scope | No open required gates and no automatic production change |
