import sqlite3
from pathlib import Path

from fastapi.testclient import TestClient

from app.config import Settings
from app.db import Store, today
from app.demo_data import seed_extended_demo
from app.main import create_app
from tests.test_workflow import FixedPlanner, login


def test_demo_append_is_idempotent_and_keeps_existing_records(tmp_path):
    store = Store(tmp_path/'demo.sqlite3')
    before = store.rows("SELECT * FROM patients WHERE id='p-01'")[0]
    assert seed_extended_demo(store)=={'patients':24,'visits':48,'tasks':48,'flags':10}
    assert seed_extended_demo(store)=={'patients':0,'visits':0,'tasks':0,'flags':0}
    assert store.rows("SELECT * FROM patients WHERE id='p-01'")[0]==before
    for worker in ['asha-01','asha-02']:
        own=store.context(worker)
        added=[p for p in own['patients'] if p['id'].startswith('demo-v2')]
        assert len(added)==12
        assert {'tb_support','ncd_followup','family_planning','adolescent','community_health'} <= {p['category'] for p in added}
        tasks=[t for t in own['tasks'] if t['id'].startswith('demo-v2')]
        assert len(tasks)==24 and sum(t['status']=='completed' for t in tasks)==12
        assert len({t['work_type'] for t in tasks})==12
    for flag in store.rows('SELECT * FROM flags'):
        visit=store.rows('SELECT * FROM visits WHERE id=?',(flag['visit_id'],))[0]
        assert flag['evidence_quote'] in visit['transcript']
        assert flag['patient_id']==visit['patient_id'] and flag['worker_id']==visit['worker_id']


def test_old_task_table_is_migrated_without_resetting(tmp_path):
    path=tmp_path/'legacy.sqlite3'
    with sqlite3.connect(path) as db:
        db.executescript("""CREATE TABLE workers(id TEXT PRIMARY KEY,name TEXT,village TEXT);
            CREATE TABLE patients(id TEXT PRIMARY KEY,worker_id TEXT,name TEXT,names TEXT,household TEXT,category TEXT);
            CREATE TABLE tasks(id TEXT PRIMARY KEY,worker_id TEXT,patient_id TEXT,due_date TEXT,reason TEXT,status TEXT);
            INSERT INTO workers VALUES('w','Worker','Village');
            INSERT INTO patients VALUES('p','w','Child','["Child","बच्चा","બાળક"]','5','child');
            INSERT INTO tasks VALUES('t','w','p','2026-10-20','Child follow-up','pending');""")
    store=Store(path)
    task=store.rows('SELECT * FROM tasks')[0]
    assert task['id']=='t' and task['reason']=='Child follow-up' and task['work_type']=='child'
    assert len(store.rows('SELECT * FROM patients'))==1


def test_voice_schedule_can_filter_a_service_after_data_expansion(tmp_path):
    app=create_app(Settings(database=tmp_path/'filter.sqlite3'),planner=FixedPlanner({'intent':'schedule','target_date':str(today()),'work_type':'immunization'}))
    seed_extended_demo(app.state.store)
    client=TestClient(app)
    sid,h=login(client,language='hi-IN',worker='asha-02')
    result=client.post(f'/sessions/{sid}/turn',headers=h,json={'text':'आज टीकाकरण के लिए किसके घर जाना है?'}).json()
    assert result['state']=='answer' and len(result['tasks'])==1
    assert result['tasks'][0]['work_type']=='immunization'
    assert result['tasks'][0]['worker_id']=='asha-02'
