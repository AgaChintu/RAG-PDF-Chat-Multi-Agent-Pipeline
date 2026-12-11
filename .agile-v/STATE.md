# STATE.md

**C4** | **2026-12-04** | **AI Visual Generation Engine (Cloudflare FLUX.1 Schnell + Accurate Charts) done** | BE 46/46 + FE 8/8 + tsc/eslint/build PASS | on `main`

## Done

- **Backend Visual Settings & Validation (`backend/app/config.py`, `backend/.env.example`)**: Added `CLOUDFLARE_ACCOUNT_ID`, `CLOUDFLARE_API_TOKEN`, `CLOUDFLARE_IMAGE_MODEL` (`@cf/black-forest-labs/flux-1-schnell`), `ENABLE_VISUAL_GENERATION`, `VISUAL_GENERATION_MODE` (`auto`/`always`/`off`), `VISUAL_IMAGE_STEPS`, `VISUAL_IMAGE_TIMEOUT`, `VISUAL_MAX_PROMPT_LENGTH`, `VISUAL_MAX_IMAGES_PER_REQUEST`, storage/session caps, and `validate_cloudflare_visual_config()`.
- **Visual Intelligence Engine (`backend/app/visual_generation/`)**:
  - `visual_classifier.py`: Deterministic classifier (`data_oriented`, `text_oriented`, `mixed`, `not_suitable`) + strict coherent numerical extractor (never invents scores or misleading pie charts).
  - `prompt_builder.py`: Local deterministic Answer-to-Image prompt builder derived exclusively from the verified RAG final answer (<= 2048 chars, zero extra OpenRouter/Groq calls) + `VisualOverlayMetadata` for exact factual titles, metrics, and citations.
  - `chart_generator.py`: Pure-Python SVG renderer for accurate `bar`, `line`, `pie`, and `comparison` charts with XSS-escaped labels and exact extracted units.
  - `image_generator.py`: Cloudflare Workers AI FLUX.1 Schnell REST client with Base64/PNG/JPEG/WebP binary & dimension validation, transient backoff, secret scrubbing (`redact_cloudflare_secrets`), daily Neuron quota handling, concurrency cap, per-session limits, and `request_id` deduplication via `VisualRequestManager`.
  - `image_storage.py`: Session-scoped file storage under `backend/generated_images/<session_id>/` with path-traversal guards, `manifest.json` metadata tracking, and startup stale-dir cleanup (`prune_stale_visual_sessions()`).
  - `visual_orchestrator.py`: Failure-isolated async visual coordinator wired downstream of Existing RAG (`/ask`, `/ask/stream` `_stream_pipeline`), Intelligent RAG (`/ask`, `/ask/stream` `_stream_intelligent_pipeline`), and Comparison Mode (`/compare`).
- **Backend Visual API (`backend/app/routes/visuals.py`, `backend/app/main.py`)**: Exposed `POST /visuals/generate`, `GET /visuals/status/{request_id}`, `GET /visuals/generated/{visual_id}` (with session ownership check), `GET /visuals/{visual_id}`, and `GET /visuals/usage/summary`.
- **Frontend Visual UI (`frontend/src/components/chat/visual-representation.tsx`, `chat-message.tsx`, `comparison-view.tsx`, `chat-container.tsx`, `use-chat.ts`, `chat-state.ts`, `api.ts`, `sse-parser.ts`)**: Added Visuals mode cycle (`Auto`/`Always`/`Off`), async status polling without duplicate requests, accurate chart + FLUX artwork display, verified factual overlay strip, full-screen preview modal, `Download PNG` canvas export, and isolated `[Retry Visual]`.
- **Verification**:
  - Backend: `backend\.venv\Scripts\python.exe -m unittest discover -s tests -v` -> **46/46 PASS** (including `test_visual_generation.py`).
  - Frontend: `node --test --experimental-strip-types tests\sse-resilience.test.ts` (**8/8 PASS**), `npm run typecheck` (PASS), `npm run lint` (PASS, 0 warnings), `npm run build` (Vite production build PASS).

## Remaining Work & Blockers

- Live Cloudflare check returned HTTP `404` (`invalid_account_or_model`) because `CLOUDFLARE_ACCOUNT_ID` in `backend/.env` is currently 15 chars (`hex32=False`) and `CLOUDFLARE_API_TOKEN` is 14 chars (placeholder values rather than a real 32-hex Cloudflare Account ID + Workers AI API Token). RAG pipeline and failure isolation remain verified.

## Next Exact Task

- Replace `CLOUDFLARE_ACCOUNT_ID` (32-hex Account ID) and `CLOUDFLARE_API_TOKEN` (Workers AI Read/Run token) in `backend/.env` and verify live FLUX.1 Schnell image generation from the chat UI.
