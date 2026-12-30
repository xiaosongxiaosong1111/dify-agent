import copy
import yaml
import pytest

from test_api import client,approved
from app.workflow_plan import validate_plan,compile_workflow_plan as native_compile
from app import main
from app.reference_dsl import summarize


def merge_plan(app_type='workflow'):
    query=['sys','query'] if app_type=='advanced-chat' else ['start','query']
    return {'schema_version':1,'nodes':[
        {'id':'start','type':'start','config':{'variables':[] if app_type=='advanced-chat' else [{'variable':'query','type':'paragraph','required':False,'default':''}]}},
        {'id':'route','type':'if-else','config':{'cases':[{'case_id':'missing','logical_operator':'and','conditions':[{'variable_selector':query,'varType':'string','comparison_operator':'empty','value':''}]}]}},
        {'id':'ask','type':'template-transform','config':{'template':'请补充输入内容。','variables':[]}},
        {'id':'respond','type':'template-transform','config':{'template':'已收到输入。','variables':[]}},
        {'id':'merge','type':'variable-aggregator','config':{'variables':[['ask','output'],['respond','output']],'output_type':'string','selection_mode':'first_available'}},
        {'id':'answer','type':'answer','config':{'answer':'{{#merge.output#}}'}} if app_type=='advanced-chat' else {'id':'end','type':'end','config':{'outputs':[{'variable':'result','value_selector':['merge','output']}]}}
    ],'edges':[{'source':'start','target':'route'},{'source':'route','target':'ask','source_handle':'missing'},{'source':'route','target':'respond','source_handle':'false'},{'source':'ask','target':'merge'},{'source':'respond','target':'merge'},{'source':'merge','target':'answer' if app_type=='advanced-chat' else 'end'}]}


def cfg(plan):return next(n['config'] for n in plan['nodes'] if n['id']=='merge')
def task(app_type='workflow'):return {'app_type':app_type,'configuration':{}}

def compile_workflow_plan(t,plan):return native_compile({**t,'workflow_plan':plan})


@pytest.mark.parametrize('mode',['workflow','advanced-chat'])
def test_branch_outputs_can_merge_without_relaxing_normal_refs(mode):
    plan=merge_plan(mode);text,result=compile_workflow_plan(task(mode),plan)
    assert result['valid'],result['errors'];root=yaml.safe_load(text)
    data=next(n['data'] for n in root['workflow']['graph']['nodes'] if n['id']=='merge')
    assert data['variables']==[['ask','output'],['respond','output']] and data['output_type']=='string'
    assert data['advanced_settings']=={'group_enabled':False,'groups':[]} and 'selection_mode' not in data
    assert any('0／false' in w for w in result['warnings'])
    # Ordinary terminal variables still must exist on every path.
    if mode=='workflow':plan['nodes'][-1]['config']['outputs'][0]['value_selector']=['ask','output']
    else:plan['nodes'][-1]['config']['answer']='{{#ask.output#}}'
    assert not validate_plan(task(mode),plan)['valid']


@pytest.mark.parametrize('patch',[{'variables':[]},{'variables':None},{'variables':[['ask','output']]*13},{'variables':[['ask','output'],['ask','output']]},{'variables':[['ask']]},{'variables':[None]},{'variables':[['ghost','output']]},{'variables':[['merge','output']]},{'variables':[['end','output']]},{'variables':[['ask','missing']]},{'output_type':'number'},{'output_type':None},{'output_type':{}},{'selection_mode':'first_nonempty'},{'selection_mode':None},{'groups':[]},{'extra':'silent'}])
def test_invalid_or_unknown_aggregation_configuration_rejected(patch):
    plan=merge_plan();cfg(plan).update(patch)
    text,result=compile_workflow_plan(task(),plan);assert not result['valid'] and not text


def test_missing_default_branch_candidate_rejected():
    plan=merge_plan();cfg(plan)['variables']=[['ask','output']]
    result=validate_plan(task(),plan);assert not result['valid'] and any('没有任何候选' in e and 'start → route → respond → merge' in e for e in result['errors'])


def test_global_fallback_explicitly_covers_other_branch():
    plan=merge_plan();cfg(plan)['variables']=[['ask','output'],['start','query']]
    assert validate_plan(task(),plan)['valid']
    cfg(plan)['variables'].reverse();text,result=compile_workflow_plan(task(),plan);assert result['valid']
    assert next(n['data'] for n in yaml.safe_load(text)['workflow']['graph']['nodes'] if n['id']=='merge')['variables'][0]==['start','query']


