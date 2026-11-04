import json
import pytest
from fastapi.testclient import TestClient
from app.config import Settings
from app.db import today
from app.main import create_app
from app.speech_text import spoken_measurements
from tests.test_workflow import FixedPlanner, login


@pytest.mark.parametrize('language,observation,confirmation,weight',[
 ('hi-IN','परिवार ने कोई नई परेशानी नहीं बताई।','सही है','वजन 59 किलो'),
 ('gu-IN','પરિવારે કોઈ નવી તકલીફ જણાવી નથી.','હા','વજન 59 કિલો'),
 ('en-IN','The family reported no new concern.','yes','Weight 59 kg'),
])
def test_numbers_are_read_back_twice_and_saved_only_after_confirmation(tmp_path,language,observation,confirmation,weight):
 plan={'intent':'report','patient_id':'p-01','visit':{'visit_date':str(today()),'observations':observation,
       'bp_systolic':118,'bp_diastolic':78,'weight_kg':59}}
 app=create_app(Settings(database=tmp_path/'measurements.sqlite3'),planner=FixedPlanner(plan))
 c=TestClient(app);sid,h=login(c,language);base=f'/sessions/{sid}'
 before=len(app.state.store.rows('SELECT * FROM visits'))
 r=c.post(base+'/turn',headers=h,json={'text':'Reena, house 14. BP 118/78, weight 59 kg. No new concern.'}).json()
 assert r['state']=='awaiting_confirmation'
 assert r['text'].count('118/78')==2 and r['text'].count(weight)==2
 assert len(app.state.store.rows('SELECT * FROM visits'))==before
 assert c.post(base+'/turn',headers=h,json={'text':confirmation}).json()['state']=='confirmed'
 saved=json.loads(app.state.store.rows('SELECT payload FROM visits ORDER BY created DESC LIMIT 1')[0]['payload'])
 assert [saved[k] for k in ('bp_systolic','bp_diastolic','weight_kg')]==[118,78,59]


def test_speech_measurement_words_preserve_values_and_leave_other_numbers_unchanged():
 source='Visit 3 नवंबर 2026. BP: 118/78. वजन 59 किलो। BP: 120/80. वजन 58.5 किलो।'
 said=spoken_measurements(source,'hi-IN')
 assert '3 नवंबर 2026' in said
 assert 'बीपी एक सौ अठारह बटे अठहत्तर' in said
 assert 'वजन उनसठ किलो' in said
 assert 'बीपी एक सौ बीस बटे अस्सी' in said
 assert 'वजन अट्ठावन दशमलव पाँच किलो' in said
 assert spoken_measurements('BP: 118/78. Weight 59 kg.','en-IN')=='blood pressure one hundred eighteen over seventy eight. weight fifty nine kilograms.'
 assert spoken_measurements('બીપી 118/78','gu-IN')=='બીપી 118/78'


def test_readback_does_not_round_a_reported_weight(tmp_path):
 app=create_app(Settings(database=tmp_path/'precision.sqlite3',llm_mode='fixture'))
 text=app.state.service.measurement_readback({'weight_kg':58.1234567},'en-IN')
 assert '58.1234567' in text
