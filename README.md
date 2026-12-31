# AshaSathi

**A voice assistant for community health visits in Hindi, Gujarati and English.**

AshaSathi helps Accredited Social Health Activists (ASHAs) plan home visits, look up past readings and record what families report. When a worker confirms a concern, an Auxiliary Nurse Midwife (ANM) can see it in the review queue alongside the patient’s history and the worker’s own words.

Built for the Gnani Internship Challenge 2026, the project uses **Gnani Prisma v3.0** for speech recognition, **Evon 3.5** for conversation and **Timbre v3.0** for spoken replies.

**Harsh Agarwal · M.Tech, IIT Delhi**  
**Krish Savaj · M.Tech, IIT Delhi**

![AshaSathi demo](docs/demo-preview.png)

[Watch the demonstration](https://youtu.be/5LWMl5ip8Eg) ·
[Read the one-page pitch](AshaSathi-one-page-pitch-v2.pdf) ·
[Demo walkthrough](docs/demo.md) ·
[Research and sources](docs/submission-research.md) ·
[Technical guide](docs/technical-guide.md)

## A home visit in AshaSathi

Hema checks her schedule before visiting Reena. At the house, she reports that Reena has felt dizzy since yesterday evening, weighs 59 kg and hasn’t had her blood pressure measured. AshaSathi records all three details together. If Hema says only that Reena feels worse, Evon asks what changed.

During readback, Hema corrects the weight to 60 kg. She can say **“वजन गलत है, 60 किलो है”** in Hindi or **“વજન ખોટું છે, ૬૦ કિલો છે”** in Gujarati. AshaSathi repeats the revised weight, keeps the other details and asks for fresh confirmation. Only Hema’s approval saves the visit.

## What each team member sees

- **ASHA workers** can check household assignments, upcoming visits and dated measurements. A follow-up like “And her weight?” carries forward the patient and date from the previous question.
- **ANM supervisors** can see which reports need attention first, read the words behind a flag, open the visit history and record a follow-up. Serious concerns appear first. Repeated reports, overdue tasks and waiting time also affect the order.
- **Village trends** show how many distinct people had a reported concern in each of two consecutive weeks. Supervisors can compare villages and care groups, including reports they have already reviewed.

The demonstration covers 180 fictional worker accounts. Hema in Ramgarh, Rekha in Sonapur and Madhuri in Ambapara each have a month of visit history and upcoming assignments.

## How the conversation works

Evon uses the current draft and a summary of the same patient’s previous visit to choose a follow-up. AshaSathi distinguishes a measurement the worker skipped from a question she has yet to answer. If Evon times out or returns an invalid question, the application supplies a local prompt.

FastAPI validates the proposed changes and limits SQLite queries to the worker’s assigned records. Each correction creates a new draft revision, so approval of an earlier revision cannot save a changed measurement.

The demo uses fictional records and a browser-based call simulator. Live voice processing sends audio and relevant text to Gnani. The ANM queue helps supervisors organize human review. Its priority rules have yet to undergo clinical validation.

<details>
<summary><strong>Developer guide · Local setup, voice configuration and tests</strong></summary>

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

The linked video and pitch cover the original challenge build. The optional OpenAI-compatible backend uses `ASHA_LLM_MODE=openai` with a configured model and endpoint.

If interpretation fails, limited local commands cover common schedule questions, expected numeric BP and weight answers and straightforward confirmations or cancellations. Unsupported updates leave the draft unchanged. Speech recognition and synthesis still require connectivity.

## Hands-free use and latency

Hands-free listening stops after saving by default. Select **Keep listening after saving for another visit** before starting to continue after a confirmed save. Cancellation, ending the session and idle timeout still stop the microphone.

Short answers use a 1.05-second silence threshold and longer speech uses 1.3 seconds. The browser trims trailing silence before uploading a complete WAV turn. The server reuses connections and caches only standard collection questions in memory. Exact schedule requests and clear numeric replies to the active measurement question can skip remote intent extraction.

The audio endpoint reports recognition and turn-processing durations in the `Server-Timing` response header. The speech endpoint reports generation time and `X-Prompt-Cache`. The live latency check measures from sample upload through receipt of the reply audio. It excludes recording time, silence detection and playback.

## Verification

The [voice correction test](http://127.0.0.1:8080/assets/voice-check.html) uses live Gnani audio in Hindi or Gujarati to check a change from 59 to 60 kg, verify the other draft fields and request cancellation. Each run uses API credits and retains a session transcript.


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

</details>