def test_chatflow_sys_fallback_and_workflow_rejection():
    plan=merge_plan('advanced-chat');cfg(plan)['variables']=[['ask','output'],['sys','query']]
    assert validate_plan(task('advanced-chat'),plan)['valid']
    plan=merge_plan();cfg(plan)['variables']=[['ask','output'],['sys','query']]
    assert not validate_plan(task(),plan)['valid']


@pytest.mark.parametrize('output_type',['number','boolean','object','array[string]','array[number]','array[object]'])
def test_declared_code_types_must_match_on_both_paths(output_type):
    plan=merge_plan()
    for node in plan['nodes']:
        if node['id'] in {'ask','respond'}:node.update(type='code',config={'code_language':'python3','code':'def main() -> dict:\n    return {"result": None}\n','variables':[],'outputs':{'result':{'type':output_type,'children':None}}})
    cfg(plan).update(variables=[['ask','result'],['respond','result']],output_type=output_type)
    assert validate_plan(task(),plan)['valid']
    # The code above is only syntax checked; its declared type is not runtime proof.
    plan['nodes'][2]['config']['outputs']['result']['type']='string'
    assert not validate_plan(task(),plan)['valid']


def test_aggregation_chain_keeps_common_output_available():
    plan=merge_plan();plan['nodes'].insert(-1,{'id':'second','type':'variable-aggregator','config':{'variables':[['merge','output']],'output_type':'string','selection_mode':'first_available'}})
    plan['edges'][-1]['target']='second';plan['edges'].append({'source':'second','target':'end'});plan['nodes'][-1]['config']['outputs'][0]['value_selector']=['second','output']
    assert validate_plan(task(),plan)['valid']


def test_nonancestor_candidate_rejected_even_with_valid_fallback():
    plan=merge_plan();plan['nodes'].append({'id':'other_end','type':'end','config':{'outputs':[{'variable':'value','value_selector':['start','query']}]}});plan['edges'].append({'source':'start','target':'other_end'});cfg(plan)['variables']=[['other_end','value'],['start','query']]
    assert not validate_plan(task(),plan)['valid']


def test_candidate_errors_distinguish_missing_self_nonancestor_and_missing_output():
    plan=merge_plan();cfg(plan)['variables']=[['ghost-secret-<script>','output']]
    errors=validate_plan(task(),plan)['errors']
    assert any(e.startswith('变量聚合 merge：第 1 个候选') and '引用的节点不存在' in e and '必须来自实际上游节点' in e for e in errors)
    assert not any('ghost-secret' in e or '<script>' in e for e in errors)
    plan=merge_plan();cfg(plan)['variables']=[['merge','output']]
    errors=validate_plan(task(),plan)['errors']
    assert any(e.startswith('变量聚合 merge：第 1 个候选') and '自身' in e and '必须来自实际上游节点' in e for e in errors)
    # end exists in the same graph but is downstream of merge, not an ancestor.
    plan=merge_plan();cfg(plan)['variables']=[['end','output']]
    errors=validate_plan(task(),plan)['errors']
    assert any(e.startswith('变量聚合 merge：第 1 个候选') and '不是该聚合的实际上游' in e and '必须来自实际上游节点' in e for e in errors)
    plan=merge_plan();cfg(plan)['variables']=[['ask','does-not-exist']]
    errors=validate_plan(task(),plan)['errors']
    assert any(e.startswith('变量聚合 merge：第 1 个候选') and '引用了不存在的输出变量' in e for e in errors)


def test_uncovered_long_path_shows_head_tail_and_explicit_omission():
    plan=merge_plan();chain=[f'n{i}' for i in range(10)]
    plan['edges']=[e for e in plan['edges'] if not (e['source']=='respond' and e['target']=='merge')]
    previous='respond'
    for node_id in chain:
        plan['nodes'].insert(-1,{'id':node_id,'type':'template-transform','config':{'template':'x','variables':[]}})
        plan['edges'].append({'source':previous,'target':node_id});previous=node_id
    plan['edges'].append({'source':previous,'target':'merge'})
    cfg(plan)['variables']=[['ask','output']]
    first=validate_plan(task(),plan)['errors'];second=validate_plan(task(),plan)['errors']
    assert first==second
    path='start → route → respond → …（省略 8 个中间节点）… → n8 → n9 → merge'
    assert any('没有任何候选' in e and path in e for e in first)


