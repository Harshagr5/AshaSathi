# Demonstration walkthrough

[Watch the 2:59 demonstration](https://youtu.be/5LWMl5ip8Eg).
The film uses synthetic patient records and Gnani-generated character voices.
It shows real prototype responses in an edited walkthrough, with processing waits
removed. The phone transport is explicitly simulated.

## Demo accounts

| Worker | ID | Village | Language | Example person |
|---|---|---|---|---|
| Hema | asha-178 | Ramgarh | Hindi | Reena, house 8, pregnancy |
| Rekha | asha-179 | Sonapur | Gujarati | Kavya, house 5, pregnancy |
| Madhuri | asha-180 | Ambapara | Hindi | Aarush, house 7, infant |

The demonstration network contains 180 fictional worker accounts. Network and
showcase seeding populate assigned people, past visits and upcoming appointments.

## Prepare a local dataset

After installing dependencies and configuring `.env`, run:

```bash
python -m scripts.seed_network_demo
python -m scripts.seed_showcase
python -m uvicorn app.main:app --host 127.0.0.1 --port 8080 --reload --reload-dir app
```

The seed commands create a local backup before adding records. Stable identifiers
prevent repeated seeding from duplicating entries. Showcase history and future
appointments are relative to the India calendar date at initial seeding.

The local ASHA PIN is `1234`; the ANM PIN is `5678`. These are fictional local
demo credentials. Live speech requires a Gnani key, and free-form understanding
requires the configured Qwen endpoint.

## Demonstrated workflows

**Hindi schedule inquiry.** Hema asks which pregnancy visits are due today.
The response retrieves her assigned appointment rather than a different worker's
roster.

**Pregnancy visit with measurements.** Reena's previous record contains BP 120/80
and weight 58 kg. Hema reports BP 118/78 and weight 59 kg for the new visit. The
interface compares the records and reads the new values twice. Spoken confirmation
saves the draft.

**Gujarati visit addition.** Rekha reports a visit to Kavya's house 5, hears a
Gujarati readback and confirms the details to save.

**Concern and review.** Madhuri reports an infant feeding concern. Confirmation
saves the reported evidence for ANM review. The supervisor can record a review
outcome and follow-up note.

## Call simulation

The `/phone` page provides worker selection, hands-free turns and optional
prerecorded fictional examples. The Call button starts browser microphone capture;
spoken-turn detection handles subsequent turns. Presentation view hides setup and
audio-example controls while retaining the call-simulation label.

Optional prerecorded examples can be generated locally:

```bash
python -m scripts.generate_demo_audio
```

Real carrier integration would allow an ordinary handset to access the service
through voice coverage without handset mobile data. No carrier or telephone number
is connected in this prototype. Server-side connectivity remains necessary.
