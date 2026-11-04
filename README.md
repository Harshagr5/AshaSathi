# AshaSathi

**Speak a visit. Check the readback. Confirm to save.**

A voice companion for ASHA workers, built for the Gnani Internship Challenge 2026.
It helps workers record visits and retrieve their schedules in familiar languages,
while reported concerns become visible to ANM supervisors for review.

**Harsh Agarwal · M.Tech, IIT Delhi**  
**Krish Savaj · M.Tech, IIT Delhi**

![AshaSathi demo](docs/demo-preview.png)

[Watch the demonstration](https://youtu.be/5LWMl5ip8Eg) ·
[Read the one-page pitch](AshaSathi-one-page-pitch-v2.pdf) ·
[Demo walkthrough](docs/demo.md) ·
[Research and sources](docs/submission-research.md) ·
[Technical guide](docs/technical-guide.md)

## What the prototype does

- Separate ASHA and ANM workspaces with worker-scoped community records.
- Voice or text reporting, corrections, explicit confirmation and duplicate-save protection.
- Today's visits, upcoming follow-ups and past visit histories.
- Previous and current BP/weight comparison; measurements read back twice before confirmation.
- Evidence-backed concern flags, ANM review notes and follow-up status.
- Hindi, Gujarati and English sessions; the film demonstrates a Hindi inquiry and Gujarati visit addition.
- A clearly labelled ordinary-phone **call simulation** through the same speech and records service.

The filmed dataset contains **180 fictional ASHA accounts across 5 villages**, including
**Hema in Ramgarh**, **Rekha in Sonapur** and **Madhuri in Ambapara**. Their records
include a month of visit history and upcoming visits for pregnancy, infant/child
care, nutrition, immunization support, TB follow-up and other community care.
All patient records and character voices are synthetic.

## Technology

| Component | Implementation |
|---|---|
| Speech recognition | Gnani Prisma v3.0 |
| Structured understanding | Local Qwen2.5-32B-Instruct-AWQ through a private API |
| Spoken replies and film voices | Gnani Timbre v3.0 |
| Backend and storage | FastAPI, Pydantic, SQLite |
| Interface | Browser HTML/CSS/JavaScript, AudioWorklet and voice activity detection |

Gnani's speech APIs support **10 languages**. The current application implements
Hindi, Gujarati and English end to end. Broader language rollout is future work.

A report becomes a draft; the application reads it back and saves only after
confirmation. The LLM produces a validated intent rather than executing SQL.
Concern flags preserve the worker's reported evidence for human review.

## Run locally

Requires Python 3.11+; real speech requires your own Gnani API key. Free-form
understanding requires the configured private Qwen API. No keys, model weights,
working database or session tokens are included in this repository.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[dev]'
cp .env.example .env
```

Edit `.env` locally. For real model inference, set `ASHA_LLM_MODE=openai` and the
private Qwen URL/model/key; this option uses an OpenAI-compatible protocol and does
not send requests to an OpenAI-hosted model. The default `fixture` mode handles
only exact scripted examples and is not real model inference.

Run each command separately:

```bash
python -m scripts.seed_network_demo
python -m scripts.seed_showcase
python -m uvicorn app.main:app --host 127.0.0.1 --port 8080 --reload --reload-dir app
```

Open:

- ASHA workspace: <http://127.0.0.1:8080/asha>
- ANM workspace: <http://127.0.0.1:8080/anm>
- Call simulation: <http://127.0.0.1:8080/phone>

Local fictional demo PINs: ASHA `1234`, ANM `5678`. Shared demo PINs are not a
production authentication design. Keep the server local and use synthetic data.
Generated demo audio remains local. To create the optional fictional prerecorded
examples using your Gnani key, run `python -m scripts.generate_demo_audio`.
Real speech recognition and replies require the configured services.

## Verification

The revised build passed **169 backend and 24 frontend checks**. Real Gnani speech
and local Qwen were used to verify Hindi/Gujarati report, inquiry, confirmation
and review flows. These small checks do not establish field accuracy or clinical outcomes.

```bash
python -m pytest -q
node --test tests/test_hands_free.cjs tests/test_voice_activity.cjs tests/test_phone.cjs
```

See [testing and evaluation](docs/testing.md) for coverage and evaluation scope.

## Prototype scope

The phone view is a **browser call simulation**; no real phone number or carrier
is connected. With a carrier bridge and voice coverage, an ordinary handset would
not need a smartphone or mobile internet. Server-side connectivity remains necessary.

Nationwide government integration, real telephone connectivity, validated regional
disease-signal analytics and field evaluation remain future work. The application
does not diagnose, prescribe or automate clinical decisions. The source intentionally
omits real patient data, personal recordings and private runtime information.
