import copy
from test_conversation_state import plan, task
from app.workflow_plan import validate_plan


def extra_state(name='extra'):
    return {'name':name,'var_type':'string','initial_value':'','description':'另一个串行状态','persistence_policy':'per_conversation','unwritten_policy':'retain_current'}


def item(variable, value=''):
    return {'variable_selector':['conversation',variable],'input_type':'constant','operation':'over-write','value':value}


def serial_edges(*ids):
    return [{'source':source,'target':target} for source,target in zip(ids,ids[1:])]


def writer(node_id, items):
    return {'id':node_id,'type':'assigner','config':{'items':items}}


def test_same_variable_serial_root_writers_name_variable_nodes_and_item_location():
    p=plan()
    second=copy.deepcopy(p['nodes'][1]);second['id']='remember2'
    p['nodes'].insert(2,second)
    p['edges']=serial_edges('start','remember','remember2','answer')
    before=copy.deepcopy(p)
    checked=validate_plan(task(p),p)
    assert not checked['valid'] and p==before
    conflicts=[error for error in checked['errors'] if '只允许一个根赋值节点' in error]
    assert len(conflicts)==1
    error=conflicts[0]
    assert 'conversation.topic' in error
    assert '根节点 remember ' in error and '根节点 remember2 ' not in error
    assert '与 remember2 同时写入' in error
    assert 'items[0].variable_selector' in error


def test_three_writers_are_localized_pairwise_without_missing_nodes():
    p=plan()
    second=copy.deepcopy(p['nodes'][1]);second['id']='remember2'
    third=copy.deepcopy(p['nodes'][1]);third['id']='remember3'
    p['nodes'][2:2]=[second,third]
    p['edges']=serial_edges('start','remember','remember2','remember3','answer')
    before=copy.deepcopy(p)
    checked=validate_plan(task(p),p)
    assert not checked['valid'] and p==before
    conflicts=[error for error in checked['errors'] if '只允许一个根赋值节点' in error]
    assert len(conflicts)==2
    for left,right in [('remember','remember2'),('remember2','remember3')]:
        assert any('conversation.topic' in error and f'根节点 {left} ' in error and f'与 {right} 同时写入' in error and 'items[0].variable_selector' in error for error in conflicts),conflicts


def test_conflict_at_nonzero_item_index_reports_exact_row():
    p=plan()
    p['conversation_variables'].append(extra_state())
    p['nodes'].insert(2,writer('remember2',[item('extra','x'),item('topic','y')]))
    p['edges']=serial_edges('start','remember','remember2','answer')
    before=copy.deepcopy(p)
    checked=validate_plan(task(p),p)
    assert not checked['valid'] and p==before
    conflicts=[error for error in checked['errors'] if '只允许一个根赋值节点' in error]
    assert len(conflicts)==1
    error=conflicts[0]
    assert 'conversation.topic' in error
    assert '根节点 remember ' in error and '与 remember2 同时写入' in error
    assert 'items[1].variable_selector' in error
    assert 'items[0].variable_selector' not in error


def test_different_variables_across_serial_root_writers_remain_valid_and_unmodified():
    p=plan()
    p['conversation_variables'].append(extra_state())
    second=copy.deepcopy(p['nodes'][1]);second['id']='remember2'
    second['config']['items'][0]['variable_selector']=['conversation','extra']
    p['nodes'].insert(2,second)
    p['edges']=serial_edges('start','remember','remember2','answer')
    before=copy.deepcopy(p)
    checked=validate_plan(task(p),p)
    assert checked['valid'],checked
    assert p==before
