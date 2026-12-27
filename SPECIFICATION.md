# Graph-Compiled Language Understanding (GCLU)

**Unified Technical Specification (Version 0.3)**

> **GCLU: Conversation compiled. Intelligence precomputed. Execution deterministic.**

---

## 1. Definition

Graph-Compiled Language Understanding (GCLU) is a computational architecture for natural language understanding in which artificial intelligence maps a domain-specific conversation space into a precompiled, executable semantic graph.

During compilation, a large language model (LLM) analyses business knowledge, operational procedures, linguistic variations, contextual relationships and possible conversational outcomes. It transforms these into an explicit graph of semantic states, transitions, constraints, responses and actions.

During runtime, a lightweight deterministic interpreter evaluates natural language input against the compiled graph and executes the applicable conversation path. When primary semantic resolution cannot establish a sufficiently reliable interpretation, the runtime may conditionally invoke an optional Joint-Embedding Predictive Architecture (JEPA) predictor to rank permitted candidate states, with all state transitions and business operations remaining strictly under the authority of the deterministic GCLU runtime.

GCLU requires no domain-specific model training, fine-tuning or live large language model inference on any execution path.

---

## 2. Core Principles

- Intelligence applied at compile time.
- Comprehensive mapping of the supported conversation space.
- Explicit representation of linguistic and semantic relationships.
- Context-aware interpretation of natural language.
- Deterministic graph traversal and business process execution.
- Conditional, runtime-validated predictive fallback for unresolved inputs without live LLM inference.
- Predefined resolution of ambiguity and exceptions.
- No domain-specific model training.
- Zero runtime dependency on large language models.
- Verifiable, repeatable and auditable behaviour.
- Portable, immutable and versioned conversation graphs.
- Platform-independent execution core with modular telecommunications integrations.
- Low-latency execution at enterprise scale.

---

## 3. Conversation Space Mapping

The GCLU architecture treats a business conversation as a bounded semantic space.

An LLM systematically analyses the supported domain and maps:

- Business objectives.
- Possible caller requests.
- Primary and secondary intents.
- Linguistic variations and paraphrases.
- Semantic equivalents.
- Entity types and relationships.
- Contextual dependencies.
- Conditional responses.
- Conversation interruptions.
- Corrections to previously supplied information.
- Changes in caller intent.
- Ambiguous requests.
- Multi-intent requests.
- Business process dependencies.
- Operational exceptions.
- Failure and recovery paths.
- Escalation conditions.
- Valid conversation outcomes.

The objective is to cover the complete supported business domain through reusable semantic states and transitions.

The graph does not require explicit enumeration of every possible sentence. Semantic expressions, linguistic patterns, variable substitution and composable subgraphs provide coverage for different expressions of the same meaning.

---

## 4. Compilation Architecture

The GCLU compilation process consists of six stages.

### 4.1 Domain Analysis

The LLM analyses available business information, including:

- Standard operating procedures.
- Business rules and policies.
- Product and service documentation.
- Historical conversations.
- Frequently asked questions.
- API specifications.
- Data validation requirements.
- Regulatory and operational constraints.

### 4.2 Semantic Decomposition

The LLM decomposes the supported domain into atomic semantic components.

These include intents, entities, contextual conditions, business operations, questions, responses and possible outcomes.

Each component has an explicit definition and a known operational purpose.

### 4.3 Conversation Graph Generation

The LLM constructs a directed graph that connects semantic components into valid conversation paths.

The graph defines:

- Entry states.
- Semantic decision points.
- Information collection states.
- Contextual interpretation rules.
- Conditional transitions.
- Clarification states.
- Reusable subgraphs.
- Business action states.
- Recovery states.
- Terminal outcomes.

The graph supports conditional branches, bounded loops, interruptions and resumption of previous conversation states.

### 4.4 Linguistic Mapping

The LLM generates the linguistic expressions and matching rules associated with each semantic state.

These can include:

- Exact expressions.
- Normalised expressions.
- Synonym mappings.
- Token patterns.
- Parameterised expressions.
- Semantic equivalence groups.
- Compiled grammars.
- Entity extraction patterns.
- Context-dependent interpretation rules.

