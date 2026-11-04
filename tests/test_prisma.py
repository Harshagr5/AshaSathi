import asyncio
import io
import json
import wave
from email import policy
from email.parser import BytesParser

import httpx
import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.models import Plan
from app.providers import Gnani, ProviderError, SAMPLES
from tests.test_workflow import login


def wav(seconds=1):
    output = io.BytesIO()
    with wave.open(output, 'wb') as target:
        target.setnchannels(1)
        target.setsampwidth(2)
        target.setframerate(16000)
        target.writeframes(b'\x00\x00' * int(seconds * 16000))
    return output.getvalue()


def multipart(request):
    message = BytesParser(policy=policy.default).parsebytes(
        ('Content-Type: ' + request.headers['content-type'] + '\r\n\r\n').encode() + request.content)
    return {part.get_param('name', header='content-disposition'): part.get_payload(decode=True) for part in message.iter_parts()}


@pytest.mark.parametrize('language', ['hi-IN', 'en-IN', 'gu-IN'])
def test_explicit_v3_with_all_three_hints_numeric_output_and_no_extra_context(language):
    def handle(request):
        fields = multipart(request)
        assert fields['model'] == b'prisma-v3.0'
        assert fields['format'] == b'transcribe'
        languages = fields['language_code'].decode().split(',')
        assert languages[0] == language
        assert set(languages) == {'hi-IN', 'en-IN', 'gu-IN'}
        assert set(fields) == {'model', 'format', 'language_code', 'audio_file'}
        return httpx.Response(200, json={'success': True, 'model': 'prisma-v3.0',
            'transcript': 'रीना house 14, BP 120/80, वजन 58 किलो।', 'detected_language_code': 'hi-IN'})
    result = asyncio.run(Gnani(Settings(gnani_api_key='test'), httpx.MockTransport(handle)).recognize(wav(), 'turn.wav', language))
    assert result['transcript'] == 'रीना house 14, BP 120/80, वजन 58 किलो।'
    assert result['detected_language_code'] == 'hi-IN' and result['truncated'] is False


@pytest.mark.parametrize('model,mode,expected', [
    ('prisma-v3.0', 'auto', 'indic-auto'),
    ('prisma-v3.0', 'fixed', 'gu-IN'),
    ('prisma-v2.5', 'multilingual', 'gu-IN'),
])
def test_configurable_language_mode_and_explicit_legacy_selection(model, mode, expected):
    def handle(request):
        fields = multipart(request)
        assert fields['model'].decode() == model and fields['language_code'].decode() == expected
        return httpx.Response(200, json={'success': True, 'model': model, 'transcript': 'હા સાચું છે'})
    speech = Gnani(Settings(gnani_api_key='test', stt_model=model, stt_language_mode=mode), httpx.MockTransport(handle))
    assert asyncio.run(speech.transcribe(wav(), 'turn.wav', 'gu-IN')) == 'હા સાચું છે'


@pytest.mark.parametrize('payload', [
    {'success': True, 'transcript': {'hi-IN': 'text'}, 'model': 'prisma-v3.0'},
    {'success': False, 'transcript': 'सही है', 'model': 'prisma-v3.0'},
    {'success': True, 'transcript': 'सही है', 'model': 'prisma-v2.5'},
    {'success': True, 'transcript': 'सही है'},
    {'success': True, 'transcript': 'सही है', 'model': 'prisma-v3.0', 'truncated': 'false'},
])
def test_malformed_or_wrong_model_response_is_rejected(payload):
    speech = Gnani(Settings(gnani_api_key='test'), httpx.MockTransport(lambda req: httpx.Response(200, json=payload)))
    with pytest.raises(ProviderError):
        asyncio.run(speech.recognize(wav(), 'turn.wav', 'hi-IN'))


@pytest.mark.parametrize('language', ['hi-IN', 'gu-IN', 'en-IN'])
@pytest.mark.parametrize('truncated', [False, True])
def test_empty_or_truncated_audio_never_confirms_or_changes_an_existing_draft(tmp_path, language, truncated):
    payload = {'success': True, 'transcript': 'सही है' if truncated else '', 'truncated': truncated}
    if truncated:
        payload['model'] = 'prisma-v3.0'
    speech = Gnani(Settings(gnani_api_key='test'), httpx.MockTransport(lambda req: httpx.Response(200, json=payload)))
    app = create_app(Settings(database=tmp_path / 'safe.sqlite3', llm_mode='fixture'), gnani=speech)
    client = TestClient(app)
    sid, headers = login(client, language)
    base = f'/sessions/{sid}'
    draft = client.post(base + '/turn', headers=headers, json={'text': SAMPLES[language]['report']}).json()
    original = app.state.service.pending(sid)
    history = app.state.store.conversation(sid)
    class NoPlanner:
        async def plan(self, *args):
            raise AssertionError('An incomplete/no-speech result cannot reach the planner')
    app.state.service.planner = NoPlanner()
    response = client.post(base + '/audio', headers=headers, files={'file': ('turn.wav', wav(), 'audio/wav')})
    assert response.status_code == 200
    result = response.json()
    assert result['state'] == 'clarification' and result['language'] == language
    assert result['speech_issue'] == ('truncated' if truncated else 'no_speech')
    assert result['transcript'] == ''
    assert app.state.service.pending(sid) == original
    assert app.state.store.conversation(sid) == history
    assert len(app.state.store.rows('SELECT * FROM visits')) == 1


def test_mixed_language_transcript_does_not_change_reply_language(tmp_path):
    class Planner:
        async def plan(self, text, context, language, previous):
            assert text == 'Tomorrow का visit schedule बताओ।' and language == 'hi-IN'
            return Plan(intent='schedule')
    speech = Gnani(Settings(gnani_api_key='test'), httpx.MockTransport(lambda req: httpx.Response(200, json={
        'success': True, 'model': 'prisma-v3.0', 'transcript': 'Tomorrow का visit schedule बताओ।', 'detected_language_code': 'en-IN'})))
    app = create_app(Settings(database=tmp_path / 'mixed.sqlite3'), planner=Planner(), gnani=speech)
    client = TestClient(app)
    sid, headers = login(client, 'hi-IN')
    result = client.post(f'/sessions/{sid}/audio', headers=headers, files={'file': ('turn.wav', wav(), 'audio/wav')}).json()
    assert result['language'] == 'hi-IN'
    assert 'की विजिट' in result['text']
    assert result['speech']['model'] == 'prisma-v3.0'
    assert result['speech']['detected_language_code'] == 'en-IN'


@pytest.mark.parametrize('seconds,status', [(30, 200), (30.01, 422)])
def test_audio_duration_matches_documented_thirty_second_limit(tmp_path, seconds, status):
    class NoSpeech:
        async def transcribe(self, *args):
            assert seconds <= 30
            return ''
    app = create_app(Settings(database=tmp_path / 'length.sqlite3', llm_mode='fixture'), gnani=NoSpeech())
    client = TestClient(app)
    sid, headers = login(client)
    result = client.post(f'/sessions/{sid}/audio', headers=headers, files={'file': ('turn.wav', wav(seconds), 'audio/wav')})
    assert result.status_code == status
