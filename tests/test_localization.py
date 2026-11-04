import asyncio
import json
from datetime import timedelta

import httpx
import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.db import Store, today
from app.demo_data import seed_extended_demo
from app.localization import known_translation, needs_translation
from app.main import create_app
from app.providers import ProviderError, Qwen
from app.service import Service
from tests.test_workflow import FixedPlanner, login


def test_gujarati_danda_and_shared_numeric_punctuation_are_not_hindi_prose():
    assert not needs_translation('બાળકને તાવ નથી। BP 120/80', 'gu-IN')
    assert needs_translation('बच्चे को बुखार है।', 'gu-IN')


@pytest.mark.parametrize('worker', ['asha-01', 'asha-02'])
@pytest.mark.parametrize('language', ['hi-IN', 'gu-IN', 'en-IN'])
@pytest.mark.parametrize('offset,overdue', [(0, False), (1, False), (0, True)])
def test_every_workers_seeded_schedule_uses_selected_language(tmp_path, worker, language, offset, overdue):
    store = Store(tmp_path / 'schedule.sqlite3')
    seed_extended_demo(store)
    context = store.context(worker)
    assert all(known_translation(t['reason'], language) for t in context['tasks'])
    service = Service(store, FixedPlanner({'intent': 'schedule', 'target_date': str(today() + timedelta(days=offset)), 'overdue': overdue}), 'fixture')
    auth = store.session(worker, language)
    session = store.authenticate(auth['session_id'], auth['token'])
    result = asyncio.run(service.turn(session, 'schedule'))
    assert result['tasks']
    assert not needs_translation(result['text'], language)
    for task in result['tasks']:
        assert known_translation(task['reason'], language) in result['text']
        assert task['worker_id'] == worker


def test_custom_records_and_speech_are_localized_without_changing_sources(tmp_path):
    source = 'Bring the card at 10:30; no fever.'
    hindi = '10:30 बजे कार्ड लाएं; बुखार नहीं है।'
    class Translator(FixedPlanner):
        calls = 0
        async def localize(self, texts, language):
            self.calls += 1
            assert texts == [source] and language == 'hi-IN'
            return [hindi]
    class Speech:
        spoken = None
        async def synthesize(self, text, language):
            self.spoken = (text, language)
            return b'RIFF-audio'
    planner = Translator({'intent': 'schedule', 'target_date': str(today())})
    speech = Speech()
    app = create_app(Settings(database=tmp_path / 'custom.sqlite3'), planner=planner, gnani=speech)
    with app.state.store.connect() as db:
        db.execute("UPDATE tasks SET reason=? WHERE id='task-01'", (source,))
    client = TestClient(app)
    sid, headers = login(client, 'hi-IN')
    base = f'/sessions/{sid}'
    response = client.post(base + '/turn', headers=headers, json={'text': 'आज क्या करना है?'}).json()
    assert hindi in response['text'] and source not in response['text']
    records = client.get(base + '/records', headers=headers).json()
    assert next(t for t in records['tasks'] if t['id'] == 'task-01')['reason'] == hindi
    assert app.state.store.rows("SELECT reason FROM tasks WHERE id='task-01'")[0]['reason'] == source
    assert client.post(base + '/speech', headers=headers, json={'text': source}).status_code == 200
    assert speech.spoken == (hindi, 'hi-IN')
    assert planner.calls == 1
    # A new service instance uses the database cache after restart.
    replacement = Service(app.state.store, planner, 'fixture')
    assert asyncio.run(replacement.localize_values([source], 'hi-IN')) == [hindi]
    assert planner.calls == 1


def test_history_translates_notes_and_reasons_but_keeps_evidence(tmp_path):
    store = Store(tmp_path / 'history.sqlite3')
    class Translator:
        async def localize(self, texts, language):
            assert texts == ['No fever. Bring the card at 10:30.']
            return ['बुखार नहीं है। 10:30 बजे कार्ड लाएं।']
    service = Service(store, Translator(), 'openai')
    visit = {'observations': 'No fever. Bring the card at 10:30.', 'next_visit_reason': 'ANC follow-up',
             'flags': [{'reason': 'Child follow-up', 'evidence_quote': 'original quote'}]}
    view = asyncio.run(service.localized_visit(visit, 'hi-IN'))
    assert view['observations'] == 'बुखार नहीं है। 10:30 बजे कार्ड लाएं।'
    assert view['flags'][0]['evidence_quote'] == 'original quote'
    assert visit['observations'] == 'No fever. Bring the card at 10:30.'


@pytest.mark.parametrize('translated', ['10:31 बजे कार्ड लाएं।', 'Bring the card at 10:30.', ''])
def test_localizer_rejects_changed_numbers_wrong_language_and_empty_text(translated):
    def handle(request):
        return httpx.Response(200, json={'choices': [{'message': {'content': json.dumps({'translations': [translated]})}}]})
    qwen = Qwen(Settings(), transport=httpx.MockTransport(handle))
    with pytest.raises(ProviderError):
        asyncio.run(qwen.localize(['Bring the card at 10:30.'], 'hi-IN'))
    assert not qwen.translation_cache


def test_dynamic_translation_preserves_details_and_caches():
    requests = []
    source = 'No fever. BP 120/80. Review on 2027-10-20 at 10:30.'
    translated = 'बुखार नहीं है। BP 120/80। 2027-10-20 को 10:30 बजे समीक्षा है।'
    def handle(request):
        body = json.loads(request.content)
        requests.append(body)
        assert json.loads(body['messages'][-1]['content'])['fields'] == [source]
        return httpx.Response(200, json={'choices': [{'message': {'content': json.dumps({'translations': [translated]})}}]})
    qwen = Qwen(Settings(), transport=httpx.MockTransport(handle))
    assert asyncio.run(qwen.localize([source], 'hi-IN')) == [translated]
    assert asyncio.run(qwen.localize([source], 'hi-IN')) == [translated]
    assert len(requests) == 1
