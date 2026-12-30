import asyncio
import io
import wave
import httpx
import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.providers import Evon, Gnani, ProviderError, SAMPLES
from app.service import collection_question
from tests.test_prisma import wav
from tests.test_workflow import login


def test_reuse_http_and_only_cache_standard_questions(tmp_path):
    calls = []
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as audio:
        audio.setparams((1, 2, 8000, 0, "NONE", ""))
        audio.writeframes(bytes(16000))
    reply = buffer.getvalue()

    def handle(req):
        calls.append(req.url.path)
        if req.url.path.endswith('/stt/v3'):
            return httpx.Response(200, json={'success': True, 'model': 'prisma-v3.0',
                                           'transcript': SAMPLES['en-IN']['schedule']})
        assert req.url.path.endswith('/tts/inference')
        return httpx.Response(200, content=reply)

    settings = Settings(database=tmp_path/'demo.db', llm_mode='evon', gnani_api_key='fake')
    speech = Gnani(settings, httpx.MockTransport(handle))
    planner = Evon(settings, httpx.MockTransport(handle))
    with TestClient(create_app(settings, planner=planner, gnani=speech)) as client:
        pool = speech._pool
        assert pool and not pool.is_closed
        sid, headers = login(client)
        url = f'/sessions/{sid}'
        result = client.post(url+'/audio', headers=headers, files={'file': ('speech.wav', wav())})
        assert result.json()['tasks'][0]['id'] == 'task-01'
        assert 'turn;dur=' in result.headers['Server-Timing']
        assert calls == ['/stt/v3']
        question = collection_question('blood_pressure','en-IN')
        for text, expected in [(question,'miss'),(question,'hit'),('Reena 118/78','miss'),('Reena 118/78','miss')]:
            r = client.post(url+'/speech',headers=headers,json={'text':text})
            assert r.status_code == 200, r.text
            assert r.headers['X-Prompt-Cache'] == expected
            assert r.content == reply
        assert len(calls) == 4 and speech._pool is pool
    assert pool.is_closed and speech._pool is None and planner._pool is None


def test_partial_speech_never_reaches_playback():
    provider = Gnani(Settings(gnani_api_key='fake'), httpx.MockTransport(
        lambda req: httpx.Response(200, content=wav()[:-200])))
    with pytest.raises(ProviderError):
        asyncio.run(provider.synthesize('Test', 'en-IN', sample_rate=16000))
