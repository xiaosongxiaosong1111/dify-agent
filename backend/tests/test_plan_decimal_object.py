import copy,json
import pytest
from test_api import client,create,approved,forbid_api_external_calls
from test_node_models import plan
from app import main
from app.plan_text_codec import parse


def plan_json(number=None, **extra):
    value=plan();value.update(extra)
    text=json.dumps(value,ensure_ascii=False,separators=(',',':'))
    if number is not None:
        assert '"temperature":0.1' in text
        text=text.replace('"temperature":0.1','"temperature":'+number,1)
    return text


def raw_plan_object(revision,number=None,**extra):
    return '{"revision":'+str(revision)+',"plan":'+plan_json(number,**extra)+'}'


def raw_plan_text(revision,number=None,**extra):
    return '{"revision":'+str(revision)+',"plan_text":'+json.dumps(plan_json(number,**extra),ensure_ascii=False)+'}'


def post_raw(client,task_id,body):
    return client.post('/api/tasks/'+task_id+'/plan',content=body.encode('utf-8'),headers={'content-type':'application/json'})


@pytest.mark.parametrize('number',['1e-999','0.123456789012345678901'])
def test_lossy_decimal_object_rejected_like_plan_text_without_state_change(client,number):
    task=approved(client);task_id=task['id'];before=copy.deepcopy(main.get_task(task_id))
    assert before['requirements_confirmed'] and before['configuration_confirmed']
    for body in (raw_plan_object(task['revision'],number),raw_plan_text(task['revision'],number)):
        response=post_raw(client,task_id,body)
        assert response.status_code==422,response.text[:300]
        assert number not in response.text
        after=main.get_task(task_id)
        assert after==before
        assert after['revision']==before['revision']
        assert after['requirements_confirmed'] and after['configuration_confirmed']


@pytest.mark.parametrize('number,expected',[('0.2',0.2),('2e-1',0.2),('1.2500e-1',0.125),('0e999',0.0),('-0.0',-0.0)])
def test_wire_equivalent_decimal_object_still_saves(client,number,expected):
    task=create(client)
    response=post_raw(client,task['id'],raw_plan_object(task['revision'],number))
    assert response.status_code==200,response.text
    saved=parse(response.json()['plan_text'])
    assert saved['nodes'][1]['config']['model']['completion_params']['temperature']==expected


def test_large_integer_and_quote_text_object_round_trip_losslessly(client):
    task=create(client);number=900719925474099312345678901
    prompt='保留原文 "引号" \\反斜杠\n{{#start.query#}}'
    value=plan();value['audit_number']=number;value['nodes'][1]['config']['user_prompt']=prompt
    body='{"revision":'+str(task['revision'])+',"plan":'+json.dumps(value,ensure_ascii=False,separators=(',',':'))+'}'
    response=post_raw(client,task['id'],body)
    assert response.status_code==200,response.text
    saved=parse(response.json()['plan_text'])
    assert saved['audit_number']==number and type(saved['audit_number']) is int
    assert saved['nodes'][1]['config']['user_prompt']==prompt


def test_existing_object_request_protections_are_preserved(client):
    task=approved(client);task_id=task['id'];revision=task['revision'];before=copy.deepcopy(main.get_task(task_id))
    text=plan_json()
    duplicate='{"revision":'+str(revision)+',"plan":'+text[:-1]+',"schema_version":1}}'
    non_finite=raw_plan_object(revision,'1e999')
    oversized=raw_plan_object(revision,'0.2')+' '*(4_100_001-len(raw_plan_object(revision,'0.2')))
    for body,status in ((duplicate,422),(non_finite,422),(oversized,422),(raw_plan_object(revision-1,'0.2'),409)):
        response=post_raw(client,task_id,body)
        assert response.status_code==status,response.text[:300]
        assert main.get_task(task_id)==before
