# GCLU Use Cases

## 1. Deterministic Enterprise IVR & Call Containment
- **Problem**: Traditional DTMF trees frustrate callers; live-LLM voicebots introduce unpredictable hallucinations, high per-minute inference costs, and compliance risk.
- **GCLU Solution**: Compile call recordings, SOPs, and `.md` FAQs into an auditable `.gclu.json` graph executed natively inside **Asterisk** or **FreeSWITCH** with zero live LLM calls.

## 2. Restaurant Table Booking & Hospitality Reservations
- **Problem**: Callers frequently correct themselves (*"Make it eight... actually eight-thirty pm"*) or give ambiguous numbers (*"eight"*).
- **GCLU Solution**: Contextual state management interprets `"eight"` based on the active node (`n_collect_party_size` vs. `n_collect_time`), validates business rules, and confirms before calling the reservation API (see `modules/examples/restaurant-booking.gclu.json`).

## 3. Order Status & Account Self-Service
- **Problem**: High-volume transactional queries require strict entity validation, API timeouts, and reliable DTMF fallback in noisy environments.
- **GCLU Solution**: Dual speech + DTMF capture with bounded retries and deterministic API error recovery (see `modules/examples/order-status-ivr.gclu.json`).

## 4. Browser & In-App WebRTC Voice Assistants
- **Problem**: Real-time web apps need synchronized voice + UI state without exposing backend LLM prompts or incurring latency spikes.
- **GCLU Solution**: **Janus Gateway** and **LiveKit** modules stream audio, execute `libgclu_core`, and emit structured node transitions over WebRTC data channels.

## 5. Multi-Tenant Carrier & CPaaS Routing
- **Problem**: Carriers and CPaaS providers host thousands of tenants with strict revision isolation.
- **GCLU Solution**: **OpenSIPS** and **Kamailio** resolve `(tenant_id, graph_id, revision)` at SIP ingress, pinning active calls to immutable graph revisions while new revisions roll out safely.