The compilation process resolves these expressions into structures that the runtime can evaluate without a generative language model.

### 4.5 Verification

The GCLU compiler validates the generated graph before deployment.

Verification includes:

- Graph reachability.
- Transition integrity.
- Semantic conflicts.
- Ambiguous matching rules.
- Missing conversation paths.
- Invalid business operations.
- Unbounded execution loops.
- Entity validation.
- Contextual consistency.
- Recovery and escalation coverage.
- Automated conversation simulation.
- Business policy compliance.

The compiler must reject invalid graphs and identify unresolved semantic or operational conditions.

### 4.6 Compilation

The validated graph is compiled into an immutable executable package.

The package contains all information necessary to interpret and execute conversations within the supported business domain.

The package can be deployed independently of the LLM and its authoring environment.

---

## 5. Graph Structure

A GCLU graph consists of the following fundamental elements.

| Element | Purpose |
|---|---|
| Semantic node | Represents a defined conversational meaning or state |
| Edge | Defines a permitted transition |
| Semantic expression | Defines how natural language maps to a meaning |
| Context | Contains information established during the conversation |
| Entity | Represents structured information obtained from input |
| Guard | Defines the conditions necessary for a transition |
| Action | Executes an approved business operation |
| Response | Specifies a predefined or parameterised response |
| Subgraph | Represents a reusable conversation sequence |
| Recovery node | Resolves invalid, ambiguous or unexpected input |
| Terminal node | Defines a final conversation outcome |

Semantic nodes and subgraphs can be reused across multiple conversation paths to minimise graph size and prevent unnecessary duplication.

### 5.1 Guards, priorities and corrections

An edge's `guards` member is an optional array of guard expressions. Every listed expression must evaluate true for that edge to be eligible; an absent or empty array imposes no guard. Guard expressions use this grammar (ASCII whitespace may surround tokens):

```text
expr       := or_expr
or_expr    := and_expr (("or" | "||") and_expr)*
and_expr   := unary (("and" | "&&") unary)*
unary      := "not" unary | "(" expr ")" | predicate
predicate  := "entity_present(" string ")"
            | "entity_fresh(" string ")"
            | identifier comparison literal
comparison := "==" | "!=" | "<" | "<=" | ">" | ">="
literal    := true | false | null | number | string
identifier := [A-Za-z_][A-Za-z0-9_]*
```

Reserve `true`, `false`, `null`, `not`, `and`, `or`, `entity_present` and `entity_fresh` as keywords. Reject unescaped control characters and any backslash escape other than a backslash or the enclosing quote. An omitted edge priority defaults to integer 100. Reject fractions, booleans and strings for priority.

`string` is a single-quoted or double-quoted string with backslash escaping for its quote and backslash. `number` is a JSON number. Identifiers name a declared entity or a runtime result variable such as `action_success`; function names and keywords are case-sensitive. `and` binds more tightly than `or`; `not` binds most tightly, and parentheses override precedence. Chained comparisons, unknown functions, undeclared identifiers, malformed literals and trailing tokens are invalid. Compilers must reject invalid guard syntax and references with the owning edge ID. Runtime graph loaders must reject such a graph; they must not reinterpret or skip a bad predicate.

Guard evaluation is deterministic and fail-closed. `entity_present(name)` is true exactly when the session has a non-null valid value for that entity. `entity_fresh(name)` additionally requires that value to have been successfully captured from the current input event. A comparison involving a missing or null identifier evaluates false, including `!=`; `not` may negate that false result. Boolean operators short-circuit only as an optimization and have ordinary Boolean truth tables. Type-incompatible comparisons evaluate false. A guard failure makes its edge ineligible; it does not cause an action or state update.

For a resolved input, first discard edges whose source is not the active node, whose expression does not match, or whose guards are not all true. Among the remaining candidates, the numerically smallest integer `priority` wins (the examples use 10 and 20). Priority never makes a guard-passing edge eligible by itself. If two or more eligible edges share the best priority, resolution is ambiguous, even if they share a destination; take the graph's configured clarification/recovery path and perform none of those transitions. Do not use file order, edge ID, or incidental runtime order to break a tie. If no candidate remains, use the configured no-match recovery behavior.

