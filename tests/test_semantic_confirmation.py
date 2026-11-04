import asyncio
import json
import httpx
import pytest
from fastapi.testclient import TestClient
from app.config import Settings
from app.main import create_app
from app.providers import Qwen, SAMPLES
from tests.test_workflow import login


@pytest.mark.parametrize('text', ['हाँ, सही है, save कर दो।', 'This looks accurate, you can record it.', 'હા બરાબર છે, નોંધ કરી દો.'])
def test_semantic_confirmation_saves_only_the_existing_draft(tmp_path,text):
    app=create_app(Settings(database=tmp_path/'confirm.sqlite3',llm_mode='fixture'))
    client=TestClient(app);sid,headers=login(client,'hi-IN')
    base=f'/sessions/{sid}'
    client.post(base+'/turn',headers=headers,json={'text':SAMPLES['hi-IN']['report']})
    before=app.state.store.rows('SELECT COUNT(*) n FROM visits')[0]['n']
    class Semantic:
        async def confirms_draft(self,utterance,language,previous):
            assert utterance==text and previous['plan']['patient_id']=='p-01'
            return True
        async def plan(self,*args):raise AssertionError('No visit re-extraction on approval')
    app.state.service.planner=Semantic()
    reply=client.post(base+'/turn',headers=headers,json={'text':text})
    assert reply.json()['state']=='confirmed'
    assert app.state.store.rows('SELECT COUNT(*) n FROM visits')[0]['n']==before+1


@pytest.mark.parametrize('text', ["don't save yet",'सही नहीं है','सही है लेकिन वजन बदलो','save it if correct','વજન બાર કિલો છે','घर सात','हाँ 13 किलो'])
def test_uncertainty_correction_or_new_facts_never_enter_semantic_approval(tmp_path,text):
    app=create_app(Settings(database=tmp_path/'safe.sqlite3',llm_mode='fixture'))
    client=TestClient(app);sid,headers=login(client,'hi-IN');base=f'/sessions/{sid}'
    client.post(base+'/turn',headers=headers,json={'text':SAMPLES['hi-IN']['report']})
    previous=app.state.service.pending(sid)
    class Cautious:
        async def confirms_draft(self,*args):raise AssertionError('Unsafe turn entered auto-approval')
        async def plan(self,*args):
            from app.models import Plan
            return Plan(intent='clarify',clarification='कृपया सुधार बताएं।')
    app.state.service.planner=Cautious()
    result=client.post(base+'/turn',headers=headers,json={'text':text}).json()
    assert result['state']=='clarification'
    assert app.state.service.pending(sid)==previous


@pytest.mark.parametrize('answer,expected',[('confirm',True),('update',False),('unclear',False),('bad',False)])
def test_qwen_draft_reply_is_constrained_and_fails_closed(answer,expected):
    def handle(request):
        body=json.loads(request.content)
        assert body['response_format']['json_schema']['schema']['properties']['decision']['enum']==['confirm','update','unclear']
        assert body['max_tokens']==100
        return httpx.Response(200,json={'choices':[{'message':{'content':json.dumps({'decision':answer})}}]})
    qwen=Qwen(Settings(llm_api_key='test'),httpx.MockTransport(handle))
    assert asyncio.run(qwen.confirms_draft('हाँ सही है save कर दो','hi-IN',{'plan':{}})) is expected
