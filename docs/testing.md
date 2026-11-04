# Testing and evaluation

The demonstration build passed 169 backend checks and 24 frontend checks on
3 November 2026. The backend suite uses isolated synthetic databases and mocked
provider contracts. The browser-controller tests run under Node.js without
external packages.

```bash
python -m pytest -q
node --test tests/test_hands_free.cjs tests/test_voice_activity.cjs tests/test_phone.cjs
```

## Coverage

- Session roles, worker ownership and cross-session access boundaries.
- Draft creation, revision checks, corrections and explicit confirmation.
- Idempotent saves, new-patient registration and negated confirmations.
- Schedule dates, service filters and full person history.
- Source-grounded concern evidence and ANM review outcomes.
- Language-specific presentation, readable dates and measurement readback.
- Previous/current measurement comparison for the matching person.
- Speech model selection, WAV validation, empty and truncated transcripts.
- Browser silence detection, audio playback gating, retries and microphone cleanup.
- Synthetic seeding, record preservation, care profiles and newborn visit dates.

## Live integration checks

Live Gnani speech and local Qwen were used for the demonstrated Hindi schedule,
Hindi measurement report, Gujarati visit report, spoken confirmations and concern
review flows. These checks used fictional generated voices and records.

Optional model evaluation runs against an isolated synthetic database:

```bash
python scripts/check_qwen.py
python scripts/check_live_workflow.py
```

Optional speech checks use Gnani-generated fictional utterances:

```bash
python scripts/check_gnani_prisma.py --noise
```

The speech check compares clean audio with reproducible white noise. In the six
small development samples, BP and weight were preserved in all six, while all
checked numeric tokens were preserved in two of six; house-number errors occurred.
This is a synthetic smoke test, not a human telephone-audio accuracy benchmark.

## Evaluation scope

The tests establish the checked prototype behavior. They do not establish clinical
sensitivity, population-scale performance, field accuracy, time savings or improved
health outcomes. Readback, correction and human review remain part of the workflow.
Representative human speech, dialects, background noise, telephony and production
load require further evaluation.
