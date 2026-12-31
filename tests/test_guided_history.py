import json
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.db import encode, today
from app.main import create_app
from app.models import Plan
from tests.test_workflow import login


class ScriptedPlanner:
    def __init__(self, *plans):
        self.plans = list(plans)
        self.previous = []

    async def plan(self, text, context, language, previous=None):
        self.previous.append(previous)
        return Plan.model_validate(self.plans.pop(0))


def report(**fields):
    return {'intent': 'report', 'patient_id': 'p-01', 'visit': {
        'visit_type': 'anc', 'visit_date': str(today()), **fields}}


def setup(tmp_path, *plans, language='en-IN'):
    planner = ScriptedPlanner(*plans)
    settings = Settings(database=tmp_path / 'guided.sqlite3', llm_mode='fixture')
    app = create_app(settings, planner=planner)
    client = TestClient(app)
    sid, headers = login(client, language)
    return app, client, f'/sessions/{sid}', headers, planner


def turn(client, path, headers, text):
    response = client.post(path + '/turn', headers=headers, json={'text': text})
    assert response.status_code == 200, response.text
    return response.json()


@pytest.mark.parametrize('language,answers', [
    ('en-IN', ['Start Reena visit', 'No new concerns', '120/80', '58']),
    ('hi-IN', ['रीना की विजिट शुरू करें', 'कोई नई परेशानी नहीं है', '120/80', '58']),
    ('gu-IN', ['રીનાની મુલાકાત શરૂ કરો', 'કોઈ નવી તકલીફ નથી', '120/80', '58']),
])
def test_guided_questions_persist_and_only_complete_report_can_save(tmp_path, language, answers):
    findings = answers[1]
    plans = [report(), report(observations=findings),
             report(observations=findings, bp_systolic=120, bp_diastolic=80),
             report(observations=findings, bp_systolic=120, bp_diastolic=80, weight_kg=58)]
    app, client, path, headers, planner = setup(tmp_path, *plans, language=language)
    for index, expected in enumerate(['observations', 'blood_pressure', 'weight_kg']):
        reply = turn(client, path, headers, answers[index])
        assert reply['state'] == 'collecting' and reply['asked_field'] == expected
        if index == 0:
            assert turn(client, path, headers, 'confirm')['state'] == 'collecting'
            result = client.post(path + f"/drafts/{reply['draft_id']}/confirm", headers=headers,
                                 json={'revision': reply['revision']})
            assert result.status_code == 409
        restored_client = TestClient(create_app(
            Settings(database=app.state.store.path, llm_mode='fixture'), planner=planner))
        restored = restored_client.get(path + '/draft', headers=headers).json()
        assert restored['stage'] == 'collecting' and restored['asked_field'] == expected
        assert restored['prompt'] == reply['text']
        assert len(app.state.store.rows('SELECT * FROM visits')) == 1
    ready = turn(client, path, headers, answers[3])
    assert ready['state'] == 'awaiting_confirmation'
    assert ready['text'].count('120/80') == 2
    assert planner.previous[-1]['stage'] == 'collecting'
    assert turn(client, path, headers, 'confirm')['state'] == 'confirmed'
    assert len(app.state.store.rows('SELECT * FROM visits')) == 2


def test_unmeasured_is_explicit_and_not_copied_from_old_visit(tmp_path):
    app, client, path, headers, planner = setup(tmp_path,
        report(observations='No new concerns', bp_systolic=118, bp_diastolic=78),
        report(observations='No new concerns', bp_systolic=118, bp_diastolic=78, not_measured=['weight_kg']))
    assert turn(client, path, headers, 'Reena BP 118/78, no new concerns')['asked_field'] == 'weight_kg'
    ready = turn(client, path, headers, 'Weight was not measured')
    assert ready['state'] == 'awaiting_confirmation'
    assert ready['proposed']['visit']['weight_kg'] is None
    assert 'weight' in ready['text']
    turn(client, path, headers, 'confirm')
    saved = app.state.store.rows('SELECT payload FROM visits ORDER BY created DESC')[0]
    assert json.loads(saved['payload'])['not_measured'] == ['weight_kg']


