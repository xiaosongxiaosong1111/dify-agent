"""Controlled extraction outputs, no model: blank business values must never query."""
import json
import pytest
from test_after_sales_starter import context,inputs
from app.after_sales_starter import prepare


def graph():return json.loads(prepare(context(),inputs())[0])


def walk(plan,success,order_no,queries,state=None):
    """Execute only the repository-owned public order branch after extraction."""
    nodes={n['id']:n for n in plan['nodes']}
    query='查询订单'+order_no if isinstance(order_no,str) else '查询订单'
    values={'extract_order':{'__is_success':success,'order_no':order_no},'sys':{'query':query}}
    values['conversation']=state if state is not None else {r['name']:r['initial_value'] for r in plan.get('conversation_variables',[])}
    if 'order_followup' in nodes:
        scope={};exec(nodes['order_followup']['config']['code'],scope)
        values['order_followup']=scope['main']('查询订单',False,False)
    def next_node(source,handle='source'):
        edges=[e for e in plan['edges'] if e['source']==source and e.get('source_handle','source')==handle]
        assert len(edges)==1
        return edges[0]['target']
    current=next_node('extract_order')
    for _ in range(len(nodes)+1):
        node=nodes[current];cfg=node['config']
        if current=='missing_order':return cfg['template']
        if node['type']=='if-else':
            assert len(cfg['cases'])==1 and cfg['cases'][0]['logical_operator']=='and'
            case=cfg['cases'][0];checks=[]
            for c in case['conditions']:
                owner,key=c['variable_selector'];actual=values[owner][key]
                if c['comparison_operator']=='=':checks.append(float(actual)==float(c['value']))
                else:
                    assert c['comparison_operator']=='is' and type(c['value']) is bool
                    checks.append(actual is c['value'])
            current=next_node(current,case['case_id'] if all(checks) else 'false')
        elif node['type']=='assigner':
            for item in cfg['items']:values['conversation'][item['variable_selector'][1]]=values[item['value'][0]][item['value'][1]]
            current=next_node(current)
        elif node['type']=='code':
            assert current in {'validate_order','order_lookup'}
            if current=='order_lookup':queries.append(current)
            scope={};exec(cfg['code'],scope)
            arguments={v['variable']:values[v['value_selector'][0]][v['value_selector'][1]] for v in cfg['variables']}
            values[current]=scope['main'](**arguments)
            if current=='order_lookup':return values[current]['result']
            current=next_node(current)
        else:pytest.fail('Unexpected order branch node')
    pytest.fail('Order branch did not terminate')


@pytest.mark.parametrize('value',['',' ',' \t\r\n ','\u3000'])
def test_success_flag_with_blank_order_uses_fixed_question_without_query(value):
    calls=[]
    assert walk(graph(),1,value,calls)==inputs()['missing_order_reply']
    assert calls==[]


@pytest.mark.parametrize('value',['','DEMO-001'])
def test_extraction_failure_still_bypasses_business_values(value):
    calls=[]
    assert walk(graph(),0,value,calls)==inputs()['missing_order_reply'] and calls==[]


@pytest.mark.parametrize('value',['DEMO-001',' DEMO-001 ','UNLISTED-DEMO','A','A'*64,'A_b-9','\tDEMO-001\n'])
def test_nonblank_known_and_unknown_orders_still_query_once(value):
    calls=[];answer=walk(graph(),1,value,calls)
    assert calls==['order_lookup'] and answer.startswith('【模拟订单查询，非真实订单】')
    assert ('已发货' in answer) == (value.strip()=='DEMO-001')


@pytest.mark.parametrize('value',['１２３','A B','DEMO\n001','-BAD','_BAD','A'*65,'DEMO-001!',
    '-BAD ',' A B ','\u3000-BAD\u3000'],ids=repr)
def test_malformed_order_uses_fixed_question_registers_wait_and_never_queries(value):
    state={r['name']:r['initial_value'] for r in graph().get('conversation_variables',[])};calls=[]
    assert walk(graph(),1,value,calls,state)==inputs()['missing_order_reply']
    assert calls==[]
    assert state['order_wait_requested'] is True and state['order_wait_consumed'] is False


@pytest.mark.parametrize('value',[None,7,{}])
def test_invalid_type_stops_before_query_without_pretending_missing(value):
    calls=[]
    with pytest.raises(ValueError):walk(graph(),1,value,calls)
    assert calls==[]


def test_extraction_guard_is_unchanged_and_business_check_is_separate():
    plan=graph();nodes={n['id']:n for n in plan['nodes']}
    assert nodes['check_order']['config']['cases']==[{'case_id':'extracted','logical_operator':'and','conditions':[
        {'variable_selector':['extract_order','__is_success'],'varType':'number','comparison_operator':'=','value':'1'}]}]
    assert any(e['source']=='check_order' and e['source_handle']=='extracted' and e['target']=='validate_order' for e in plan['edges'])
    assert not any(e['source']=='check_order' and e['target']=='order_lookup' for e in plan['edges'])
    assert nodes['validate_order']['config']['variables']==[
        {'variable':'order_no','value_selector':['extract_order','order_no']},
        {'variable':'query','value_selector':['sys','query']},
        {'variable':'is_followup','value_selector':['order_followup','is_followup']}]


