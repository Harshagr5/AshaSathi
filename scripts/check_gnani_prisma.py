"""Explicit live speech check using fictional TTS audio; no Qwen or database writes.

Sends the sample text to Gnani TTS and generated audio to Gnani STT. --noise adds
one reproducible white-noise version per language; it is not a real-world noise
benchmark. API credentials are read privately from .env and never printed.
"""
import argparse
import asyncio
import io
import json
import math
from pathlib import Path
import random
import re
import struct
import sys
import unicodedata
import wave

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import Settings
from app.providers import Gnani, ProviderError


SAMPLES = {
    'hi-IN': 'रीना के घर चौदह पर visit की। BP एक सौ बीस बटा अस्सी है और weight अट्ठावन किलो है।',
    'gu-IN': 'રીનાના ઘર ચૌદ પર visit કરી. BP એકસો વીસ બાય એંસી છે અને weight અઠ્ઠાવન કિલો છે.',
    'en-IN': 'I visited Reena at house fourteen. BP is one hundred twenty over eighty and weight is fifty eight kilograms.',
}


def add_noise(audio, snr_db=15):
    with wave.open(io.BytesIO(audio), 'rb') as source:
        params = source.getparams()
        pcm = source.readframes(source.getnframes())
    if params.sampwidth != 2 or params.nchannels != 1:
        raise ValueError('Use mono 16-bit PCM.')
    samples = struct.unpack('<' + 'h' * (len(pcm) // 2), pcm)
    rms = math.sqrt(sum(x * x for x in samples) / max(1, len(samples)))
    noise_rms = rms / (10 ** (snr_db / 20))
    generator = random.Random(43)
    mixed = [max(-32768, min(32767, round(x + generator.gauss(0, noise_rms)))) for x in samples]
    output = io.BytesIO()
    with wave.open(output, 'wb') as target:
        target.setparams(params)
        target.writeframes(struct.pack('<' + 'h' * len(mixed), *mixed))
    return output.getvalue()


async def run(options):
    settings = Settings().model_copy(update={'stt_model': 'prisma-v3.0', 'stt_language_mode': 'multilingual'})
    if not settings.gnani_api_key:
        print('Set ASHA_GNANI_API_KEY in your local .env first; do not send it in chat.')
        return 1
    speech = Gnani(settings)
    results = []
    for language, text in SAMPLES.items():
        audio = await speech.synthesize(text, language)
        with wave.open(io.BytesIO(audio), 'rb') as source:
            if source.getnframes() / source.getframerate() > 30:
                raise ValueError('Generated sample exceeds the REST duration limit.')
        variants = [('clean', audio)]
        if options.noise:
            variants.append((f'white-noise-{options.snr_db:g}dB', add_noise(audio, options.snr_db)))
        for condition, sample in variants:
            recognized = await speech.recognize(sample, 'fictional-speech.wav', language)
            normalized = ''.join(str(unicodedata.digit(c)) if c.isdigit() else c for c in recognized['transcript'])
            present = set(re.findall(r'\d+', normalized))
            result = {'reply_language': language, 'condition': condition, **recognized,
                      'missing_expected_numbers': sorted({'14', '120', '80', '58'} - present)}
            results.append(result)
            print(json.dumps(result, ensure_ascii=False), flush=True)
    options.output.parent.mkdir(parents=True, exist_ok=True)
    options.output.write_text(json.dumps({'checks': results,
        'note': 'Synthetic speech smoke test. Review names, negations and meaning manually; numeric matches alone are not an accuracy score.'}, ensure_ascii=False, indent=2))
    print(f'Results saved locally to {options.output}. No patient records were changed.')
    return 0 if all(not r['truncated'] and r['transcript'] and not r['missing_expected_numbers'] for r in results) else 2


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--noise', action='store_true')
    parser.add_argument('--snr-db', type=float, default=15)
    parser.add_argument('--output', type=Path, default=Path('work/prisma-v3-speech-check.json'))
    args = parser.parse_args()
    try:
        raise SystemExit(asyncio.run(run(args)))
    except (ProviderError, ValueError) as error:
        print('Live speech check stopped:', str(error))
        cause = error.__cause__
        if cause is not None:
            status = getattr(getattr(cause, 'response', None), 'status_code', None)
            print('Diagnostic:', f'HTTP {status}' if status else type(cause).__name__)
        raise SystemExit(1)
