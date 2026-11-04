from tests.test_workflow import client, login
from app.providers import SAMPLES


def test_separate_portal_entry_pages(client):
    worker = client.get('/asha')
    anm = client.get('/anm')
    assert worker.status_code == anm.status_code == 200
    assert 'data-portal="asha"' in worker.text and 'data-portal="anm"' in anm.text
    assert 'id="worker-login-form"' in worker.text
    assert worker.text.index('id="schedule-table"') < worker.text.index('class="overview-grid"')
    assert anm.text.index('id="schedule-table"') > anm.text.index('class="overview-grid"')
    assert 'synthetic' not in worker.text.lower() and 'synthetic' not in anm.text.lower()


def test_worker_area_includes_only_own_patients_flags_and_review_notes(client):
    savita, sh = login(client)
    hetal, hh = login(client, worker='asha-02')
    client.post(f'/sessions/{savita}/turn',headers=sh,json={'text':SAMPLES['en-IN']['concern']})
    client.post(f'/sessions/{savita}/turn',headers=sh,json={'text':'confirm'})
    anm = client.post('/anm/sessions',json={'pin':'5678'}).json()
    ah = {'Authorization':'Bearer '+anm['token']}
    overview = client.get(f"/anm/{anm['session_id']}/overview",headers=ah).json()
    flag = overview['flags'][0]
    client.post(f"/anm/{anm['session_id']}/flags/{flag['id']}/review",headers=ah,json={'status':'follow_up','note':'Please revisit this household.'})
    own = client.get(f'/sessions/{savita}/records',headers=sh).json()
    other = client.get(f'/sessions/{hetal}/records',headers=hh).json()
    assert own['worker']['id']=='asha-01' and other['worker']['id']=='asha-02'
    assert own['flags'][0]['review_note']=='Please revisit this household.'
    assert other['flags']==[]
    assert {p['id'] for p in other['patients']}=={'p-04'}
    assert all(t['worker_id']=='asha-02' for t in other['tasks'])
    assert client.get(f"/anm/{hetal}/overview",headers=hh).status_code==403
    assert client.post(f"/anm/{hetal}/flags/{flag['id']}/review",headers=hh,json={'status':'reviewed','note':'Worker cannot perform an ANM review.'}).status_code==403
    assert client.get(f'/sessions/{savita}/records',headers=hh).status_code==401
    assert client.get(f"/sessions/{anm['session_id']}/records",headers=ah).status_code==403
