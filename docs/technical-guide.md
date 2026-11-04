# Architecture and API

AshaSathi is a FastAPI application with a browser interface and a SQLite database.
Gnani handles speech recognition and synthesis. The configured local Qwen endpoint
interprets requests into a validated intent schema.

## Request flow

1. Authenticate an ASHA worker and select Hindi, Gujarati or English.
2. Accept a typed message or a short mono PCM WAV recording.
3. Transcribe audio with Gnani Prisma and pass complete text to the intent planner.
4. Resolve the intent against that worker's assigned people, visits and tasks.
5. Return a schedule/history answer or prepare a draft visit.
6. Read a draft back, including repeated measurement values, and accept corrections.
7. Save the latest revision only after explicit confirmation.
8. Expose confirmed concern evidence in the authenticated ANM review queue.

The model returns structured data rather than executing SQL. The application
validates identities, numerical grounding and supporting evidence before storing
records. Missing names or household details trigger clarification.

## Components

| Component | Responsibility |
|---|---|
| `app/main.py` | HTTP routes, authentication, file validation and frontend serving |
| `app/service.py` | Intent handling, worker scoping, drafts and confirmation transactions |
| `app/providers.py` | Qwen and Gnani adapters, schema constraints and language presentation |
| `app/db.py` | SQLite schema, sessions, records and conversation storage |
| `app/dialogue.py` | Whole-turn confirmation, negation and cancellation recognition |
| `app/date_text.py`, `app/speech_text.py` | Readable dates and spoken measurement values |
| `frontend/dist` | ASHA/ANM interfaces, call simulation and browser audio capture |

## Interfaces

| Route | Purpose |
|---|---|
| `/asha` | Worker login, own area, assigned people, schedules and visit reporting |
| `/anm` | Supervisor overview, village/worker filters and concern review |
| `/phone` | Browser simulation of an ordinary-phone conversation |
| `/docs` | Interactive API documentation |
| `/health` | Service mode, date and configured speech-model metadata |

## API groups

Worker sessions are created at `POST /sessions`. Authenticated worker routes use
`/sessions/{sid}` and include `/records`, `/turn`, `/audio`, `/speech`, `/draft`,
`/conversation`, `/patients/{patient_id}/visits`, and
`/drafts/{draft_id}/confirm`.

ANM sessions are created at `POST /anm/sessions`. Supervisor routes include
`GET /anm/{sid}/overview`, `GET /anm/{sid}/patients/{patient_id}/visits`, and
`POST /anm/{sid}/flags/{flag_id}/review`.

Bearer tokens are scoped to their session and role. Token hashes are stored in
SQLite; sessions expire after eight hours. The application checks record ownership
and role authorization independently of the model.

## Conversation and confirmation

The database retains the current session's conversation. The planner receives a
bounded recent window, the active draft and the assigned record context. A
conservative budget accommodates the configured 8,192-token model context.

Corrections create a new draft revision. Explicit confirmation is serialized in a
transaction and is idempotent. A new patient is inserted with the visit only after
confirmation. Cancellation discards the current pending draft and preserves saved
records. Negated confirmations and cancellations retain the draft.

## Audio and language handling

The browser captures mono audio, detects completed spoken turns and generates
16-bit PCM WAV. Capture pauses during processing and reply playback. Manual
recording and WAV upload are also available. Requests are limited to 30 seconds;
browser recording stops at approximately 28 seconds.

Prisma multilingual hints cover Hindi, English and Gujarati. The selected session
language controls replies. Presentation translations preserve numbers, dates and
source evidence; evidence quotes retain their original wording.

Speech uploads are processed in memory. Drafts and confirmed visits retain their
text transcript. API keys stay server-side; `.env`, databases and generated media
are excluded from the source repository.

## Configuration and scope

`.env.example` documents the configuration variables. `fixture` mode supports
exact scripted inputs for local tests. `openai` mode selects the private Qwen
endpoint through an OpenAI-compatible protocol. The running reasoning model is
Qwen2.5-32B-Instruct-AWQ.

The prototype uses synthetic data and local demo PINs. Carrier authentication,
real telephone connectivity, government-system integration and production
operations remain future work. Clinical decisions remain with health professionals.

See [GPU setup](gpu-setup.md), [speech integration](prisma-v3.md),
[testing](testing.md), and the [demo walkthrough](demo.md).
