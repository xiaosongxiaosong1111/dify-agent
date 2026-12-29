import copy
import pytest
from test_planning import plan
from test_iteration import batch_plan,iteration
from app.planning_scope_summary import summarize

def test_rejected_code_change_summary_has_no_raw_code_or_values():
 before=plan('def main(q):\n    return {"result": "opaque-private-value"}\n');after=copy.deepcopy(before);after['nodes'][1]['config']['code']='def main(q):\n    return q["secret"]\n'
 result=summarize(before,after);assert result['nodes'] and '代码内容变化' in result['nodes'][0]['areas'][0]
 assert 'opaque-private-value' not in str(result) and 'def main' not in str(result) and 'q[' not in str(result)

@pytest.mark.parametrize('change',['order','number','attrs','config','root'])
def test_summary_identifies_scope_areas_without_echoing_identifiers(change):
 before=plan();after=copy.deepcopy(before)
 if change=='order':after['nodes'].reverse()
 elif change=='number':after['nodes'].pop()
 elif change=='attrs':after['nodes'][1]['title']='private-name-not-for-summary'
 elif change=='config':after['nodes'][1]['config']['provider']='private-provider-value'
 else:after['customer_secret_choice']='private-customer-value'
 result=summarize(before,after);assert result['areas'] or result['nodes']
 assert 'private-name' not in str(result) and 'private-provider' not in str(result) and 'private-customer' not in str(result)

def test_nested_scope_summary_uses_position_only():
 before=batch_plan();after=copy.deepcopy(before);iteration(after)['nodes'][0]['config']['code']+='\n# changed scope\n'
 result=summarize(before,after);assert any('内部' in node['position'] for node in result['nodes'])
 assert 'changed scope' not in str(result)

def test_large_changed_graph_is_marked_incomplete_not_silent_empty():
 before={'nodes':[{'id':str(i),'type':'code','config':{'code':'first'}} for i in range(200)],'edges':[]};after=copy.deepcopy(before)
 for node in after['nodes']:node['config']['code']='second'
 result=summarize(before,after);assert result['truncated'] and len(result['nodes'])==100

@pytest.mark.parametrize('before,after',[(None,{}),({},None),({'nodes':None},{'nodes':[]})])
def test_untrusted_structure_returns_uncertain_summary(before,after):
 result=summarize(before,after);assert result['areas']

def test_overdeep_or_cyclic_candidate_is_not_recursed_or_dumped():
 value={'nodes':[]};value['recursive']=value
 result=summarize(value,{});assert result['truncated'] and result['areas'] and not result['nodes']

def test_summary_itself_does_not_change_candidates_or_imply_approval():
 before=plan();after=copy.deepcopy(before);after['nodes'][1]['title']='new';snapshot=copy.deepcopy(after)
 result=summarize(before,after);assert after==snapshot and result['verification']=='rejected_repair_summary' and '不替代' in result['note']

def test_nested_report_and_parent_share_one_cap():
 before={'nodes':[{'id':'container','type':'iteration','config':{'code':'old','nodes':[{'id':str(i),'config':{'code':'old'}} for i in range(100)]}}]}
 after=copy.deepcopy(before);after['nodes'][0]['config']['code']='new'
 for node in after['nodes'][0]['config']['nodes']:node['config']['code']='new'
 result=summarize(before,after)
 assert len(result['nodes'])==100 and result['truncated']

def test_rejected_candidate_summary_is_checkpointed_before_stop(monkeypatch):
 # Disable the local normalizer to exercise the defensive scope boundary:
 # a future repairer must not bypass it or hide its rejection explanation.
 import app.planning as planning
 from test_planning import run,USAGE
 import json,ast
 monkeypatch.setattr(planning,'normalize_draft',lambda candidate,**kwargs:(candidate,[]))
 before=plan('def main(query)\n    return {"result": query}\n')
 after=plan('def main(query):\n    return {"result": query["private-value"]}\n')
 checkpoints=[]
 original=planning.draft_plan
 async def capture(*args,**kwargs):
  arguments=list(args);checkpoint=arguments[7]
  def save():checkpoints.append(copy.deepcopy(arguments[4]));checkpoint()
  arguments[7]=save
  return await original(*arguments,**kwargs)
 monkeypatch.setattr(planning,'draft_plan',capture)
 # test_planning imports draft_plan directly, so bind its invocation as well.
 import test_planning
 monkeypatch.setattr(test_planning,'draft_plan',capture)
 def validate(candidate):
  try:ast.parse(candidate['nodes'][1]['config']['code'])
  except SyntaxError:return {'valid':False,'errors':['Python 代码语法错误']}
  return {'valid':True,'errors':[]}
 result,operation,calls,error=run([(json.dumps(before),USAGE),(json.dumps(after),USAGE)],validate=validate)
 assert result is None and error=='scope_change' and len(calls)==2
 assert checkpoints[-1]['status']=='paused' and checkpoints[-1]['scope_change_summary']==operation['scope_change_summary']
 assert operation['last_candidate']==after and 'private-value' not in str(operation['scope_change_summary'])