def test_invented_unavailable_status_and_historical_measurement_are_rejected(tmp_path):
    _, client, path, headers, _ = setup(tmp_path,
        report(observations='No new concerns', not_measured=['blood_pressure', 'weight_kg']),
        report(observations='No new concerns', bp_systolic=120, bp_diastolic=80, weight_kg=58))
    assert turn(client, path, headers, 'Reena has no new concerns')['state'] == 'clarification'
    assert turn(client, path, headers, 'Reena has no new concerns')['state'] == 'clarification'
    assert client.get(path + '/draft', headers=headers).json() is None


def add_history(store):
    with store.connect() as db:
        for index in range(8):
            payload = {'visit_type': 'anc', 'visit_date': str(today() - timedelta(days=index + 1)),
                       'observations': f'Visit number {index}', 'bp_systolic': 110 + index,
                       'bp_diastolic': 70, 'weight_kg': 50 + index, 'flags': []}
            db.execute('INSERT INTO visits VALUES(?,?,?,?,?,?)',
                (f'old-{index}', 'asha-01', 'p-01', encode(payload), 'Historical synthetic visit', index))


def test_exact_date_outside_preview_and_pronoun_followup_survive_restart(tmp_path):
    target = str(today() - timedelta(days=8))
    app, client, path, headers, planner = setup(tmp_path,
        {'intent': 'history', 'patient_id': 'p-01', 'target_date': target},
        {'intent': 'history', 'patient_id': 'p-01', 'target_date': target,
         'history': {'field': 'weight_kg'}})
    add_history(app.state.store)
    reply = turn(client, path, headers, f'Reena history on {target}')
    assert reply['visits'][0]['id'] == 'old-7'
    assert '117/70' in reply['text']
    restarted = TestClient(create_app(Settings(database=app.state.store.path, llm_mode='fixture'), planner=planner))
    followup = turn(restarted, path, headers, 'And her weight?')
    assert '57' in followup['text'] and followup['visits'][0]['id'] == 'old-7'


def test_history_date_range_pagination_and_comparison(tmp_path):
    begin, end = str(today() - timedelta(days=8)), str(today() - timedelta(days=1))
    base = {'mode': 'list', 'start_date': begin, 'end_date': end, 'limit': 3}
    app, client, path, headers, planner = setup(tmp_path,
        {'intent': 'history', 'patient_id': 'p-01', 'history': base},
        {'intent': 'history', 'patient_id': 'p-01', 'history': {**base, 'offset': 3}},
        {'intent': 'history', 'patient_id': 'p-01', 'history': {'mode': 'compare', 'field': 'blood_pressure'}})
    add_history(app.state.store)
    first = turn(client, path, headers, f'Reena visits from {begin} to {end}')
    assert first['total'] == 9 and len(first['visits']) == 3 and first['has_more']
    second = turn(client, path, headers, 'Next records')
    assert len(second['visits']) == 3
    assert not {v['id'] for v in first['visits']} & {v['id'] for v in second['visits']}
    comparison = turn(client, path, headers, 'Compare her last two BP readings')
    assert len(comparison['visits']) == 2 and '110/70' in comparison['text'] and '111/70' in comparison['text']


def test_missing_date_never_falls_back_to_latest_and_other_worker_is_denied(tmp_path):
    app, client, path, headers, _ = setup(tmp_path,
        {'intent': 'history', 'patient_id': 'p-01', 'target_date': str(today() - timedelta(days=100))},
        {'intent': 'history', 'patient_id': 'p-04'})
    reply = turn(client, path, headers, 'Reena old visit')
    assert reply['visits'] == [] and reply['total'] == 0
    assert '120/80' not in reply['text']
    denied = client.post(path + '/turn', headers=headers, json={'text': 'Parmar history'})
    assert denied.status_code == 403


