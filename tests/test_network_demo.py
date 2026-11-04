from datetime import date
import json

from fastapi.testclient import TestClient

from app.config import Settings
from app.db import Store, today
from app.main import create_app
from app.network_demo import seed_network_demo
from tests.test_workflow import login


def test_network_distribution_profiles_idempotency_and_preservation(tmp_path):
    store = Store(tmp_path / 'network.sqlite3')
    saved = {table: store.rows('SELECT * FROM ' + table) for table in ['workers', 'patients', 'visits', 'tasks']}
    added = seed_network_demo(store)
    assert added['workers'] == 178
    assert len(store.rows('SELECT * FROM workers')) == 180
    distribution = store.rows('SELECT village,COUNT(*) AS n FROM workers GROUP BY village')
    assert len(distribution) == 4 and all(v['n'] == 45 for v in distribution)
    assert len(store.rows('SELECT * FROM patients')) == 2164
    for table, original in saved.items():
        current = {row['id']: row for row in store.rows('SELECT * FROM ' + table)}
        assert all(current[row['id']] == row for row in original)
    assert not any(seed_network_demo(store).values())
    for worker in store.rows('SELECT id FROM workers'):
        context = store.context(worker['id'])
        assert len(context['patients']) >= 12
        stages = {p['life_stage'] for p in context['patients']}
        assert {'pregnancy', 'postnatal', 'infant', 'child', 'adolescent', 'adult', 'older_adult'} <= stages
        for person in context['patients']:
            assert person['birth_date'] <= str(today())
            if person['life_stage'] in ('newborn', 'infant'):
                for visit in context['visits']:
                    if visit['patient_id'] == person['id']:
                        assert person['birth_date'] <= visit['payload']['visit_date']
        for visit in context['visits']:
            for flag in visit['payload']['flags']:
                assert flag['evidence_quote'] in visit['transcript']
    # Every relationship remains inside the assigned worker's roster.
    assert store.rows('SELECT t.id FROM tasks t JOIN patients p ON p.id=t.patient_id WHERE t.worker_id<>p.worker_id') == []
    assert store.rows('SELECT v.id FROM visits v JOIN patients p ON p.id=v.patient_id WHERE v.worker_id<>p.worker_id') == []


def test_large_network_overview_and_full_person_history_are_scoped(tmp_path):
    app = create_app(Settings(database=tmp_path / 'api.sqlite3', llm_mode='fixture'))
    store = app.state.store
    seed_network_demo(store)
    client = TestClient(app)
    auth = client.post('/anm/sessions', json={'pin': '5678'}).json()
    headers = {'Authorization': 'Bearer ' + auth['token']}
    base = f"/anm/{auth['session_id']}"
    overview = client.get(base + '/overview', headers=headers).json()
    assert len(overview['workers']) == 180
    assert len(overview['visits']) == 100
    assert any(p['life_stage'] == 'newborn' for p in overview['patients'])
    in_recent = {v['patient_id'] for v in overview['visits']}
    person = next(p for p in overview['patients'] if p['id'].startswith('network-v1') and p['id'] not in in_recent)
    history = client.get(base + f"/patients/{person['id']}/visits", headers=headers)
    assert history.status_code == 200 and len(history.json()) == 2
    assert all(v['patient_id'] == person['id'] for v in history.json())
    assert client.get(base + '/patients/missing/visits', headers=headers).status_code == 404
    sid, worker_headers = login(client, worker='asha-180')
    records = client.get(f'/sessions/{sid}/records', headers=worker_headers).json()
    assert len(records['patients']) == 12
    assert {p['worker_id'] for p in records['patients']} == {'asha-180'}
    assert len({t['work_type'] for t in records['tasks']}) == 12
    assert client.get(f"/anm/{sid}/patients/{person['id']}/visits", headers=worker_headers).status_code == 403