Each accepted input event has a fresh-capture set. Only entities successfully extracted and validated from that event enter the set. An explicit request to change a field invalidates that field and any consent depending on it when entering recollection. Unaffected fields remain available. A failed or ambiguous extraction commits nothing. Edges requiring a new capture must check freshness, implicitly for required extraction or explicitly through `entity_fresh(name)`. In the booking example, asking to change time immediately clears the old time while retaining party size.

### 5.2 Entity types, locale, DTMF and consent

An entity declares one of `string`, `integer`, `number`, `boolean`, `date`, `time`, `enum` or `identifier`. `minimum` and `maximum` are optional inclusive bounds and are valid only for `integer` and `number`; integer bounds must themselves be JSON integers. If both are present, minimum must not exceed maximum. A `pattern` is applied to the normalized textual representation after extraction. `values`, when supplied for an enum, is its allowed string set. Missing constraints impose no additional bound.

The graph-level `locale` is the default locale for entity parsing. An entity may supply its own `locale` override, expressed as a BCP 47 language tag. Preserve a validated bare hour without inventing a meridiem. Accept hours 0–23 without a suffix or 1–12 with am or pm. Minutes, if present, require two digits in 00–59. English locales map “noon” to `12 pm` and “midnight” to `12 am`. Numeric and time range checks apply after normalization.

DTMF input is a separate input channel. `dtmf_pattern` validates keypad digits captured for an entity; it does not loosen that entity's speech validation. Edge `expressions.dtmf` entries match keypad sequences exactly after trimming transport framing, and never count as spoken words. Both entity validation and the selected edge's guards must pass before captured values are committed.

`requires_confirmation: true` marks an edge as requiring a fresh, explicit affirmative caller input before its associated action may dispatch. A prediction, retained “yes”, or unrelated keypad/speech event is not consent. Consent is bound to the current values of the entities required by that action and is cleared whenever one of those values changes or is recollected. Without fresh consent, the transition is ineligible and no action is dispatched. Graphs that omit the member behave as `false`.

---

An edge can list declared entity names in `clear_entities`. On commit, remove those values before writing fresh captures. An unsuccessful candidate must not change session state. The compiler and runtime reject undeclared names on both capture and clear lists.

## 6. Runtime Architecture

The GCLU runtime is a lightweight graph interpreter.

It receives recognised natural language input and evaluates that input against the semantic expressions available within the current conversational context.

Runtime processing consists of:

1. Input normalisation.
2. Context retrieval.
3. Selection of applicable semantic expressions.
4. Linguistic pattern matching.
5. Entity extraction.
6. Candidate evaluation.
7. Constraint validation.
8. Transition selection.
9. Business action execution.
10. Response selection.
11. Conversation state update.

The runtime operates exclusively within the executable graph and its associated configuration. It does not generate new business logic, invent conversation paths or modify the graph during execution.

---

## 7. Runtime Execution and Predictive Fallback

The runtime execution flow is summarised below:

```mermaid
flowchart TD
    A["Recognised speech"] --> B["GCLU interpreter<br/>(Context and semantic matching)"]
    B --> C{"Unique valid<br/>match?"}
    C -- Yes --> F["Graph transition<br/>(Validate guards and execute)"]
    C -- No --> D["JEPA predictor<br/>(Rank permitted states)"]
    D --> E["Prediction validation"]
    E -- Valid --> F
    E -- Uncertain --> G["Clarify or recover<br/>(Precompiled fallback path)"]
    D -- Unavailable --> G
    G --> B
```

*No live LLM dependency exists on any execution path.*

### 7.1 Primary Runtime Authority

The GCLU runtime is the sole execution authority for a compiled conversation graph.

It maintains conversation state, interprets input, evaluates semantic expressions, validates business constraints, selects graph transitions and executes approved actions.

The runtime must function independently of any predictive component.

### 7.2 Primary Semantic Resolution