def order_check():
    plan=graph();cfg=next(n for n in plan['nodes'] if n['id']=='validate_order')['config']
    scope={};exec(cfg['code'],scope);return scope['main']


@pytest.mark.parametrize('order_no,query,is_followup',[
    ('DEMO-001','查询订单DEMO-001。',False),('DEMO-001','查 DEMO-001',False),
    ('DEMO-001','订单号：DEMO-001，请查',False),('DEMO-001','查询DEMO-001订单',False),
    ('DEMO-001','DEMO-001和DEMO-001',False),('A','查 A',False),
    ('A'*64,'单号'+'A'*64+'结束',False),('UNLISTED-DEMO','查询UNLISTED-DEMO',False),
    (' DEMO-001 ','DEMO-001',True),('DEMO-001',' DEMO-001 ',True),
    ('DEMO-001','Check order DEMO-001',False),('DEMO-001','Please check DEMO-001 status',False),
    ('DEMO-001','Hello, check order DEMO-001',False),('DEMO-001','Check order DEMO-001, please',False),
    ('DEMO-001','查询DEMO-001的物流状态',False),('DEMO-001','查 DEMO-001, please',False),
    ('ABC','查询 ABC、ABC',False),('123','查询 123 123',False),('A','查 A 或 A',False)])
def test_order_check_accepts_valid_format_and_exact_literal_evidence(order_no,query,is_followup):
    assert order_check()(order_no,query,is_followup)=={'has_order':True}


@pytest.mark.parametrize('order_no,query',[
    ('DEMO-001','查询订单 DEMO-001 和 UNLISTED-DEMO'),
    ('UNLISTED-DEMO','查询订单 DEMO-001 和 UNLISTED-DEMO'),
    ('DEMO-001','查询DEMO-001、UNLISTED-DEMO'),
    ('DEMO-001','查询DEMO-001或UNLISTED-DEMO'),
    ('DEMO-001','查询DEMO-001，UNLISTED-DEMO'),
    ('DEMO-001','查询DEMO-001,UNLISTED-DEMO'),
    ('DEMO-001','查询DEMO-001/UNLISTED-DEMO'),
    ('DEMO-001','查询 DEMO-001 UNLISTED-DEMO'),
    ('123','查询 123 和 456'),
    ('456','查询订单 123/456'),
    ('A1_2','查询 A1_2 和 B2'),
    ('B-3','查询 A1、B-3、C4'),
    ('ABC','查询订单 ABC、DEF'),
    ('DEF','查询订单 ABC 和 DEF'),
    ('ABC','查询ABC/DEF'),
    ('ABC','ABC or DEF'),
    ('DEMO-001','查询 DEMO-001 和 ABC'),
    ('DEMO-001','DEMO-001 and XYZ'),
    ('XYZ','DEMO-001 and XYZ'),
    ('XYZ','XYZ or 123'),
    ('123','XYZ or 123')])
def test_order_check_conservatively_rejects_parallel_different_identifiers(order_no,query):
    assert order_check()(order_no,query,False)=={'has_order':False}


@pytest.mark.parametrize('order_no,query,is_followup',[
    ('DEMO-001','我想查询订单',False),('DEMO-001','查询demo-001',False),
    ('DEMO-001','查询XDEMO-001',False),('DEMO-001','查询DEMO-0012',False),
    ('DEMO-001','查询DEMO-001-2',False),('DEMO','查询DEMO-001',False),
    ('EMO-001','查询DEMO-001',False),('DEMO-001','DEMO-002',True),
    ('DEMO-001','demo-001',True),('DEMO-001','DEMO-001 1',True),
    ('A B','查询A B',False),('-BAD','查 -BAD',False),('A'*65,'查询'+'A'*65,False)])
def test_order_check_rejects_missing_case_changed_or_embedded_evidence(order_no,query,is_followup):
    assert order_check()(order_no,query,is_followup)=={'has_order':False}


@pytest.mark.parametrize('order_no,query,is_followup',[
    (None,'查询DEMO-001',False),(7,'查询DEMO-001',False),({},'查询DEMO-001',False),
    ('DEMO-001',None,False),('DEMO-001',7,False),
    ('DEMO-001','DEMO-001',0),('DEMO-001','DEMO-001','false'),('DEMO-001','DEMO-001',None)])
def test_order_check_keeps_type_errors_technical(order_no,query,is_followup):
    with pytest.raises(ValueError):order_check()(order_no,query,is_followup)
