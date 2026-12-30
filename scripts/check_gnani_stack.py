"""Exercise the three configured Gnani services using only fictional inputs."""
import asyncio
import io
import math
import struct
import wave

import httpx

from app.config import Settings
from app.providers import Gnani, ProviderError
from scripts.check_evon import check


def tone():
    buffer = io.BytesIO()
    with wave.open(buffer, 'wb') as wav:
        wav.setparams((1, 2, 16000, 0, 'NONE', 'NONE'))
        wav.writeframes(b''.join(struct.pack('<h', int(3000 * math.sin(i * 0.15))) for i in range(16000)))
    return buffer.getvalue()


async def main():
    settings = Settings(llm_mode='evon')
    if not settings.gnani_api_key:
        raise SystemExit('Missing ASHA_GNANI_API_KEY')
    speech = Gnani(settings)
    audio = None
    failed = False
    for name in ('TTS', 'STT', 'Evon'):
        try:
            if name == 'TTS':
                audio = await speech.synthesize('आज मुझे किसके घर जाना है?', 'hi-IN', sample_rate=16000)
                print('TTS PASS', len(audio), 'bytes', flush=True)
            elif name == 'STT':
                transcript = await speech.transcribe(audio or tone(), 'check.wav', 'hi-IN')
                if not audio or not transcript.strip():
                    raise RuntimeError('Need a successful speech sample for verification.')
                print('STT PASS', transcript, flush=True)
            else:
                await check('hi-IN')
        except (ProviderError, RuntimeError, httpx.HTTPError) as exc:
            failed = True
            print(name, 'FAILED', str(exc) if isinstance(exc, RuntimeError) else type(exc).__name__, flush=True)
    return int(failed)


if __name__ == '__main__':
    raise SystemExit(asyncio.run(main()))