def test_uncovered_path_is_shortest_and_cycle_safe():
    from app.aggregation import validate_aggregation
    nodes={
        'start':{'id':'start','type':'start','config':{}},
        'route':{'id':'route','type':'if-else','config':{}},
        'p':{'id':'p','type':'template-transform','config':{}},
        'a':{'id':'a','type':'template-transform','config':{}},
        'b':{'id':'b','type':'template-transform','config':{}},
        'c':{'id':'c','type':'template-transform','config':{}},
        'merge':{'id':'merge','type':'variable-aggregator','config':{'variables':[['p','output']],'output_type':'string','selection_mode':'first_available'}},
    }
    outputs={'start':set(),'route':set(),'p':{'output'},'a':{'output'},'b':{'output'},'c':{'output'},'merge':set()}
    predecessors={
        'start':set(),'route':{'start'},'p':{'route'},'a':{'route','b'},'b':{'route','a'},'c':{'route','a','b'},
        'merge':{'p','c'},
    }
    # route -> c -> merge is shorter than route -> b -> a -> merge; b <-> a is a cycle.
    errors,_=validate_aggregation(nodes['merge'],nodes,outputs,predecessors,'start','workflow')
    assert any('没有任何候选' in e and 'start → route → c → merge' in e for e in errors)


def test_malicious_selector_values_and_unsafe_ids_not_echoed():
    plan=merge_plan()
    cfg(plan)['variables']=[['<img src=x onerror=alert(1)>','secret-token-xyz'],[123,'output'],['ask','bad<script>']]
    errors=validate_plan(task(),plan)['errors']
    assert not any(marker in e for e in errors for marker in ('<img','onerror','secret-token-xyz','123','bad<script>'))
    assert any(e.startswith('变量聚合 merge：第 1 个候选') and '引用的节点不存在' in e for e in errors)
    assert any(e.startswith('变量聚合 merge：第 2 个候选') and '[节点 ID, 输出变量]' in e for e in errors)
    assert any(e.startswith('变量聚合 merge：第 3 个候选') and '引用了不存在的输出变量' in e for e in errors)
    from app.aggregation import validate_aggregation
    bad='<script>alert(1)</script>'
    nodes={
        'start':{'id':'start','type':'start','config':{}},
        'route':{'id':'route','type':'if-else','config':{}},
        'p':{'id':'p','type':'template-transform','config':{}},
        bad:{'id':bad,'type':'template-transform','config':{}},
        'merge':{'id':'merge','type':'variable-aggregator','config':{'variables':[['p','output']],'output_type':'string','selection_mode':'first_available'}},
    }
    outputs={'start':set(),'route':set(),'p':{'output'},bad:{'output'},'merge':set()}
    predecessors={'start':set(),'route':{'start'},'p':{'route'},bad:{'route'},'merge':{'p',bad}}
    errors,_=validate_aggregation(nodes['merge'],nodes,outputs,predecessors,'start','workflow')
    assert any('没有任何候选' in e and 'start → route → （节点ID已省略） → merge' in e for e in errors)
    assert not any('script' in e for e in errors)


def test_saved_plan_confirmation_and_source_summary(client):
    t=approved(client);result=client.post(f"/api/tasks/{t['id']}/plan",json={'revision':t['revision'],'plan':merge_plan()});assert result.status_code==200,result.text
    t=result.json();assert t['requirements_confirmed'] and not t['configuration_confirmed']
    assert not t['runs'] and not t['dify_app_id']
    result=client.post(f"/api/tasks/{t['id']}/confirm",json={'revision':t['revision'],'kind':'configuration'});assert result.status_code==200,result.text;t=result.json()
    result=client.post(f"/api/tasks/{t['id']}/build",json={'revision':t['revision']});assert result.status_code==200,result.text;t=result.json()
    text=main.artifact_path(t).read_text(encoding='utf-8');summary=summarize(text,'workflow','merge.yaml')
    assert next(n for n in summary['nodes'] if n['id']=='merge')['label']=='变量聚合'
    assert any('分组' in w for w in summary['warnings'])
