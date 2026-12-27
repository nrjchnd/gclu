# UniMRCP Module (`modules/unimrcp/`)

## 1. Integration Type
UniMRCP client/server plugin adapter (`mrcp_gclu`) bridging MRCPv2 speech resources (`RECOGNIZE`, `SPEAK`, `DEFINE-GRAMMAR`) with `libgclu_core`.

## 2. MRCPv2 Capabilities
- **Compiled Grammar Push**: Extracts `exact`, `synonyms`, and `dtmf` expressions from the active node's outgoing edges in `.gclu.json` and compiles them into SRGS/ABNF grammars sent via `DEFINE-GRAMMAR` on each turn.
- **Recognition & Synthesis**: Handles `RECOGNIZE` NLSML results into `gclu_session_step()` and dispatches `response_text` / SSML to `SPEAK`.
- **Interoperability**: Enables any MRCPv2-compliant ASR/TTS engine (e.g., Vosk, Kaldi, Whisper-MRCP, Azure/Google MRCP gateways) to operate independently of GCLU.

## 3. Independent Test Harness
- **UMC Mock Session**: Uses `umc` (UniMRCP client) against a mock MRCPv2 server + `libgclu_core` to verify `DEFINE-GRAMMAR` generation and NLSML-to-graph transition mapping on `../examples/order-status-ivr.gclu.json`.