def test_multi_patient_schedule_does_not_establish_pronoun_identity(tmp_path):
    app, client, path, headers, _ = setup(tmp_path,
        {'intent': 'schedule'}, {'intent': 'history', 'patient_id': 'p-01'})
    with app.state.store.connect() as db:
        db.execute('UPDATE tasks SET due_date=? WHERE worker_id=?', (str(today()), 'asha-01'))
    turn(client, path, headers, "Today's visits")
    reply = turn(client, path, headers, 'Her last visit?')
    assert reply['state'] == 'clarification'


def test_latest_recorded_measurement_can_search_beyond_latest_visit(tmp_path):
    app, client, path, headers, _ = setup(tmp_path,
        {'intent': 'history', 'patient_id': 'p-01',
         'history': {'field': 'weight_kg', 'recorded_only': True}})
    with app.state.store.connect() as db:
        db.execute('INSERT INTO visits VALUES(?,?,?,?,?,?)', ('no-weight', 'asha-01', 'p-01',
            encode({'visit_date': str(today()), 'observations': 'Weight unavailable', 'flags': []}), 'unavailable', 9999999999))
    reply = turn(client, path, headers, "Reena's latest recorded weight")
    assert reply['visits'][0]['id'] == 'visit-seed-01' and '58' in reply['text']


def test_history_continuation_keeps_filters_and_calculates_next_page(tmp_path):
    start = str(today() - timedelta(days=8))
    end = str(today() - timedelta(days=1))
    app, client, path, headers, _ = setup(tmp_path,
        {'intent': 'history', 'patient_id': 'p-01', 'history': {
            'mode': 'list', 'start_date': start, 'end_date': end, 'limit': 2}},
        {'intent': 'history', 'patient_id': 'p-01', 'history': {'next_page': True}},
        {'intent': 'history', 'patient_id': 'p-01', 'history': {'continue_previous': True, 'field': 'weight_kg'}})
    add_history(app.state.store)
    first = turn(client, path, headers, f'Reena visits {start} to {end}')
    second = turn(client, path, headers, 'Next records')
    followup = turn(client, path, headers, 'And her weight?')
    assert second['history_query']['offset'] == 2
    assert second['history_query']['start_date'] == start
    assert len(second['visits']) == 2
    assert [v['id'] for v in first['visits']] != [v['id'] for v in second['visits']]
    assert [v['id'] for v in followup['visits']] == [v['id'] for v in second['visits']]
    assert 'Reena Devi' in followup['text'] and 'BP' not in followup['text']


def test_continuation_requires_a_prior_query_and_cancel_clears_patient_focus(tmp_path):
    app, client, path, headers, _ = setup(tmp_path,
        {'intent': 'history', 'patient_id': 'p-01', 'history': {'next_page': True}},
        {'intent': 'history', 'patient_id': 'p-01'},
        {'intent': 'history', 'patient_id': 'p-01'})
    assert turn(client, path, headers, 'Reena next history page')['state'] == 'clarification'
    assert turn(client, path, headers, 'Reena last visit')['state'] == 'answer'
    turn(client, path, headers, 'cancel')
    assert turn(client, path, headers, 'Her last visit')['state'] == 'clarification'


def test_partial_bp_asks_for_missing_component_before_confirmation(tmp_path):
    _, client, path, headers, _ = setup(tmp_path,
        report(observations='No concerns', bp_systolic=120, weight_kg=58),
        report(observations='No concerns', bp_systolic=120, bp_diastolic=80, weight_kg=58))
    reply = turn(client, path, headers, 'Reena weight 58, upper BP 120, no concerns')
    assert reply['asked_field'] == 'bp_diastolic'
    ready = turn(client, path, headers, '80')
    assert ready['state'] == 'awaiting_confirmation'
    assert ready['proposed']['visit']['bp_systolic'] == 120


def test_cancel_collecting_report_keeps_no_partial_visit(tmp_path):
    app, client, path, headers, _ = setup(tmp_path, report())
    draft = turn(client, path, headers, 'Start Reena visit')
    assert draft['state'] == 'collecting'
    assert turn(client, path, headers, 'cancel')['state'] == 'cancelled'
    response = client.post(path + f"/drafts/{draft['draft_id']}/confirm", headers=headers, json={'revision': 1})
    assert response.status_code == 409
    assert len(app.state.store.rows('SELECT * FROM visits')) == 1


