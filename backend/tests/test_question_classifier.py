import copy
import pytest,yaml
from test_api import client,approved
from app import main
from app.workflow_plan import validate_plan,compile_workflow_plan
from app.model_parameters import needs_task_model
from app.declared_types import resolve

def plan(mode='workflow'):
 return {'schema_version':1,'nodes':[{'id':'start','type':'start','config':{'variables':[{'variable':'query','type':'text-input','required':True}] if mode=='workflow' else []}},{'id':'route','type':'question-classifier','title':'客户诉求分类','config':{'classes':[{'id':'other','name':'不明确或不属于购买咨询的问题','label':'其他／追问'},{'id':'sales','name':'明确咨询购买、产品或价格的问题','label':'售前'}],'query_variable_selector':['start','query'] if mode=='workflow' else ['sys','query'],'instruction':'先区分类别，不明确则选other。','unmatched_policy':{'behavior':'first_class','class_id':'other'}}},{'id':'other_reply','type':'template-transform','config':{'template':'请补充您的具体需求。','variables':[]}},{'id':'sales_reply','type':'template-transform','config':{'template':'购买咨询。','variables':[]}},{'id':'end','type':'end' if mode=='workflow' else 'answer','config':{'outputs':[{'variable':'route','value_selector':['route','class_id']}]} if mode=='workflow' else {'answer':'分类：{{#route.class_label#}}'}}], 'edges':[{'source':'start','target':'route'},{'source':'route','source_handle':'other','target':'other_reply'},{'source':'route','source_handle':'sales','target':'sales_reply'},{'source':'other_reply','target':'end'},{'source':'sales_reply','target':'end'}]}

@pytest.mark.parametrize('mode',['workflow','advanced-chat'])
def test_classifier_compiles_native_model_classes_handles_and_outputs(client,mode):
 task=approved(client,app_type=mode);graph=plan(mode);response=validate_plan(task,graph);assert response['valid'],response
 task['workflow_plan']=graph;content,_=compile_workflow_plan(task);doc=yaml.safe_load(content);node=next(n for n in doc['workflow']['graph']['nodes'] if n['id']=='route')
 assert node['data']['type']=='question-classifier' and node['data']['classes']==graph['nodes'][1]['config']['classes']
 assert node['data']['model']['provider']==task['configuration']['dify_model_provider'] and not node['data']['vision']['enabled']
 assert {e['sourceHandle'] for e in doc['workflow']['graph']['edges'] if e['source']=='route'}=={'other','sales'}
 assert 'unmatched_policy' not in node['data'] and any('classes 第一项' in w for w in response['warnings'])
 assert needs_task_model(graph) and resolve({'route':graph['nodes'][1]},['route','class_label'])=='string'

@pytest.mark.parametrize('mutation',['missing_policy','wrong_fallback','error_fallback','duplicate_id','duplicate_name','confidence','file','bad_query','unknown_branch','missing_branch','default_handle','dynamic_class'])
def test_unconfirmed_or_unsupported_routing_choices_are_refused(client,mutation):
 task=approved(client);graph=plan();cfg=graph['nodes'][1]['config']
 if mutation=='missing_policy':cfg.pop('unmatched_policy')
 elif mutation=='wrong_fallback':cfg['unmatched_policy']['class_id']='sales'
 elif mutation=='error_fallback':cfg['unmatched_policy']['behavior']='error'
 elif mutation=='duplicate_id':cfg['classes'][1]['id']='other'
 elif mutation=='duplicate_name':cfg['classes'][1]['name']=cfg['classes'][0]['name']
 elif mutation=='confidence':cfg['confidence_threshold']=.8
 elif mutation=='file':cfg['vision']={'enabled':True}
 elif mutation=='bad_query':cfg['query_variable_selector']=['route','class_name']
 elif mutation=='unknown_branch':graph['edges'][1]['source_handle']='false'
 elif mutation=='missing_branch':graph['edges'].pop(1)
 elif mutation=='default_handle':graph['edges'][1].pop('source_handle')
 else:cfg['classes'][0]['name']='{{#sys.query#}}'
 result=validate_plan(task,graph);assert not result['valid'] and result['errors']

def test_classifier_camelcase_explicit_handle_and_independent_model_are_preserved(client):
 task=approved(client);graph=plan();cfg=graph['nodes'][1]['config'];cfg['model']={'provider':'test/provider','name':'test-model','mode':'chat','completion_params':{'temperature':0,'max_tokens':512}}
 for edge in graph['edges']:
  if edge['source']=='route':edge['sourceHandle']=edge.pop('source_handle')
 result=validate_plan(task,graph);assert result['valid'],result
 assert not needs_task_model(graph);task['workflow_plan']=graph;content,_=compile_workflow_plan(task)
 native=next(n for n in yaml.safe_load(content)['workflow']['graph']['nodes'] if n['id']=='route');assert native['data']['model']==cfg['model']

def test_classifier_inherited_model_missing_is_explicit_pending_dependency(client):
 task=approved(client);graph=plan();task['configuration']['dify_model_provider']='';task['configuration']['dify_model']=''
 result=validate_plan(task,graph);assert result['valid'] and needs_task_model(graph)
 assert any('尚未配置真实' in warning for warning in result['warnings'])