For each conversational turn, the runtime first evaluates recognised input against the compiled semantic expressions applicable to the current graph state.

Primary resolution mechanisms include:

- Exact and normalised matching.
- Compiled grammatical expressions.
- Synonym and semantic equivalence mappings.
- Parameterised linguistic patterns.
- Entity extraction.
- Contextual interpretation rules.
- Session state and transition constraints.

Where a unique, valid interpretation is established, the runtime proceeds directly to transition validation and execution. No predictive inference is required.

### 7.3 Predictive Fallback

The JEPA predictor is invoked conditionally when primary semantic resolution cannot establish a sufficiently reliable interpretation.

Invocation conditions include:

- No direct semantic match.
- Multiple plausible interpretations.
- Unexpected linguistic variations.
- Ambiguous contextual references.
- Incomplete expressions.
- Indirect requests.
- Corrections with uncertain targets.

The runtime supplies the predictor with the recognised utterance, relevant conversation context and permitted candidate graph states.

The predictor estimates the semantic representation most consistent with the input and context. The resulting representation is evaluated against the precompiled semantic representations of candidate states.

The predictor returns ranked candidates, with calibrated confidence estimates where the implementation supports them, to the GCLU runtime.

### 7.4 Prediction Acceptance

The GCLU runtime must validate every predicted interpretation before execution.

Acceptance requires:

- A valid candidate graph state.
- Sufficient prediction confidence.
- Sufficient separation from competing interpretations.
- Compliance with applicable contextual constraints.
- Satisfaction of required entity conditions.
- Compliance with business rules and authorisation requirements.

Where necessary, the graph requires explicit caller confirmation before a business action can proceed.

An accepted prediction becomes a proposed semantic interpretation. The GCLU runtime retains authority over the subsequent transition.

### 7.5 Predictor Failure and Recovery

If the predictor is unavailable, exceeds its execution deadline, returns insufficient confidence or produces no valid candidate, the runtime executes the graph's predefined recovery path.

Recovery mechanisms include:

- Requesting clarification.
- Presenting supported alternatives.
- Repeating or rephrasing a question.
- Collecting information through DTMF.
- Returning to a previous valid state.
- Escalating to a human agent.
- Ending the conversation according to business policy.

Predictor failure must not stop the graph interpreter or corrupt the conversation state.

Retry limits and execution deadlines must prevent repeated predictive inference from creating unbounded latency or resource consumption.

### 7.6 Execution Hierarchy

The required execution order is:

1. Direct compiled semantic matching.
2. Contextual and deterministic rule evaluation.
3. Conditional predictive semantic resolution.
4. Candidate and transition validation.
5. Precompiled clarification or recovery.
6. Human escalation where applicable.

No execution path requires live LLM inference.

### 7.7 Responsibility Boundary

- **LLM (Compile Time):** Constructs the supported conversation space.
- **GCLU Runtime:** Interprets and executes the compiled conversation graph; retains sole authority over all state transitions and business operations.
- **JEPA Predictor (Optional Fallback):** Assists with unresolved semantic interpretations within permitted candidate states.
- **Recovery Graph:** Handles input that neither primary resolution nor predictive fallback can resolve reliably.

---

## 8. Contextual Language Understanding

GCLU interprets language according to the current conversation state and previously established information.

The same expression can have different meanings in different graph states. For example, the caller expression “Eight” can represent:

- A quantity.
- A delivery time.
- A numeric confirmation.
- A correction to a previously supplied reference number.

The compiled graph specifies which interpretations are applicable to the current state.

Where multiple interpretations remain valid, the graph executes a predefined clarification path.

Where no valid interpretation exists, the graph executes its recovery or escalation procedure.

---

## 9. Conversation State Management

Each session maintains an independent state containing:

- Active graph node.
- Graph revision.
- Current conversation objective.
- Previously confirmed entities.
- Pending information requirements.
- Contextual variables.
- Previous transitions.
- Suspended conversation paths.
- Action results.
- Retry counters.

This state enables corrections, interruptions, contextual references and resumption of incomplete business processes.

Conversation state changes must comply with the compiled graph's transition rules.

---

## 10. Business Action Execution

