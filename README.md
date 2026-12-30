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

## Try a visit

Hema asks who she should visit today. She reports Reena’s blood pressure and weight, listens to both measurements twice and confirms the draft. A correction revises the draft before it is saved. In Madhuri’s case, the confirmed infant concern appears above older routine reports in the ANM queue.

- **ASHA workspace** — Ask about assigned households, dates, past measurements and follow-ups in Hindi, Gujarati or English. Continue a dated history query with “And her weight?” or start a guided visit.
- **ANM workspace** — Review the worker’s supporting words, open the patient history, add a note or mark a follow-up. Open serious concerns appear first. Other reports move up for repeated visits, overdue tasks and waiting time.
- **Village trends** — Compare distinct people with reported concerns by village and care group over two adjacent seven-day windows. Counts include reviewed reports and do not establish disease incidence.

The optional network seed creates 180 fictional worker accounts. The showcase adds a month of history and future visits for Hema in Ramgarh, Rekha in Sonapur and Madhuri in Ambapara.

## Local setup

Use Python 3.11 or later. From a fresh checkout, run

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[dev]'
cp .env.example .env
python -m scripts.seed_network_demo
python -m scripts.seed_showcase
python -m uvicorn app.main:app --host 127.0.0.1 --port 8080 --reload --reload-dir app
```

| Local page | What to try |
| --- | --- |
| [ASHA](http://127.0.0.1:8080/asha) | Worker PIN `1234`. Use the sample prompts in fixture mode. |
| [ANM](http://127.0.0.1:8080/anm) | Supervisor PIN `5678`. Filter by worker or village and open **Review first**. |
| [Call simulator](http://127.0.0.1:8080/phone) | Browser microphone, prerecorded turn or WAV upload. No carrier is connected. |
| [Interactive walkthrough](http://127.0.0.1:8080/demo) | Three isolated cases. Confirm or discard a sample, then simulate review. |

The walkthrough runs entirely in the browser. The recordings are optional and excluded from Git. To generate them locally with a configured Gnani key, run `python -m scripts.generate_demo_audio`. This consumes speech credits. To refresh seeded dates later, run `python -m scripts.refresh_demo_dates` after seeding both datasets. The script first backs up the database.

## Voice and records

The default `fixture` mode supports exact sample phrases from [the examples endpoint](http://127.0.0.1:8080/examples). To use live voice, set `ASHA_LLM_MODE=evon` and supply `ASHA_GNANI_API_KEY` in the local `.env`, then restart the server. The same key is used for Prisma v3.0 speech recognition, Evon 3.5 interpretation and Timbre speech synthesis. The example configuration selects Timbre v3.0.

The original film used local Qwen2.5-32B-Instruct-AWQ. An OpenAI-compatible server can still be selected with `ASHA_LLM_MODE=openai` and the corresponding model and endpoint settings. The film and pitch document the original build.

FastAPI validates structured plans and queries worker-scoped SQLite records. Only confirmation saves a visit and creates review entries. If interpretation fails, limited local commands cover common schedule questions, expected numeric BP and weight answers and straightforward confirmations or cancellations. Unsupported updates leave the draft unchanged. Speech recognition and synthesis still require connectivity.

## Hands-free use and latency

Hands-free listening stops after saving by default. Select **Keep listening after saving for another visit** before starting to continue after a confirmed save. Cancellation, ending the session and idle timeout still stop the microphone.

Short answers use a 1.05-second silence threshold and longer speech uses 1.3 seconds. The browser trims trailing silence before uploading a complete WAV turn. The server reuses connections and caches only standard collection questions in memory. Exact schedule requests and clear numeric replies to the active measurement question can skip remote intent extraction.

The audio endpoint reports recognition and turn-processing durations in the `Server-Timing` response header. The speech endpoint reports generation time and `X-Prompt-Cache`. The live latency check measures from sample upload through receipt of the reply audio. It excludes recording time, silence detection and playback.

## Verification

```bash
python -m pytest -q
node --test tests/*.cjs
```

Optional live checks use fictional inputs and API credits.

```bash
python -m scripts.check_gnani_stack
python -m scripts.check_voice_latency --reports
python -m scripts.check_evon --all --paraphrase --controls
```

## Scope

Use fictional data only. Shared demo PINs are for local testing. Keep the API key, database and generated recordings private. Live voice sends speech and relevant text to the configured providers. The priority cues support human review and have not been clinically validated. There is no government integration, diagnosis, prescription or automatic dispatch.