def test_short_answer_keeps_fields_omitted_by_the_model(tmp_path):
    app, client, path, headers, _ = setup(tmp_path,
        report(observations='No concerns', bp_systolic=120, bp_diastolic=80),
        {'intent': 'report', 'patient_id': 'p-01', 'visit': {'visit_date': str(today()), 'weight_kg': 58}})
    turn(client, path, headers, 'Reena BP 120/80 and no concerns')
    reply = turn(client, path, headers, '58')
    visit = reply['proposed']['visit']
    assert reply['state'] == 'awaiting_confirmation'
    assert visit['observations'] == 'No concerns' and visit['bp_systolic'] == 120


def test_legacy_pending_draft_is_migrated_and_still_confirmable(tmp_path):
    from app.db import Store
    import sqlite3

    app, client, path, headers, _ = setup(tmp_path)
    sid = path.split('/')[-1]
    database = app.state.store.path
    old_plan = report(observations='Reena visit', bp_systolic=120, bp_diastolic=80)
    with sqlite3.connect(database) as db:
        db.execute('ALTER TABLE drafts DROP COLUMN stage')
        db.execute('ALTER TABLE drafts DROP COLUMN asked_field')
        db.execute('INSERT INTO drafts VALUES(?,?,?,?,?,?)',
            ('legacy', sid, 1, encode(old_plan), 'Reena BP 120/80', 'pending'))
    Store(database)
    restarted = TestClient(create_app(Settings(database=database, llm_mode='fixture')))
    draft = restarted.get(path + '/draft', headers=headers).json()
    assert draft['stage'] == 'awaiting_confirmation'
    assert restarted.post(path + '/drafts/legacy/confirm', headers=headers, json={'revision': 1}).status_code == 200


def test_new_person_focus_is_established_after_confirmation(tmp_path):
    app, client, path, headers, planner = setup(tmp_path,
        {'intent': 'report', 'new_patient': {'name': 'Mary', 'household': '8', 'category': 'other'},
         'visit': {'observations': 'No concerns'}})
    ready = turn(client, path, headers, 'New patient Mary at house 8, no concerns')
    assert ready['state'] == 'awaiting_confirmation'
    turn(client, path, headers, 'confirm')
    patient = app.state.store.rows("SELECT id FROM patients WHERE name='Mary'")[0]['id']
    planner.plans.append({'intent': 'history', 'patient_id': patient})
    answer = turn(client, path, headers, 'Her last visit?')
    assert answer['state'] == 'answer' and answer['patient_id'] == patient


@pytest.mark.parametrize('language,question,followup', [
    ('hi-IN', 'रीना का {} का बीपी बताओ।', 'और उसी दिन उसका वजन कितना था?'),
    ('en-IN', "What was Reena's BP on {}?", 'And her weight on that same day?'),
    ('gu-IN', '{}ના રોજ રીનાનું બીપી કેટલું હતું?', 'અને તે જ દિવસે તેમનું વજન કેટલું હતું?'),
])
def test_dated_read_after_save_never_creates_second_report(tmp_path, language, question, followup):
    app, client, path, headers, planner = setup(tmp_path, report(observations='Routine', bp_systolic=118,
        bp_diastolic=78, weight_kg=59), language=language)
    add_history(app.state.store)
    turn(client, path, headers, 'Reena BP 118/78 weight 59 Routine')
    turn(client, path, headers, 'confirm')
    day = str(today() - timedelta(days=8))
    planner.plans.extend([
        {'intent': 'history', 'patient_id': 'p-01', 'target_date': day, 'history': {'field': 'blood_pressure'}},
        {'intent': 'history', 'patient_id': 'p-01', 'history': {'field': 'weight_kg', 'continue_previous': True}},
    ])
    for query, value in [(question.format(day), '117/70'), (followup, '57')]:
        result = turn(client, path, headers, query)
        assert result['visits'][0]['id'] == 'old-7' and value in result['text']
        assert client.get(path + '/draft', headers=headers).json() is None