GCLU supports the execution of predefined business operations.

These can include:

- API requests.
- Database queries.
- Identity verification.
- Appointment scheduling.
- Order management.
- Payment operations.
- Information retrieval.
- Call transfers.
- Notifications.

Each operation must have explicit input requirements, authorisation conditions, output definitions, execution limits and failure paths.

The graph determines when an operation is permitted and how its result affects the conversation.

---

## 11. Graph Distribution and Version Management

GCLU graphs can be stored locally or distributed through authenticated remote API endpoints.

The distribution architecture supports:

- Multiple tenants.
- Multiple graphs per tenant.
- Immutable graph revisions.
- Deployment environments.
- Authenticated graph retrieval.
- Package integrity verification.
- Local caching.
- Atomic graph activation.
- Rolling deployments.
- Canary releases.
- Version rollback.
- Distributed runtime instances.
- Configurable offline operation.

Each active conversation remains associated with the graph revision selected at session initiation.

New graph revisions can be deployed without interrupting active conversations.

---

## 12. Voice, IVR and Telecommunications Integration

GCLU is designed as a platform-independent semantic execution architecture for real-time voice, conversational IVR and telecommunications systems.

The architecture supports integration with open-source telephony platforms, SIP proxies, media servers, session border controllers and speech-processing services.

### 12.1 Supported Platforms

| Platform | Integration capability |
|---|---|
| Asterisk | Native application or resource module with direct graph execution |
| FreeSWITCH | Native module with session-level graph execution |
| OpenSIPS | SIP routing, tenant identification, admission control and media server selection |
| Kamailio | SIP signalling, session routing, load balancing and policy enforcement |
| RTPengine | Media relay, RTP processing and media stream management |
| UniMRCP | Integration with MRCP-compatible speech recognition and synthesis services |
| SEMS | SIP application services and voice session execution |
| Janus Gateway | WebRTC media integration and browser-based conversational sessions |
| LiveKit | Real-time audio transport and conversational session integration |

The specification permits integration with additional open-source, commercial and proprietary telecommunications platforms through compatible runtime interfaces.

### 12.2 Integration Architecture

GCLU defines a portable graph execution core with platform-specific integration modules.

The execution core provides:

- Graph loading and validation.
- Semantic expression matching.
- Conversation state management.
- Entity extraction and validation.
- Contextual rule evaluation.
- Deterministic graph traversal.
- Business action execution.
- Response selection.
- Session lifecycle management.

Platform-specific modules (such as native Asterisk or FreeSWITCH modules) retrieve or load the applicable tenant graph, execute the conversational process locally, and connect the execution core to the capabilities of the host telecommunications system, including ASR, TTS, DTMF input, SIP/RTP infrastructure, MRCP services, business APIs, and call routing/transfer mechanisms.

### 12.3 Integration Methods

Supported integration methods include:

- Native loadable modules.
- Embedded runtime libraries.
- Local interprocess communication.
- Remote graph execution services.
- Event-driven application interfaces.
- HTTP and gRPC interfaces.
- SIP-based session routing.
- MRCP-based speech processing.
- RTP and WebRTC media integration.

Native or embedded execution is the preferred approach for latency-sensitive applications.

SIP proxies such as OpenSIPS and Kamailio can perform session routing, tenant selection and policy enforcement, while associated media platforms execute the conversational graph.

### 12.4 Speech and Media Capabilities

GCLU integrations can support:

- Streaming automatic speech recognition.
- Text-to-speech synthesis.
- Pre-generated audio responses.
- DTMF recognition.
- Voice activity detection.
- End-of-speech detection.
- Barge-in and interruption handling.
- Media playback and recording.
- Call transfers and queue integration.
- Session termination.
- Multilingual conversation graphs.

Existing speech recognition and synthesis services operate independently of the GCLU interpreter.

### 12.5 Distributed and Multi-Tenant Deployment

GCLU supports distributed telecommunications environments across multiple nodes, data centres, geographic regions and service providers.

The telecommunications infrastructure can identify the applicable tenant and conversation graph through trusted routing information, including:

