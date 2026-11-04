# Gnani speech integration

## Recognition

The provider explicitly sends `model=prisma-v3.0` to `POST /stt/v3`.
Multilingual hints include Hindi, English and Gujarati, with the worker's selected
language first. Detected-language metadata does not change the session reply
language. `format=transcribe` retains numeric formatting for household and
measurement validation.

Only audio and transcription settings are sent to the STT endpoint. Patient
rosters, clinical histories and name-bias lists are not added to recognition
requests. No post-transcription name substitutions are performed.

## Validation and retries

- WAV uploads must be mono, 16-bit PCM and no longer than 30 seconds.
- Browser recording stops at approximately 28 seconds.
- A successful recognition response must identify the requested model.
- Empty speech prompts a localized retry without invoking the planner.
- Truncated speech cannot confirm, create or update a visit.
- Existing drafts remain intact during recognition retries.
- Provider failures surface an error; no silent model downgrade is performed.

```dotenv
ASHA_STT_MODEL=prisma-v3.0
ASHA_STT_LANGUAGE_MODE=multilingual
ASHA_TTS_MODEL=timbre-v3.0
ASHA_TTS_VOICE_V3=Chetana
```

`auto` uses `indic-auto`; `fixed` sends only the selected language. The optional
legacy `prisma-v2.5` setting uses a single language hint.

## Spoken replies

Gnani Timbre v3.0 generates replies in the selected session language. Dates use
readable month names. Hindi and English measurement values are expanded into
spoken words without changing the stored numeric values. BP and weight are read
back twice before a visit is confirmed.

The adapter finalizes WAV length fields when the provider returns a streaming WAV
header, allowing normal playback and duration checks. Audio-provider credentials
remain server-side.

## Audio capture

The browser requests echo cancellation and noise suppression. Voice activity
detection ends a spoken turn after a pause, and recording pauses during reply
playback. Capture ends when a report is confirmed or cancelled, when the worker
ends the conversation, or when capture is interrupted.

The prototype uses turn-based REST requests. The realtime streaming endpoint and
its VAD controls are separate integrations. Field noise robustness has not been
established; [testing and evaluation](testing.md) describes the synthetic checks.

## References

- [Gnani STT REST](https://docs.gnani.ai/api/STT/speech-to-text)
- [Gnani realtime streaming](https://docs.gnani.ai/api/STT/stt-websocket)
- [Gnani TTS REST](https://docs.gnani.ai/api/TTS/tts-inference)
- [Gnani audio tags](https://docs.gnani.ai/api/TTS/tts-audio-tags)