def test_semantic_draft_controls(tmp_path):
    _, client, path, headers, planner = setup(tmp_path,
        report(observations='Routine', bp_systolic=118, bp_diastolic=78, weight_kg=59),
        report(weight_kg=60), report())
    actions = iter(['other', 'hold', 'update', 'confirm', 'other', 'confirm', 'discard'])

    async def classify(text, language, previous, focus):
        return next(actions)

    planner.turn_decision = classify
    draft = turn(client, path, headers, 'Reena BP 118/78 weight 59 Routine')
    assert turn(client, path, headers, 'अभी रहने दो, do not save')['state'] == 'clarification'
    edited = turn(client, path, headers, 'હા, but weight 60 करो')
    assert edited['revision'] == draft['revision'] + 1
    assert edited['state'] == 'awaiting_confirmation'
    assert edited['proposed']['visit']['weight_kg'] == 60
    assert edited['proposed']['visit']['bp_systolic'] == 118
    assert turn(client, path, headers, 'બધું બરાબર છે, save kar do')['state'] == 'confirmed'
    turn(client, path, headers, 'Start Reena visit')
    assert turn(client, path, headers, 'go ahead please')['state'] == 'collecting'
    assert turn(client, path, headers, 'इस अधूरे draft को हटा दो')['state'] == 'cancelled'
    assert client.get(path + '/draft', headers=headers).json() is None


def test_semantic_lookup_uses_saved_focus_and_date(tmp_path):
    from app.providers import Evon
    app, client, path, headers, planner = setup(tmp_path,
        report(observations='Routine', bp_systolic=118, bp_diastolic=78, weight_kg=59))
    add_history(app.state.store)
    turn(client, path, headers, 'Reena BP 118/78 weight 59 Routine')
    turn(client, path, headers, 'confirm')
    actions = iter(['blood_pressure', 'weight_kg', 'history'])

    async def classify(*args):
        return next(actions)

    planner.turn_decision = classify
    planner.focused_lookup = Evon.focused_lookup.__get__(planner)
    day = today() - timedelta(days=8)
    assert '117/70' in turn(client, path, headers, f'रीना का {day} का बीपी बताओ।')['text']
    assert '57' in turn(client, path, headers, 'उस दिन कितने किलो थी वो?')['text']
    planner.plans.append(report())
    assert turn(client, path, headers, 'Compare the two visits')['state'] == 'clarification'
    assert client.get(path + '/draft', headers=headers).json() is None


@pytest.mark.parametrize('answer', [
    'परिवार ने कोई नई परेशानी नहीं बताई।',
    'घरवालों के हिसाब से इस बार कोई नई दिक्कत नहीं है।',
    'Her family says she is doing fine.',
    'ઘરના લોકો કહે છે કે બધું સારું છે.',
])
def test_guided_answers_merge_without_rebuilding_the_visit(tmp_path, answer):
    _, client, path, headers, planner = setup(tmp_path, report())
    actions = iter(['other', 'finding', 'measure_bp', 'measure_weight', 'measure_weight', 'confirm'])

    async def classify(text, language, previous, focus):
        return next(actions)

    planner.turn_decision = classify
    turn(client, path, headers, 'Start Reena visit')
    assert turn(client, path, headers, answer)['asked_field'] == 'blood_pressure'
    assert turn(client, path, headers, 'बीपी 118/78 है।')['asked_field'] == 'weight_kg'
    ready = turn(client, path, headers, 'वजन 59 किलो है।')
    assert ready['state'] == 'awaiting_confirmation'
    edited = turn(client, path, headers, 'हाँ but વજન 60 kg कर दो।')
    visit = edited['proposed']['visit']
    assert (visit['bp_systolic'], visit['bp_diastolic'], visit['weight_kg']) == (118, 78, 60)
    assert visit['observations'] == answer
    assert turn(client, path, headers, 'હવે બરાબર છે, save kar do.')['state'] == 'confirmed'