def test_summary_reports_mixed_type_changes_and_top_level_without_values():
 before={'schema_version':1,'feature_flag':True,'nodes':[
  {'id':'start','type':'start','config':{'prompt':'private-old-text'}},
  {'id':'code','type':'code','enabled':False,'config':{'code_language':'python3','code':'def main(q):\n    return {"result": q}\n'}},
  {'id':'end','type':'end','config':{'options':{'limit':1},'outputs':[]}},
  {'id':'note','type':'end','config':{'outputs':[]}},
 ],'edges':[]}
 after=copy.deepcopy(before)
 after['feature_flag']=1
 after['nodes'][0]['config']['prompt']='private-new-text'
 after['nodes'][1]['enabled']=0
 after['nodes'][2]['config']['options']['limit']=1.0
 result=summarize(before,after)
 assert '顶层契约、连接或其他选择变化' in result['areas']
 positions={node['position']:node['areas'] for node in result['nodes']}
 assert set(positions)=={'节点 1','节点 2','节点 3'}
 assert any('输入输出' in area for area in positions['节点 1'])
 assert any('节点属性' in area for area in positions['节点 2'])
 assert any('输入输出' in area for area in positions['节点 3'])
 assert not result['truncated']
 assert 'private-old-text' not in str(result) and 'private-new-text' not in str(result)


@pytest.mark.parametrize('container',['iteration','loop'])
def test_summary_reports_type_change_inside_iteration_or_loop(container):
 before={'schema_version':1,'nodes':[
  {'id':'start','type':'start','config':{}},
  {'id':container,'type':container,'config':{'nodes':[
   {'id':'inner','type':'code','config':{'code_language':'python3','code':'def main():\n    return {}\n','variables':[{'required':False}]}}
  ]}},
 ],'edges':[]}
 after=copy.deepcopy(before)
 after['nodes'][1]['config']['nodes'][0]['config']['variables'][0]['required']=0
 result=summarize(before,after)
 nested=[node for node in result['nodes'] if '内部' in node['position']]
 assert nested and any('输入输出' in area for area in nested[0]['areas'])
 assert 'required' not in str(result)


def test_summary_handles_non_json_and_cyclic_values_without_crash():
 before={'nodes':[{'id':'a','type':'end','config':{'v':float('nan')}}],'edges':[]}
 result=summarize(before,copy.deepcopy(before))
 assert result['areas'] or result['nodes'] or result['truncated']
 left={'nodes':[]};right={'nodes':[],'extra':object()}
 assert summarize(left,right)['areas']
 cyclic={'nodes':[]};cyclic['self']=cyclic
 result=summarize(cyclic,{'nodes':[]})
 assert result['truncated'] and result['areas']


@pytest.mark.parametrize('direction',['missing_to_null','null_to_missing'])
def test_summary_distinguishes_missing_config_from_explicit_null_node(direction):
 before={'nodes':[{'id':'a'},{'id':'b','config':{'title':'a'}}]}
 if direction=='null_to_missing':before['nodes'][0]['config']=None
 after=copy.deepcopy(before)
 if direction=='missing_to_null':after['nodes'][0]['config']=None
 else:after['nodes'][0].pop('config')
 after['nodes'][1]['config']['title']='b'
 result=summarize(before,after)
 positions={node['position']:node['areas'] for node in result['nodes']}
 assert set(positions)=={'节点 1','节点 2'}
 assert any('节点配置结构变化' in area for area in positions['节点 1'])
 assert any('输入输出' in area for area in positions['节点 2'])
 assert 'title' not in str(result)


def test_draft_plan_colon_repair_with_business_type_changes_keeps_candidate(monkeypatch):
 import app.planning as planning
 from test_planning import run,USAGE
 import json,ast
 monkeypatch.setattr(planning,'normalize_draft',lambda candidate,**kwargs:(candidate,[]))
 before=plan('def main(query)\n    return {"result": query}\n')
 before['feature_flag']=False
 before['nodes'][2]['config']['outputs'][0]['enabled']=True
 after=copy.deepcopy(before)
 after['nodes'][1]['config']['code']='def main(query):\n    return {"result": query}\n'
 after['feature_flag']=0
 after['nodes'][2]['config']['outputs'][0]['enabled']=1
 def validate(candidate):
  try:ast.parse(candidate['nodes'][1]['config']['code'])
  except SyntaxError:return {'valid':False,'errors':['Python 代码语法错误']}
  return {'valid':True,'errors':[]}
 result,operation,calls,error=run([(json.dumps(before),USAGE),(json.dumps(after),USAGE)],validate=validate)
 assert result is None and error=='scope_change' and len(calls)==2
 assert operation['last_candidate']==after
 summary=operation['scope_change_summary']
 assert '顶层契约、连接或其他选择变化' in summary['areas']
 positions={node['position']:node['areas'] for node in summary['nodes']}
 assert '节点 2' in positions and any('代码内容变化' in area for area in positions['节点 2'])
 assert '节点 3' in positions and any('输入输出' in area for area in positions['节点 3'])
 assert 'def main' not in str(summary) and 'query' not in str(summary) and 'feature_flag' not in str(summary)


def test_draft_plan_colon_repair_without_other_changes_is_accepted(monkeypatch):
 import app.planning as planning
 from test_planning import run,USAGE
 import json,ast
 monkeypatch.setattr(planning,'normalize_draft',lambda candidate,**kwargs:(candidate,[]))
 before=plan('def main(query)\n    return {"result": query}\n')
 after=plan('def main(query):\n    return {"result": query}\n')
 def validate(candidate):
  try:ast.parse(candidate['nodes'][1]['config']['code'])
  except SyntaxError:return {'valid':False,'errors':['Python 代码语法错误']}
  return {'valid':True,'errors':[]}
 result,operation,calls,error=run([(json.dumps(before),USAGE),(json.dumps(after),USAGE)],validate=validate)
 assert result==after and error is None and len(calls)==2
 assert 'scope_change_summary' not in operation
