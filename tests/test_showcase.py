from datetime import date, timedelta
import asyncio
import io
import json
import wave

import httpx
import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.db import Store
from app.main import create_app
from app.network_demo import seed_network_demo
from app.providers import Gnani
from app.showcase_data import SHOWCASE, seed_showcase
from tests.test_workflow import login


def test_month_history_future_schedule_idempotency_and_preservation(tmp_path):
    store = Store(tmp_path / 'showcase.sqlite3')
    seed_network_demo(store)
    original = {t: store.rows('SELECT * FROM '+t) for t in ('patients', 'visits', 'tasks', 'flags')}
    day = date(2026, 11, 3)
    seed_showcase(store, day)
    assert not any(seed_showcase(store, day).values())
    assert not any(seed_network_demo(store).values())
    assert len(store.rows('SELECT * FROM workers')) == 180
    assert store.rows("SELECT name,village FROM workers WHERE id='asha-178'") == [{'name': 'Hema', 'village': 'Demo Ramgarh'}]
    for table, rows in original.items():
        current = {r['id']: r for r in store.rows('SELECT * FROM '+table)}
        assert all(current[r['id']] == r for r in rows)
    for wid, name, *_ in SHOWCASE:
        assert store.rows('SELECT name FROM workers WHERE id=?', (wid,))[0]['name'] == name
        visits = store.rows("SELECT v.*,p.birth_date FROM visits v LEFT JOIN patient_profiles p ON p.patient_id=v.patient_id WHERE worker_id=? AND v.id LIKE 'showcase-v1-%'", (wid,))
        dates = [date.fromisoformat(json.loads(v['payload'])['visit_date']) for v in visits]
        assert min(dates) == day - timedelta(days=30)
        assert max(dates) < day
        assert all(str(json.loads(v['payload'])['visit_date']) >= v['birth_date'] for v in visits)
        tasks = store.rows("SELECT * FROM tasks WHERE worker_id=? AND id LIKE 'showcase-v1-%' AND status='pending'", (wid,))
        assert min(t['due_date'] for t in tasks) == str(day)
        assert max(t['due_date'] for t in tasks) >= str(day + timedelta(days=10))
        assert max(t['due_date'] for t in tasks) <= str(day + timedelta(days=14))


def test_complete_worker_history_cannot_read_other_workers(tmp_path):
    app = create_app(Settings(database=tmp_path / 'scoped.sqlite3', llm_mode='fixture'))
    seed_network_demo(app.state.store)
    seed_showcase(app.state.store)
    client = TestClient(app)
    sid, headers = login(client, 'en-IN', 'asha-178')
    base = f'/sessions/{sid}/patients/'
    rows = client.get(base+'showcase-v1-asha-178/visits', headers=headers).json()
    assert len(rows) == 4
    assert all(v['worker_id'] == 'asha-178' for v in rows)
    assert client.get(base+'showcase-v1-asha-179/visits', headers=headers).status_code == 404
    assert client.get(base+'showcase-v1-asha-178/visits').status_code in (401, 403)
    assert client.get('/phone').status_code == 200
    assert client.get('/health').json()['phone_bridge_connected'] is False


@pytest.mark.parametrize('model,voice,rate', [('timbre-v2.5', 'Nalini', 8000), ('timbre-v3.0', 'Chetana', 8000), ('timbre-v3.0', 'Shivani', 48000)])
def test_timbre_model_voice_and_real_wav_format(model, voice, rate):
    output=io.BytesIO()
    with wave.open(output,'wb') as wav:
        wav.setnchannels(1); wav.setsampwidth(2); wav.setframerate(rate)
        wav.writeframes(b'\0\0'*rate)
    def handle(request):
        body=json.loads(request.content)
        assert body['model']==model and body['voice']==voice
        assert body['audio_config']['sample_rate']==rate
        assert 'October' not in body['text']
        return httpx.Response(200,content=output.getvalue())
    speech=Gnani(Settings(gnani_api_key='test',tts_model=model),httpx.MockTransport(handle))
    kwargs={'voice': voice} if voice=='Shivani' else {}
    audio=asyncio.run(speech.synthesize('नमस्ते।','hi-IN',sample_rate=rate,**kwargs))
    with wave.open(io.BytesIO(audio),'rb') as wav:
        assert wav.getframerate()==rate and wav.getnframes()==rate