- SIP trunk configuration.
- Dialled number.
- Authenticated service identity.
- Provisioned tenant identifiers.
- Application configuration.
- Deployment environment.

Each runtime instance retrieves and activates the applicable authenticated graph package.

Graph versions remain fixed for the duration of each active session. New revisions can be distributed across the infrastructure without interrupting existing conversations.

### 12.6 Platform Independence

The GCLU graph specification, compiler and execution semantics are independent of individual telecommunications platforms.

A graph compiled for one compatible runtime must produce equivalent semantic transitions and business outcomes on another compatible runtime when supplied with identical input events, initial context and external action results.

Platform-specific functionality must be exposed through defined capabilities and adapters.

This permits a single compiled conversation graph to operate across heterogeneous telecommunications infrastructure without regenerating its semantic or business logic.

### 12.7 Runtime Independence

All language understanding, contextual interpretation, conversation control and business action selection must execute through the compiled GCLU graph (with optional JEPA predictive fallback where configured).

The live telecommunications infrastructure requires no access to the LLM used during graph generation.

This permits GCLU to operate in on-premises, private cloud, public cloud, edge computing and isolated network environments.

---

## 13. Scalability and Operational Efficiency

GCLU separates the computational cost of conversation design from the operational cost of conversation execution.

Compilation occurs when a new graph or graph revision is required. The resulting graph can support concurrent sessions across distributed runtime instances.

Runtime consumption depends primarily on:

- Graph complexity.
- Semantic matching complexity.
- Individual session state.
- Speech recognition and synthesis requirements.
- External business operation latency.
- Optional predictive fallback frequency and deadlines.

The runtime must minimise unnecessary predictor invocations through direct semantic resolution and reuse of applicable conversation context, keeping computational requirements minimal during live conversations.

---

## 14. Continuous Improvement

Runtime observations can be collected and used as inputs to subsequent compilation cycles.

These observations can include:

- Unmatched utterances.
- Ambiguous expressions.
- Failed conversation paths.
- Incomplete transactions.
- Escalation events.
- Unexpected entity values.
- Conversation completion rates.
- Direct semantic resolution rate.
- Predictor invocation rate and predictive resolution success rate.
- Incorrect prediction acceptance rate.
- Predictor timeout rate.
- Latency by resolution mechanism and resource consumption per completed conversation.

An LLM analyses this information offline and proposes extensions or corrections to the existing graph. Frequently resolved predictive interpretations can be incorporated into future graph revisions as verified semantic expressions, reducing the requirement for predictive inference over time.

The revised graph undergoes verification, testing and approval before deployment. Continuous improvement occurs through controlled graph revisions; no domain-specific model training is necessary.

---

## 15. Conformance Requirements

A GCLU-compliant implementation must demonstrate:

- AI-assisted generation of a complete supported-domain conversation graph.
- Precompiled linguistic and semantic interpretation rules.
- Context-dependent language understanding.
- Deterministic execution of permitted transitions.
- Explicit handling of ambiguity and unsupported input.
- Independent execution without model training or live LLM inference.
- Strict runtime validation and authority over any optional predictive fallback interpretations.
- Reproducible conversation outcomes for identical input events and external action results across compatible platforms.
- Graph validation and automated conversation testing.
- Version-controlled deployment and session-level revision isolation.

The implementation must define and measure:

- Supported conversation coverage.
- Semantic matching accuracy and direct semantic resolution rate.
- Ambiguity resolution, clarification and escalation rates.
- Predictor invocation, success, timeout and incorrect acceptance rates (where predictive fallback is enabled).
- Task completion rate.
- Runtime latency (by resolution mechanism) and resource consumption per completed conversation.

---

## 16. Architectural Objective

GCLU establishes conversation design, semantic understanding and business process reasoning as compilation activities.

Artificial intelligence performs domain analysis, semantic decomposition and conversation mapping before deployment. A lightweight interpreter executes the resulting verified graph during live interactions, optionally assisted by bounded predictive fallback while retaining deterministic control.

The objective is to deliver the flexibility of AI-assisted conversation design with the operational efficiency, predictability and verifiability of compiled software.