@pytest.mark.parametrize('upper,lower', [(95, 150), (150, 95)])
def test_reversed_bp_requires_both_readings_and_retains_rest(tmp_path, upper, lower):
    _, client, path, headers, _ = setup(tmp_path,
        report(observations='Routine', bp_systolic=upper, bp_diastolic=lower, weight_kg=59),
        report(bp_systolic=118, bp_diastolic=78))
    retry = turn(client, path, headers, 'Reena routine, BP 95/150, weight 59')
    assert retry['asked_field'] == 'repeat_bp'
    visit = retry['proposed']['visit']
    assert visit['bp_systolic'] is None and visit['bp_diastolic'] is None
    assert turn(client, path, headers, 'confirm')['state'] == 'collecting'
    assert client.get(path + '/draft', headers=headers).json()['asked_field'] == 'repeat_bp'
    corrected = turn(client, path, headers, '118/78')
    assert corrected['state'] == 'awaiting_confirmation'
    assert corrected['proposed']['visit']['weight_kg'] == 59


def test_mobile_number_masked_before_planning_and_storage(tmp_path):
    _, client, path, headers, planner = setup(tmp_path)

    async def plan(text, context, language, previous):
        assert text == 'Reena, [mobile], BP 118/78, weight 59'
        return Plan.model_validate(report(observations='Routine', bp_systolic=118, bp_diastolic=78, weight_kg=59))

    planner.plan = plan
    turn(client, path, headers, 'Reena, +91 98765 43210, BP 118/78, weight 59')
    for resource in ('/draft', '/conversation'):
        assert '98765' not in client.get(path + resource, headers=headers).text


@pytest.mark.parametrize('name', ['Meena', 'मीना', 'મીનાના'])
def test_explicit_patient_switch_after_single_person_schedule(tmp_path, name):
    app, client, path, headers, planner = setup(tmp_path,
        {'intent': 'schedule'},
        {'intent': 'report', 'patient_id': 'p-03', 'visit': {'visit_type': 'child', 'observations': 'Routine'}})
    schedule = turn(client, path, headers, "Today's visits")
    assert [t["patient_id"] for t in schedule["tasks"]] == ['p-01']
    session_id = path.split('/')[-1]
    assert app.state.store.focus(session_id)['patient_id'] == 'p-01'
    original_plan = planner.plan

    async def check_context(text, context, language, previous=None):
        assert context['focus'] == {'patient_id': None, 'history_query': None}
        return await original_plan(text, context, language, previous)

    planner.plan = check_context
    draft = turn(client, path, headers, f'{name} house 21 routine visit')
    assert draft['state'] == 'awaiting_confirmation'
    assert draft['proposed']['patient_id'] == 'p-03'
    assert turn(client, path, headers, 'confirm')['state'] == 'confirmed'
    assert app.state.store.focus(session_id)['patient_id'] == 'p-03'


@pytest.mark.parametrize("language,phrase", [
    ("hi-IN", "वजन गलत है, 60 किलो है।"),
    ("gu-IN", "વજન ખોટું છે ૬૦ કિલો છે."),
])
def test_spoken_weight_change_needs_new_confirmation(tmp_path, language, phrase):
    from app.service import explicit_measurement_change
    assert explicit_measurement_change(phrase) == "measure_weight"
    assert explicit_measurement_change(phrase + " और चक्कर भी हैं") is None
    _, client, path, headers, planner = setup(tmp_path, report(
        observations="Dizziness, વજન 59 કિલો છે", weight_kg=59, bp_systolic=118, bp_diastolic=78), language=language)
    first = turn(client, path, headers, "Reena house 14 dizziness 59 kg 118/78")
    async def decide(*args):
        return "measure_weight"
    planner.turn_decision = decide
    revised = turn(client, path, headers, phrase)
    assert revised["state"] == "awaiting_confirmation"
    assert revised["revision"] > first["revision"]
    assert revised["proposed"]["visit"] == {**first["proposed"]["visit"], "weight_kg": 60}
    assert "60" in revised["text"] and "59" not in revised["text"]
    assert client.post(path + f"/drafts/{first['draft_id']}/confirm", headers=headers,
                       json={"revision": first["revision"]}).status_code == 409
