# STATE.md

**C8** | **2026-12-13** | **Supabase Auth + PostgreSQL Custom Slash Commands + Live Autocomplete complete** | BE `unittest` 73/73 PASS + FE `tsc`/`eslint` (`--max-warnings 0`)/`vite build` PASS + Node tests 12/12 PASS | on `main`

## Done

- **Supabase SQL Migration (`supabase/migrations/001_create_custom_commands.sql`)**: Created `public.custom_commands` UUID/JSONB table with unique `(user_id, name)` constraint, category & name checks, `updated_at` trigger, and 4 owner-only RLS policies (`auth.uid() = user_id`).
- **Backend Commands & Auth (`backend/app/commands/`, `backend/app/routes/auth.py`, `backend/app/routes/commands.py`, `backend/app/routes/chat.py`, `backend/app/services/llm_service.py`)**: Implemented Supabase GoTrue Auth + PostgREST repository forwarding user JWTs (never exposing `SUPABASE_SERVICE_ROLE_KEY`), 8 editable built-in commands, variable/placeholder resolution, JSON import/export with conflict handling, and full integration across Pipeline 1, Pipeline 2, SSE streaming, `/compare`, and pure-prompt (`include_uploaded_docs=False`) workflows.
- **Frontend Autocomplete & Command Manager (`frontend/src/components/commands/`, `chat-input.tsx`, `chat-container.tsx`, `chat-message.tsx`, `hooks/use-commands.ts`, `lib/command-parser.ts`, `lib/auth-session.ts`, `lib/guest-commands.ts`)**: Added instant `/` autocomplete dropdown, Create/Edit/Preview/Import/Export/Manage modals, Supabase Auth dialog with Guest-to-Cloud import confirmation, and variable prompt dialog.
- **Verification**:
  - `backend\.venv\Scripts\python.exe -m unittest discover -s tests -v`: **73/73 PASS** in 12.310s (including `test_custom_commands_supabase.py` 9/9 PASS).
  - `frontend`: `npm run typecheck`, `npm run lint` (`--max-warnings 0`), `npm run build` (`vite build`), and `node --test --experimental-strip-types tests\sse-resilience.test.ts tests\command-parser.test.ts` (**12/12 PASS**).

## Remaining Work & Blockers

- Live Supabase cloud sync awaits user-supplied `SUPABASE_URL` and `SUPABASE_ANON_KEY` in `backend/.env` and executing `supabase/migrations/001_create_custom_commands.sql` in the Supabase SQL Editor.

## Next Exact Task

- Add `SUPABASE_URL` and `SUPABASE_ANON_KEY` to `backend/.env`, run `supabase/migrations/001_create_custom_commands.sql` in Supabase SQL Editor, and test live cloud sync in the browser.
