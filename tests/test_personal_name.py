import asyncio
import json

import httpx
import pytest

from app.config import Settings
from app.db import today
from app.providers import Qwen


@pytest.mark.parametrize('utterance,name',[
    ('आज नए मरीज बीवी के घर 8 पर गई।','बीवी'),
    ('घर 8 पर हूं, बीवी नाम है, पहली बार मिली हूं।','बीवी'),
    ('नई मरीज रीमा हैं, घर 8 है।','रीमा'),
    ('घर 8 में नवीन रहता है, नया मरीज है।','नवीन'),
    ('At house 8 lives Mary, a new patient.','Mary'),
    ('Mary is the person I visited at house 8.','Mary'),
    ('ઘર 8માં બીવી રહે છે, નવા દર્દી છે.','બીવી'),
])
def test_independent_name_check_replaces_description_without_string_stripping(utterance,name):
    requests=[]
    def handle(request):
        body=json.loads(request.content);requests.append(body)
        if body['response_format']['json_schema']['name']=='personal_name_check':
            content={'personal_name':name,'clarification':None}
            data=json.loads(body['messages'][-1]['content'])
            assert data['utterance']==utterance
        else:
            content={'intent':'report','new_patient':{'name':'descriptive candidate from parser','household':'8','category':'other'},'visit':{'visit_date':str(today()),'observations':utterance}}
        return httpx.Response(200,json={'choices':[{'message':{'content':json.dumps(content,ensure_ascii=False)}}]})
    result=asyncio.run(Qwen(Settings(),transport=httpx.MockTransport(handle)).plan(utterance,{'today':str(today()),'patients':[],'tasks':[],'visits':[]},'hi-IN'))
    assert result.new_patient.name==name and len(requests)==2


def test_relationship_without_a_name_becomes_a_question():
    def handle(request):
        body=json.loads(request.content)
        content=({'personal_name':None,'clarification':'मरीज का नाम क्या है?'} if body['response_format']['json_schema']['name']=='personal_name_check' else
                 {'intent':'report','new_patient':{'name':'मेरी बीवी','household':'8','category':'other'},'visit':{'visit_date':str(today()),'observations':'घर पर मुलाकात'}})
        return httpx.Response(200,json={'choices':[{'message':{'content':json.dumps(content,ensure_ascii=False)}}]})
    result=asyncio.run(Qwen(Settings(),transport=httpx.MockTransport(handle)).plan('मेरी बीवी से घर 8 में मिले।',{'patients':[],'tasks':[],'visits':[]},'hi-IN'))
    assert result.intent=='clarify' and result.new_patient is None
