# Website & 3D Interactive Demo

The local web application (`website/`) pairs a light, high-contrast engineering UI with a live 3D WebGL semantic graph and pre-canned neural voice playback.

## Stack & Styling
- **Framework**: Next.js 15 (App Router, standalone output) + React 19 + TypeScript
- **Styling**: Tailwind CSS v4 with a light `slate-50`/`white` surface palette, `slate-200` borders, `slate-900` typography, `teal-700` accents, isometric grid backdrop (`.iso-grid`), and `prefers-reduced-motion` support
- **Motion & Spatial UI**: GSAP + `ScrollTrigger` hero/metric entrances and 3D CSS `perspective` tilt cards (`SpatialCard`)
- **3D WebGL Graph**: Lightweight Three.js scene (`SemanticGraph3D`) with custom GLSL Fresnel/pulse node shaders, `UnrealBloomPass` post-processing (`0.15` strength), DPR capped at `2`, and WebGL fallback

## Interactive Demo Features
- **3D State Sync**: Clicking caller utterances or DTMF keys steps `restaurant-booking.gclu.json` deterministically and highlights the active node in 3D.
- **Pre-canned Neural Voice (`edge-tts`)**: Plays 9 pre-generated `en-AU-NatashaNeural` `.mp3` prompts (`website/public/audio/`) with instant barge-in cancellation, plus Web Audio DTMF tones.
- **Auto-Reset on Completion**: Reaching terminal nodes (`n_done` or `n_escalate`) plays the closing prompt and automatically resets the demo back to `n_greet`.
- **Machine-Readable Citation Endpoints**: `/llms.txt`, `/spec.md`, and embedded `JSON-LD` (`TechArticle`, `DefinedTermSet`) on `/`.
