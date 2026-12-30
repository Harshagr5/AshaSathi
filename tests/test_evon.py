import asyncio
import json

import httpx
import pytest

from app.config import Settings
from app.db import today
from app.providers import Evon, ProviderError


def test_evon_uses_hosted_model_key_and_disables_thinking_for_all_operations():
    requests = []

    def handle(request):
        body = json.loads(request.content)
        requests.append(body)
        assert str(request.url) == 'https://api.vachana.ai/v1/chat/completions'
        assert request.headers['Authorization'] == 'Bearer speech-and-llm-test'
        assert body['model'] == 'evon-v3.5'
        assert body['stream'] is False and body['reasoning_effort'] == 'none'
        name = body['response_format']['json_schema']['name']
        responses = {
            'ashasathi_plan': {'intent': 'report', 'new_patient': {'name': 'Mary', 'household': '8', 'category': 'other'},
                              'visit': {'visit_date': str(today()), 'observations': 'No concerns'}},
            'personal_name_check': {'personal_name': 'Mary', 'clarification': None},
            'draft_reply': {'decision': 'confirm'},
            'localized_record_fields': {'translations': ['कोई परेशानी नहीं']},
        }
        return httpx.Response(200, json={'choices': [{'finish_reason': 'stop',
            'message': {'content': json.dumps(responses[name], ensure_ascii=False)}}]})

    async def run():
        provider = Evon(Settings(llm_mode='evon', gnani_api_key='speech-and-llm-test', llm_api_key='local-only'),
                        transport=httpx.MockTransport(handle))
        result = await provider.plan('New patient Mary at house 8 has no concerns',
            {'patients': [], 'tasks': [], 'visits': [], 'today': str(today())}, 'en-IN')
        assert result.new_patient.name == 'Mary'
        assert await provider.confirms_draft('Yes please save', 'en-IN', {'plan': {}})
        assert await provider.localize(['No concerns'], 'hi-IN') == ['कोई परेशानी नहीं']
    asyncio.run(run())
    assert len(requests) == 4


@pytest.mark.parametrize('reason,content', [('length', '{"intent":"schedule"}'),
    ('content_filter', None), ('stop', None), ('stop', '{broken json')])
def test_incomplete_or_invalid_evon_output_does_not_make_a_plan(reason, content):
    def handle(request):
        return httpx.Response(200, json={'choices': [{'finish_reason': reason, 'message': {'content': content}}]})
    provider = Evon(Settings(llm_mode='evon'), transport=httpx.MockTransport(handle))
    with pytest.raises(ProviderError):
        asyncio.run(provider.plan('My visits?', {'patients': [], 'tasks': [], 'visits': []}, 'en-IN'))


def test_evon_uses_shared_gnani_key():
    provider = Evon(Settings(llm_mode='evon', gnani_api_key='speech', llm_api_key="local"))
    assert provider.settings.llm_api_key == "speech"


@pytest.mark.parametrize('language,text,quote', [
    ('en-IN', 'Her sister hasn’t noticed any change.', 'Her sister hasn’t noticed any change.'),
    ('hi-IN', 'घर पे सब बोल रहे हैं कि सब पहले जैसा है।', 'घर पे सब बोल रहे हैं कि सब पहले जैसा है।'),
    ('gu-IN', 'એમના કહેવા પ્રમાણે બધું સારું છે.', 'એમના કહેવા પ્રમાણે બધું સારું છે.'),
    ('en-IN', 'Do I need to ask her?', ''),
    ('en-IN', 'No fever today', 'fever today'),
    ('hi-IN', 'ठीक', 'कोई परेशानी नहीं'),
])
def test_evon_recovers_only_grounded_findings(language, text, quote):
    def handle(request):
        body = json.loads(request.content)
        name = body['response_format']['json_schema']['name']
        data = json.loads(body['messages'][1]['content'])
        assert data['utterance'] == text
        responses = {
            'ashasathi_plan': {'intent': 'report', 'patient_id': 'p-01',
                               'visit': {'visit_date': str(today()), 'observations': ''}},
            'observation_evidence': {'quote': quote},
        }
        return httpx.Response(200, json={'choices': [{'message': {'content': json.dumps(responses[name])}}]})

    provider = Evon(Settings(llm_mode='evon', gnani_api_key='test'), transport=httpx.MockTransport(handle))
    previous = {'plan': {'patient_id': 'p-01'}, 'asked_field': 'observations', 'transcript': 'Start visit'}
    context = {'patients': [], 'tasks': [], 'visits': [], 'today': str(today())}
    plan = asyncio.run(provider.plan(text, context, language, previous))
    assert plan.visit.observations == (text if quote == text else '')


@pytest.mark.parametrize('action,stage,text', [
    ('confirm', 'awaiting_confirmation', 'હવે save कर दो'),
    ('discard', 'collecting', 'હવે આ draft કાઢી નાખો'),
    ('hold', 'awaiting_confirmation', 'Not yet'),
    ('update', 'collecting', 'She is feeling worse'),
    ('finding', 'collecting', 'परिवार ने कोई नई परेशानी नहीं बताई।'),
    ('blood_pressure', None, 'What was her BP on 2026-11-15?'),
    ('weight_kg', None, 'उस दिन कितने किलो थी वो?'),
])
def test_evon_turn_decision_uses_current_turn_and_stage(action, stage, text):
    def handle(request):
        body = json.loads(request.content)
        assert body['response_format']['json_schema']['name'] == 'turn_decision'
        payload = json.loads(body['messages'][1]['content'])
        assert payload['current_turn'] == text
        assert payload['draft_stage'] == stage
        allowed = body['response_format']['json_schema']['schema']['properties']['action']['enum']
        assert action in allowed
        assert ('confirm' in allowed) == (stage == 'awaiting_confirmation')
        assert ('blood_pressure' in allowed) == (stage is None)
        assert 'transcript' not in payload
        return httpx.Response(200, json={'choices': [{'message': {'content': json.dumps({'action': action})}}]})

    provider = Evon(Settings(llm_mode='evon', gnani_api_key='test'), transport=httpx.MockTransport(handle))
    draft = {'stage': stage, 'asked_field': 'observations' if stage == 'collecting' else None,
             'plan': {'intent': 'report'}} if stage else None
    assert asyncio.run(provider.turn_decision(text, 'hi-IN', draft, {})) == action