def test_classifier_split_then_merge_has_no_shared_target_warning(client):
 task=approved(client);graph=plan();result=validate_plan(task,graph)
 assert result['valid'],result
 assert not any('直接共用目标' in warning for warning in result['warnings'])

@pytest.mark.parametrize('mode',['workflow','advanced-chat'])
def test_classifier_partial_shared_target_warns_once_and_still_compiles(client,mode):
 task=approved(client,app_type=mode);graph=plan(mode);cfg=graph['nodes'][1]['config']
 cfg['classes'].append({'id':'support','name':'明确咨询使用支持或其他售后处理的问题','label':'支持'})
 graph['edges'].append({'source':'route','source_handle':'support','target':'other_reply'})
 result=validate_plan(task,graph);assert result['valid'],result
 warnings=[warning for warning in result['warnings'] if '直接共用目标' in warning]
 assert len(warnings)==1
 warning=warnings[0]
 assert warning.startswith('分类 route 的类别 other、support 直接共用目标 other_reply，')
 assert 'sales' not in warning
 assert '直接连线未分开' in warning and '请确认是否有意共用' in warning
 assert '先分别处理' in warning and '使用 class_id／class_name／class_label 区分类别' in warning
 task['workflow_plan']=graph;content,checked=compile_workflow_plan(task);assert checked['valid'],checked
 edges=[edge for edge in yaml.safe_load(content)['workflow']['graph']['edges'] if edge['source']=='route']
 assert {edge['sourceHandle'] for edge in edges}=={'other','sales','support'}
 assert {'other','support'} <= {edge['sourceHandle'] for edge in edges if edge['target']=='other_reply'}

def test_classifier_all_classes_shared_camelcase_warns_and_compiles(client):
 task=approved(client);graph=plan()
 graph['nodes']=[node for node in graph['nodes'] if node['id']!='sales_reply']
 graph['edges']=[edge for edge in graph['edges'] if edge.get('source')!='sales_reply' and edge.get('target')!='sales_reply']
 for edge in graph['edges']:
  if edge['source']=='route':
   edge['sourceHandle']=edge.pop('source_handle');edge['target']='other_reply'
 graph['edges'].append({'source':'route','sourceHandle':'sales','target':'other_reply'})
 result=validate_plan(task,graph);assert result['valid'],result
 warnings=[warning for warning in result['warnings'] if '直接共用目标' in warning]
 assert len(warnings)==1 and warnings[0].startswith('分类 route 的类别 other、sales 直接共用目标 other_reply，')
 task['workflow_plan']=graph;content,checked=compile_workflow_plan(task);assert checked['valid'],checked
 edges=[edge for edge in yaml.safe_load(content)['workflow']['graph']['edges'] if edge['source']=='route']
 assert {edge['sourceHandle'] for edge in edges}=={'other','sales'}
 assert {edge['target'] for edge in edges}=={'other_reply'}

@pytest.mark.parametrize('mutation',['unknown_handle','missing_target','missing_branch','duplicate_handle','missing_handle','bad_target_handle'])
def test_shared_target_warning_not_amplified_on_malformed_edges(client,mutation):
 task=approved(client);graph=plan()
 graph['nodes']=[node for node in graph['nodes'] if node['id']!='sales_reply']
 for edge in graph['edges']:
  if edge['source']=='route' and edge['source_handle']=='sales':edge['target']='other_reply'
 graph['edges']=[edge for edge in graph['edges'] if edge.get('source')!='sales_reply' and edge.get('target')!='sales_reply']
 sales_edge=next(edge for edge in graph['edges'] if edge.get('source_handle')=='sales')
 if mutation=='unknown_handle':sales_edge['source_handle']='false'
 elif mutation=='missing_target':sales_edge.pop('target')
 elif mutation=='missing_branch':graph['edges'].remove(sales_edge)
 elif mutation=='duplicate_handle':sales_edge['source_handle']='other'
 elif mutation=='missing_handle':sales_edge.pop('source_handle')
 else:sales_edge['target_handle']='wrong'
 result=validate_plan(task,graph);assert not result['valid'] and result['errors']
 assert not any('直接共用目标' in warning for warning in result['warnings'])

def test_unrelated_missing_exit_does_not_swallow_shared_target_warning(client):
 task=approved(client);graph=plan()
 graph['nodes']=[node for node in graph['nodes'] if node['id']!='sales_reply']
 for edge in graph['edges']:
  if edge['source']=='route' and edge['source_handle']=='sales':edge['target']='other_reply'
 graph['edges']=[edge for edge in graph['edges'] if edge.get('source')!='sales_reply' and edge.get('target')!='sales_reply']
 graph['nodes'] += [
  {'id':'check','type':'if-else','config':{'cases':[{'case_id':'ok','logical_operator':'and','conditions':[{'variable_selector':['other_reply','output'],'varType':'string','comparison_operator':'contains','value':'x'}]}]}},
  {'id':'extra','type':'template-transform','config':{'template':'后续处理。','variables':[]}},
 ]
 graph['edges'] += [
  {'source':'other_reply','target':'check'},
  {'source':'check','source_handle':'ok','target':'extra'},
  {'source':'extra','target':'end'},
 ]
 result=validate_plan(task,graph)
 assert not result['valid']
 assert any('if-else check' in error and "'false'" in error for error in result['errors'])
 assert any(warning.startswith('分类 route 的类别 other、sales 直接共用目标 other_reply，') for warning in result['warnings'])
