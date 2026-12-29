import asyncio
import copy,json
import httpx
import pytest,yaml
from test_api import client,approved,create_env
from app import main
from app.dify import DifyClient,DifyError
from app.dsl_roundtrip import parse,merge,digest,validate_preserved
from app.storage import Store

APP='a161d921-8f76-4a42-ad1e-6150a54cf0d8'
CODE='def main(query: str) -> dict:\n    return {"result": query.strip()}\n'


@pytest.fixture(autouse=True)
def forbid_external_calls(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail('AT-18 隔离检查不得访问真实 HTTP、Dify 请求或调用真实模型')
    monkeypatch.setattr(httpx.HTTPTransport, 'handle_request', forbidden)
    monkeypatch.setattr(httpx.AsyncHTTPTransport, 'handle_async_request', forbidden)
    monkeypatch.setattr(main, 'call_model', forbidden)
    monkeypatch.setattr(DifyClient, 'request', forbidden)


def prepared(client):
    env=create_env(client);task=approved(client,env_id=env['id'])
    plan={'schema_version':1,'nodes':[{'id':'start','type':'start','config':{'variables':[{'variable':'query','type':'text-input','required':True}]}},{'id':'code','type':'code','config':{'code_language':'python3','code':CODE,'variables':[{'variable':'query','value_selector':['start','query']}],'outputs':{'result':{'type':'string','children':None}}}},{'id':'end','type':'end','config':{'outputs':[{'variable':'result','value_selector':['code','result']}]}}],'edges':[{'source':'start','target':'code'},{'source':'code','target':'end'}]}
    response=client.post(f"/api/tasks/{task['id']}/plan",json={'revision':task['revision'],'plan':plan});assert response.status_code==200,response.text
    task=response.json()
    for kind in ('requirements','configuration'):task=client.post(f"/api/tasks/{task['id']}/confirm",json={'revision':task['revision'],'kind':kind}).json()
    built=client.post(f"/api/tasks/{task['id']}/build",json={'revision':task['revision']});assert built.status_code==200,built.text
    task=built.json();root=parse(main.artifact_path(task).read_text(encoding='utf-8'),'workflow')
    task.update(dify_app_id=APP,status='imported');task['runs'].append({'id':'original-import','kind':'import','status':'success','revision':task['revision'],'environment_id':env['id'],'result':{'app_id':APP},'dsl_baseline':copy.deepcopy(root)})
    main.save_task(task);return task,root


def changed(root):
    current=copy.deepcopy(root);node=next(n for n in current['workflow']['graph']['nodes'] if n['id']=='code');node['data']['code']=CODE.replace('strip()','strip().upper()');node['position']['x']+=17;return current


def capture(client,task,root):
    response=client.post(f"/api/tasks/{task['id']}/dsl-reference",json={'revision':task['revision'],'content':yaml.safe_dump(root,allow_unicode=True)});assert response.status_code==200,response.text
    return response.json()['task']


def apply(client,task,choices=None):
    if choices:
        preview=client.post(f"/api/tasks/{task['id']}/dsl-merge/preview",json={'revision':task['revision'],'choices':choices});assert preview.status_code==200,preview.text
    else:
        preview=client.get(f"/api/tasks/{task['id']}/dsl-merge");assert preview.status_code==200,preview.text
    p=preview.json()
    result=client.post(f"/api/tasks/{task['id']}/dsl-merge/apply",json={'revision':task['revision'],'reference_id':p['reference_id'],'merge_token':p['merge_token'],'choices':choices or {}})
    return result,p


def test_preserves_manual_code_layout_and_final_file_until_new_approval(client):
    task,root=prepared(client);current=changed(root);captured=capture(client,task,current)
    assert captured['revision']>task['revision'] and not captured['requirements_confirmed'] and not captured['configuration_confirmed'] and not captured['dify_app_id']
    assert captured['dsl_reference']['source']=='uploaded_file' and '未在线核对' in captured['dsl_reference']['baseline_note']
    assert client.post(f"/api/tasks/{task['id']}/build",json={'revision':captured['revision']}).status_code==422
    result,p=apply(client,captured);assert result.status_code==200,(result.text,p['validation'])
    merged=result.json();assert not merged['requirements_confirmed'] and not merged['configuration_confirmed']
    for kind in ('requirements','configuration'):
        response=client.post(f"/api/tasks/{task['id']}/confirm",json={'revision':merged['revision'],'kind':kind});assert response.status_code==200,response.text
    result=client.post(f"/api/tasks/{task['id']}/build",json={'revision':merged['revision']});assert result.status_code==200,result.text
    built=parse(main.artifact_path(result.json()).read_text(encoding='utf-8'),'workflow')
    assert digest(built)==digest(current) and 'upper()' in json.dumps(built)
    assert main.store.get('dsl_reference',captured['dsl_reference']['id'])['current']==current


@pytest.mark.parametrize('pick',['current','generated'])
def test_same_code_conflict_requires_choice_and_preview_matches_final_file(client,pick):
    task,root=prepared(client);captured=capture(client,task,changed(root))
    plan=copy.deepcopy(captured['workflow_plan']);plan['nodes'][1]['config']['code']=CODE.replace('strip()','strip().lower()')
    captured=client.post(f"/api/tasks/{task['id']}/plan",json={'revision':captured['revision'],'plan':plan}).json()
    result,p=apply(client,captured);assert result.status_code==422 and p['unresolved']==1
    path=p['conflicts'][0]['path'];assert path.endswith('/@code/data/code')
    preview=client.post(f"/api/tasks/{task['id']}/dsl-merge/preview",json={'revision':captured['revision'],'choices':{path:pick}}).json()
    assert preview['unresolved']==0 and ('upper()' if pick=='current' else 'lower()') in preview['content']
    result,p=apply(client,captured,{path:pick});assert result.status_code==200,result.text


def two_conflicts(client):
    task,root=prepared(client);current=changed(root)
    code=next(n for n in current['workflow']['graph']['nodes'] if n['id']=='code');code['data']['title']='草稿标题'
    captured=capture(client,task,current)
    plan=copy.deepcopy(captured['workflow_plan'])
    node=next(n for n in plan['nodes'] if n['id']=='code')
    node['config']['code']=CODE.replace('strip()','strip().lower()');node['title']='生成标题'
    response=client.post(f"/api/tasks/{task['id']}/plan",json={'revision':captured['revision'],'plan':plan});assert response.status_code==200,response.text
    task=response.json()
    preview=client.get(f"/api/tasks/{task['id']}/dsl-merge").json()
    assert preview['unresolved']==2
    paths={row['path'] for row in preview['conflicts']}
    code_path=next(path for path in paths if path.endswith('/data/code'))
    title_path=next(path for path in paths if path.endswith('/data/title'))
    return task,code_path,title_path


def select_preview(client,task,choices):
    response=client.post(f"/api/tasks/{task['id']}/dsl-merge/preview",json={'revision':task['revision'],'choices':choices})
    assert response.status_code==200,response.text
    return response.json()


@pytest.mark.parametrize('pick',['current','generated'])
def test_mismatched_selected_preview_token_rejected_then_correct_token_applies(client,pick):
    task,code_path,title_path=two_conflicts(client)
    paths=(code_path,title_path)
    choices={path:pick for path in paths}
    other={path:('generated' if pick=='current' else 'current') for path in paths}
    no_choice=client.get(f"/api/tasks/{task['id']}/dsl-merge").json()
    right=select_preview(client,task,choices)
    wrong=select_preview(client,task,other)
    expected='upper()' if pick=='current' else 'lower()'
    unexpected='lower()' if pick=='current' else 'upper()'
    assert right['unresolved']==0 and expected in right['content'] and unexpected not in right['content']
    assert wrong['document_token']!=right['document_token'] and wrong['merge_token']!=right['merge_token']
    assert right['merge_token']!=no_choice['merge_token']
    if pick=='current':assert right['document_token']==no_choice['document_token']
    before=copy.deepcopy(main.get_task(task['id']))
    reference_before=copy.deepcopy(main.store.get('dsl_reference',task['dsl_reference']['id']))
    wrong_response=client.post(f"/api/tasks/{task['id']}/dsl-merge/apply",json={'revision':task['revision'],'reference_id':wrong['reference_id'],'merge_token':wrong['merge_token'],'choices':choices})
    assert wrong_response.status_code==409,wrong_response.text
    if pick=='current':
        default_response=client.post(f"/api/tasks/{task['id']}/dsl-merge/apply",json={'revision':task['revision'],'reference_id':no_choice['reference_id'],'merge_token':no_choice['merge_token'],'choices':choices})
        assert default_response.status_code==409,default_response.text
    assert main.get_task(task['id'])==before
    assert main.store.get('dsl_reference',task['dsl_reference']['id'])==reference_before
    assert not list((main.DATA_ROOT/task['id']).glob('preserved-*.yaml'))
    result=client.post(f"/api/tasks/{task['id']}/dsl-merge/apply",json={'revision':task['revision'],'reference_id':right['reference_id'],'merge_token':right['merge_token'],'choices':choices})
    assert result.status_code==200,result.text
    merged=result.json()
    assert merged['revision']==task['revision']+1 and not merged['requirements_confirmed'] and not merged['configuration_confirmed']
    assert merged['dsl_overlay']['choices']==choices
    stored=(main.DATA_ROOT/task['id']/merged['dsl_overlay']['filename']).read_text(encoding='utf-8')
    assert digest(parse(stored,'workflow'))==digest(parse(right['content'],'workflow'))
    assert expected in stored and unexpected not in stored


def test_partial_explicit_choices_remain_unresolved_and_reordered_choices_are_equivalent(client):
    task,code_path,title_path=two_conflicts(client)
    no_choice=client.get(f"/api/tasks/{task['id']}/dsl-merge").json()
    empty=select_preview(client,task,{})
    assert empty['merge_token']==no_choice['merge_token'] and empty['document_token']==no_choice['document_token']
    partial=select_preview(client,task,{code_path:'current'})
    assert partial['unresolved']==1
    before=copy.deepcopy(main.get_task(task['id']))
    rejected=client.post(f"/api/tasks/{task['id']}/dsl-merge/apply",json={'revision':task['revision'],'reference_id':partial['reference_id'],'merge_token':partial['merge_token'],'choices':{code_path:'current'}})
    assert rejected.status_code==422,rejected.text
    assert main.get_task(task['id'])==before
    assert not list((main.DATA_ROOT/task['id']).glob('preserved-*.yaml'))
    first=select_preview(client,task,{code_path:'current',title_path:'generated'})
    second=select_preview(client,task,{title_path:'generated',code_path:'current'})
    assert first['merge_token']==second['merge_token'] and first['content']==second['content'] and first['unresolved']==0
    assert first['merge_token']!=partial['merge_token'] and first['merge_token']!=no_choice['merge_token']
    result=client.post(f"/api/tasks/{task['id']}/dsl-merge/apply",json={'revision':task['revision'],'reference_id':second['reference_id'],'merge_token':second['merge_token'],'choices':{code_path:'current',title_path:'generated'}})
    assert result.status_code==200,result.text
    stored=(main.DATA_ROOT/task['id']/result.json()['dsl_overlay']['filename']).read_text(encoding='utf-8')
    assert digest(parse(stored,'workflow'))==digest(parse(first['content'],'workflow'))


def test_editing_after_approval_blocks_silent_drop_or_old_overlay(client):
    task,root=prepared(client);task=capture(client,task,changed(root));result,_=apply(client,task);task=result.json()
    changed_task=client.patch(f"/api/tasks/{task['id']}",json={'configuration':{'opening_statement':'新配置'}}).json()
    assert changed_task['dsl_reference'] and changed_task['dsl_overlay']['revision']!=changed_task['revision']
    client.post(f"/api/tasks/{task['id']}/confirm",json={'revision':changed_task['revision'],'kind':'requirements'})
    response=client.post(f"/api/tasks/{task['id']}/confirm",json={'revision':changed_task['revision'],'kind':'configuration'});assert response.status_code==422 and '保留' in response.text


def test_stale_preview_never_applied_and_unknown_choices_rejected(client):
    task,root=prepared(client);task=capture(client,task,changed(root));p=client.get(f"/api/tasks/{task['id']}/dsl-merge").json()
    payload={'revision':task['revision'],'reference_id':p['reference_id'],'merge_token':'stale','choices':{}}
    assert client.post(f"/api/tasks/{task['id']}/dsl-merge/apply",json=payload).status_code==409
    payload.update(merge_token=p['merge_token'],choices={'/made-up':'current'})
    assert client.post(f"/api/tasks/{task['id']}/dsl-merge/apply",json=payload).status_code==422


def test_unsupported_graph_changes_are_retained_but_not_claimed_completed(client):
    task,root=prepared(client);current=changed(root);current['workflow']['graph']['nodes'][1]['data']['type']='iteration';task=capture(client,task,current)
    result,p=apply(client,task);assert result.status_code==422 and not p['validation']['valid']
    assert 'iteration' in p['content'] and main.store.get('dsl_reference',task['dsl_reference']['id'])['current']==current


def test_discard_requires_explicit_acceptance_preserves_audit_and_invalidates_confirmations(client):
    task,root=prepared(client);task=capture(client,task,changed(root));ref=task['dsl_reference']['id']
    assert client.post(f"/api/tasks/{task['id']}/dsl-reference/discard",json={'revision':task['revision']}).status_code==422
    response=client.post(f"/api/tasks/{task['id']}/dsl-reference/discard",json={'revision':task['revision'],'acknowledge_loss':True});assert response.status_code==200
    t=response.json();assert not t['dsl_reference'] and not t['configuration_confirmed'] and main.store.get('dsl_reference',ref)


@pytest.mark.parametrize('mutation',['duplicate','wrong_mode','wrong_version','secret','token','anchor'])
def test_unsafe_or_mismatched_yaml_not_persisted(client,mutation):
    task,root=prepared(client);content=yaml.safe_dump(root)
    if mutation=='duplicate':content+='\nkind: app\n'
    if mutation=='wrong_mode':root['app']['mode']='advanced-chat';content=yaml.safe_dump(root)
    if mutation=='wrong_version':root['version']='0.6.0';content=yaml.safe_dump(root)
    if mutation=='secret':root['api_key']='secret';content=yaml.safe_dump(root)
    if mutation=='token':root['app']['description']='sk-never-store-this-secret-token';content=yaml.safe_dump(root)
    if mutation=='anchor':content='kind: app\nversion: 0.7.0\napp: &x {mode: workflow}\nagain: *x\n'
    response=client.post(f"/api/tasks/{task['id']}/dsl-reference",json={'revision':task['revision'],'content':content});assert response.status_code==422
    assert not main.store.list('dsl_reference') and not main.get_task(task['id']).get('dsl_reference')


def test_live_read_uses_recorded_source_and_export_errors_never_fallback_to_old_file(client,monkeypatch):
    task,root=prepared(client);seen=[]
    async def export(self,appid):seen.append(appid);return yaml.safe_dump(changed(root))
    monkeypatch.setattr(DifyClient,'export_dsl',export)
    result=client.post(f"/api/tasks/{task['id']}/dsl-reference",json={'revision':task['revision']});assert result.status_code==200 and seen==[APP]
    task=result.json()['task'];assert task['dsl_reference']['source']=='dify_draft'
    async def fail(*args):raise DifyError('权限失败')
    monkeypatch.setattr(DifyClient,'export_dsl',fail)
    ref=task['dsl_reference']['id'];response=client.post(f"/api/tasks/{task['id']}/dsl-reference",json={'revision':task['revision']});assert response.status_code==502
    assert main.get_task(task['id'])['dsl_reference']['id']==ref


def test_source_changes_before_import_abort_before_any_write(client,monkeypatch):
    task,root=prepared(client);current=changed(root)
    async def export(self,appid):return yaml.safe_dump(current)
    monkeypatch.setattr(DifyClient,'export_dsl',export)
    task=client.post(f"/api/tasks/{task['id']}/dsl-reference",json={'revision':task['revision']}).json()['task'];result,_=apply(client,task);task=result.json()
    for kind in ('requirements','configuration'):client.post(f"/api/tasks/{task['id']}/confirm",json={'revision':task['revision'],'kind':kind})
    assert client.post(f"/api/tasks/{task['id']}/build",json={'revision':task['revision']}).status_code==200
    current['app']['description']='再次手动改动'
    async def forbidden(*args):pytest.fail('Source changed; import must not dispatch')
    monkeypatch.setattr(DifyClient,'import_new',forbidden)
    response=client.post(f"/api/tasks/{task['id']}/import",json={'revision':task['revision']});assert response.status_code==502
    run=main.get_task(task['id'])['runs'][-1];assert run['status']=='failed' and '本次未创建' in run['error']


def test_keyed_graph_merge_keeps_independent_nodes_and_deletion_conflict():
    base={'workflow':{'graph':{'nodes':[{'id':'a','v':1},{'id':'b','v':1}],'edges':[]}}}
    current=copy.deepcopy(base);generated=copy.deepcopy(base);current['workflow']['graph']['nodes'][0]['v']=2;generated['workflow']['graph']['nodes'][1]['v']=3
    r=merge(base,current,generated);assert not r['conflicts'] and r['root']['workflow']['graph']['nodes']==[{'id':'a','v':2},{'id':'b','v':3}]
    generated['workflow']['graph']['nodes']=generated['workflow']['graph']['nodes'][1:];r=merge(base,current,generated);assert len(r['conflicts'])==1 and r['conflicts'][0]['generated']['missing']


def test_chatflow_prompt_and_model_parameters_are_preserved_and_structurally_checked(client):
    task=approved(client,app_type='advanced-chat');root=parse(main.compile_current(task)[0],'advanced-chat')
    node=next(n for n in root['workflow']['graph']['nodes'] if n['data']['type']=='llm');node['data']['prompt_template'][0]['text']='保留用户明确的新提示词';node['data']['model']['completion_params']['temperature']=.4
    assert validate_preserved(root)['valid']
    node['data']['prompt_template'][1]['text']='{{#missing.answer#}}';assert not validate_preserved(root)['valid']


def test_native_agent_text_file_is_preserved_without_workflow_projection(client):
    from test_agent_plan import runtime_task
    task=runtime_task(client);task['dify_app_id']=None;main.save_task(task)
    content=main.compile_current(task)[0]
    task=capture(client,task,parse(content,'agent'))
    result=client.get(f"/api/tasks/{task['id']}/dsl-merge");assert result.status_code==200 and result.json()['validation']['valid']
    assert result.json()['parallel_candidates']==[] and result.json()['loop_candidates']==[]
    assert main.store.get('dsl_reference',task['dsl_reference']['id'])['current']['app']['mode']=='agent'


def test_reimport_uses_generation_baseline_so_previous_preserved_changes_survive_next_cycle(client,monkeypatch):
    task,root=prepared(client);current=changed(root);task=capture(client,task,current);result,_=apply(client,task);task=result.json()
    for kind in ('requirements','configuration'):client.post(f"/api/tasks/{task['id']}/confirm",json={'revision':task['revision'],'kind':kind})
    assert client.post(f"/api/tasks/{task['id']}/build",json={'revision':task['revision']}).status_code==200
    new_id='db4cd0c5-358b-4514-8b86-11502487d603'
    async def imported(*args):return {'app_id':new_id,'status':'completed'}
    monkeypatch.setattr(DifyClient,'import_new',imported)
    result=client.post(f"/api/tasks/{task['id']}/import",json={'revision':task['revision']});assert result.status_code==200,result.text
    task=result.json();run=task['runs'][-1];assert run['baseline_kind']=='generation_proposal' and digest(run['dsl_baseline'])==digest(root)
    async def exported(self,appid):assert appid==new_id;return yaml.safe_dump(current)
    monkeypatch.setattr(DifyClient,'export_dsl',exported)
    task=client.post(f"/api/tasks/{task['id']}/dsl-reference",json={'revision':task['revision']}).json()['task']
    result=client.get(f"/api/tasks/{task['id']}/dsl-merge");assert result.status_code==200
    preview=result.json();assert 'upper()' in preview['content'] and not preview['generated_changes'] and preview['unresolved']==0


def test_confirmed_file_tampering_blocks_import_before_any_dispatch(client,monkeypatch):
    task,root=prepared(client);task=capture(client,task,changed(root));result,_=apply(client,task);task=result.json()
    for kind in ('requirements','configuration'):client.post(f"/api/tasks/{task['id']}/confirm",json={'revision':task['revision'],'kind':kind})
    task=client.post(f"/api/tasks/{task['id']}/build",json={'revision':task['revision']}).json()
    main.artifact_path(task).write_text(yaml.safe_dump(root),encoding='utf-8')
    async def forbidden(*args):pytest.fail('Unapproved artifact dispatched')
    monkeypatch.setattr(DifyClient,'import_new',forbidden)
    response=client.post(f"/api/tasks/{task['id']}/import",json={'revision':task['revision']});assert response.status_code==409 and len(main.get_task(task['id'])['runs'])==1


def confirm_and_build(client, task):
    for kind in ('requirements', 'configuration'):
        response = client.post(f"/api/tasks/{task['id']}/confirm", json={'revision': task['revision'], 'kind': kind})
        assert response.status_code == 200, response.text
    response = client.post(f"/api/tasks/{task['id']}/build", json={'revision': task['revision']})
    assert response.status_code == 200, response.text
    return response.json()


def test_manual_changes_plus_new_requirement_survive_reopen_build_and_new_import(client, monkeypatch):
    task, root = prepared(client)
    original_task = copy.deepcopy(task)
    original_file = main.artifact_path(task)
    original_bytes = original_file.read_bytes()
    current = changed(root)
    seen = []

    async def exported(self, app_id):
        seen.append(('export', app_id))
        return yaml.safe_dump(current, allow_unicode=True)

    async def imported(self, content, name):
        seen.append(('import_new', parse(content, 'workflow')))
        return {'app_id': 'isolated-new-app', 'status': 'completed'}

    monkeypatch.setattr(DifyClient, 'export_dsl', exported)
    monkeypatch.setattr(DifyClient, 'import_new', imported)
    response = client.post(f"/api/tasks/{task['id']}/dsl-reference", json={'revision': task['revision']})
    assert response.status_code == 200, response.text
    task = response.json()['task']
    assert task['artifact'] is None and task['dify_app_id'] is None
    assert not task['requirements_confirmed'] and not task['configuration_confirmed']
    assert task['runs'] == original_task['runs']
    reference_id = task['dsl_reference']['id']
    response = client.patch(f"/api/tasks/{task['id']}", json={'requirements': {'rules': '新增要求：输出保留处理结果标题'}})
    assert response.status_code == 200, response.text
    task = response.json()
    plan = copy.deepcopy(task['workflow_plan'])
    plan['nodes'][2]['title'] = '新增要求的处理结果'
    response = client.post(f"/api/tasks/{task['id']}/plan", json={'revision': task['revision'], 'plan': plan})
    assert response.status_code == 200, response.text
    task = response.json()
    before_preview = copy.deepcopy(main.get_task(task['id']))
    preview = client.get(f"/api/tasks/{task['id']}/dsl-merge").json()
    assert preview['unresolved'] == 0 and preview['preserved'] and preview['generated_changes']
    assert main.get_task(task['id']) == before_preview
    result, _ = apply(client, task)
    assert result.status_code == 200, result.text
    task = result.json()
    assert not task['requirements_confirmed'] and not task['configuration_confirmed']
    monkeypatch.setattr(main, 'store', Store(main.store.root))
    assert main.get_task(task['id']) == task
    assert main.store.get('dsl_reference', reference_id)['current'] == current
    task = confirm_and_build(client, task)
    final_root = parse(main.artifact_path(task).read_text(encoding='utf-8'), 'workflow')
    assert digest(final_root) == digest(parse(preview['content'], 'workflow'))
    nodes = {node['id']: node for node in final_root['workflow']['graph']['nodes']}
    assert nodes['code'] == current['workflow']['graph']['nodes'][1]
    assert nodes['end']['data']['title'] == '新增要求的处理结果'
    assert task['artifact']['verification'] == 'static_only'
    response = client.post(f"/api/tasks/{task['id']}/import", json={'revision': task['revision']})
    assert response.status_code == 200, response.text
    assert seen == [('export', APP), ('export', APP), ('import_new', final_root)]
    assert response.json()['dify_app_id'] == 'isolated-new-app'
    assert response.json()['runs'][0] == original_task['runs'][0]
    assert original_file.read_bytes() == original_bytes
    assert main.store.get('dsl_reference', reference_id)['current'] == current


@pytest.mark.parametrize('change', ['revision', 'reference', 'generated'])
def test_preview_bound_to_revision_reference_and_generated_content(client, change):
    task, root = prepared(client)
    task = capture(client, task, changed(root))
    preview = client.get(f"/api/tasks/{task['id']}/dsl-merge").json()
    payload = {'revision': task['revision'], 'reference_id': preview['reference_id'], 'merge_token': preview['merge_token'], 'choices': {}}
    if change == 'reference':
        task = capture(client, task, root)
        payload['revision'] = task['revision']
    else:
        plan = copy.deepcopy(task['workflow_plan'])
        plan['nodes'][2]['title'] = '本次新增要求'
        response = client.post(f"/api/tasks/{task['id']}/plan", json={'revision': task['revision'], 'plan': plan})
        assert response.status_code == 200, response.text
        task = response.json()
        if change == 'generated':
            payload['revision'] = task['revision']
    before = copy.deepcopy(main.get_task(task['id']))
    response = client.post(f"/api/tasks/{task['id']}/dsl-merge/apply", json=payload)
    assert response.status_code == 409, response.text
    assert main.get_task(task['id']) == before and not before.get('dsl_overlay')
    assert not list((main.DATA_ROOT / task['id']).glob('preserved-*.yaml'))


@pytest.mark.parametrize('mismatch', ['missing_baseline', 'wrong_app', 'wrong_environment'])
def test_missing_or_foreign_import_baseline_rejected_before_export(client, monkeypatch, mismatch):
    task, _ = prepared(client)
    if mismatch == 'missing_baseline':
        task['runs'] = []
    elif mismatch == 'wrong_app':
        task['runs'][0]['result']['app_id'] = 'other-app'
    else:
        task['runs'][0]['environment_id'] = 'other-environment'
    main.save_task(task)
    before = copy.deepcopy(main.get_task(task['id']))

    async def forbidden(*args):
        pytest.fail('缺少匹配基线时不能读取外部草稿')

    monkeypatch.setattr(DifyClient, 'export_dsl', forbidden)
    response = client.post(f"/api/tasks/{task['id']}/dsl-reference", json={'revision': task['revision']})
    assert response.status_code == 422 and '基线' in response.text
    assert main.get_task(task['id']) == before and not main.store.list('dsl_reference')


@pytest.mark.parametrize('failure', ['permission', 'timeout', 'invalid_yaml'])
def test_import_source_recheck_failure_keeps_reference_and_never_creates_app(client, monkeypatch, failure):
    task, root = prepared(client)
    current = changed(root)

    async def exported(*args):
        return yaml.safe_dump(current)

    monkeypatch.setattr(DifyClient, 'export_dsl', exported)
    response = client.post(f"/api/tasks/{task['id']}/dsl-reference", json={'revision': task['revision']})
    assert response.status_code == 200, response.text
    task = response.json()['task']
    result, _ = apply(client, task)
    assert result.status_code == 200, result.text
    task = confirm_and_build(client, result.json())
    reference = main.store.get('dsl_reference', task['dsl_reference']['id'])
    artifact_bytes = main.artifact_path(task).read_bytes()

    async def failed_export(*args):
        if failure == 'invalid_yaml':
            return 'invalid: [yaml'
        raise DifyError('权限不足' if failure == 'permission' else '读取超时')

    async def forbidden(*args):
        pytest.fail('无法核对最新草稿时不得创建应用')

    monkeypatch.setattr(DifyClient, 'export_dsl', failed_export)
    monkeypatch.setattr(DifyClient, 'import_new', forbidden)
    response = client.post(f"/api/tasks/{task['id']}/import", json={'revision': task['revision']})
    assert response.status_code == 502 and '本次未创建应用' in response.text
    saved = main.get_task(task['id'])
    assert saved['dify_app_id'] is None and saved['runs'][:-1] == task['runs']
    assert saved['runs'][-1]['status'] == 'failed' and saved['runs'][-1]['revision'] == task['revision']
    assert main.artifact_path(saved).read_bytes() == artifact_bytes
    assert main.store.get('dsl_reference', reference['id']) == reference


@pytest.mark.parametrize('change', ['revision', 'environment_address'])
def test_changes_during_draft_read_never_persist_stale_reference(client, monkeypatch, change):
    task, root = prepared(client)
    concurrent = []

    async def exported(*args):
        if change == 'revision':
            response = await asyncio.to_thread(client.patch, f"/api/tasks/{task['id']}", json={'requirements': {'rules': '读取期间的新要求'}})
            assert response.status_code == 200, response.text
        else:
            env = main.store.get('environment', task['environment_id'])
            env['base_url'] = 'https://changed.invalid'
            main.store.put('environment', env['id'], env)
        concurrent.append(copy.deepcopy(main.get_task(task['id'])))
        return yaml.safe_dump(changed(root))

    monkeypatch.setattr(DifyClient, 'export_dsl', exported)
    response = client.post(f"/api/tasks/{task['id']}/dsl-reference", json={'revision': task['revision']})
    assert response.status_code == 409, response.text
    assert not main.store.list('dsl_reference')
    assert main.get_task(task['id']) == concurrent[0]


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)


def test_conflict_same_long_prefix_reports_bounded_windows_and_distinct_choices():
    prefix = 'same prompt ' * 300
    base, current, generated = prefix + '基线尾', prefix + '当前尾', prefix + '本次尾'
    result = merge({'prompt': base}, {'prompt': current}, {'prompt': generated})
    assert len(result['conflicts']) == 1 and result['unresolved'] == 1
    assert result['root']['prompt'] == current
    conflict = result['conflicts'][0]
    comparison = conflict['comparison']
    assert comparison['version'] == 1 and '短值' in comparison['note'] and 'Unicode' in comparison['note']
    for side, text in (('base', base), ('current', current), ('generated', generated)):
        assert comparison['values'][side] == {'length': len(canonical(text)), 'truncated': True}
        assert conflict[side]['truncated'] and conflict[side]['preview'] == json.dumps(text, ensure_ascii=False, sort_keys=True)[:3000]
    assert set(comparison['windows']) == {'base_current', 'base_generated', 'current_generated'}
    expected = {'base_current': (base, current, '基线', '当前'), 'base_generated': (base, generated, '基线', '本次'), 'current_generated': (current, generated, '当前', '本次')}
    for key, (old, new, old_diff, new_diff) in expected.items():
        window = comparison['windows'][key]
        assert window['before_length'] == len(canonical(old)) and window['after_length'] == len(canonical(new))
        assert window['common_prefix'] == window['first_difference'] == 1 + len(prefix)
        assert window['common_suffix'] == len('尾"')
        assert window['before']['middle_length'] == window['after']['middle_length'] == 2
        assert window['before']['different'] == old_diff and window['after']['different'] == new_diff
        assert window['before']['prefix_omitted'] and window['after']['prefix_omitted']
        assert window['before']['prefix'] == window['after']['prefix'] == prefix[-80:]
        assert window['before']['suffix'] == window['after']['suffix'] == '尾"'
        assert not window['before']['suffix_omitted'] and not window['before']['different_omitted']
        assert window['before']['different_omitted'] is False and window['context_limit'] == 80 and window['different_limit'] == 160
        assert 'Unicode' in window['note'] and '相同内容' in window['note'] and '原文件偏移' in window['note']
    serialized = json.dumps(result['conflicts'], ensure_ascii=False)
    assert base not in serialized and current not in serialized and generated not in serialized
    assert len(serialized) < 20000
    picked_current = merge({'prompt': base}, {'prompt': current}, {'prompt': generated}, {'/prompt': 'current'})
    picked_generated = merge({'prompt': base}, {'prompt': current}, {'prompt': generated}, {'/prompt': 'generated'})
    assert picked_current['root'] == {'prompt': current} and picked_generated['root'] == {'prompt': generated}
    assert picked_current['root'] != picked_generated['root'] and picked_current['unresolved'] == picked_generated['unresolved'] == 0
    assert picked_current['conflicts'][0]['choice'] == 'current' and picked_generated['conflicts'][0]['choice'] == 'generated'


def test_conflict_windows_count_unicode_characters_and_exact_short_text_is_sorted():
    common = '中文😀' * 1500
    base, current, generated = common + '旧😀', common + '新🚀', common + '新😀'
    result = merge({'prompt': base}, {'prompt': current}, {'prompt': generated})
    comparison = result['conflicts'][0]['comparison']
    window = comparison['windows']['base_current']
    prefix_text = '"' + common
    assert window['common_prefix'] == len(prefix_text)
    assert window['before_length'] == len(canonical(base)) == len(prefix_text) + len('旧😀"')
    assert window['before']['prefix'] == window['after']['prefix'] == prefix_text[-80:]
    assert '😀' in window['before']['prefix']
    assert window['before']['different'] == '旧😀' and window['after']['different'] == '新🚀'
    assert window['common_suffix'] == len('"') and window['before']['middle_length'] == window['after']['middle_length'] == 2
    window = comparison['windows']['base_generated']
    assert window['common_prefix'] == len(prefix_text) and window['common_suffix'] == len('😀"')
    assert window['before']['different'] == '旧' and window['after']['different'] == '新'
    assert window['before']['suffix'] == '😀"'
    short = merge({'x': 0}, {'x': {'b': '新😀', 'a': '旧'}}, {'x': ['中', {'z': 1, 'a': 2}]})['conflicts'][0]['comparison']
    assert short['values']['current'] == {'text': '{"a":"旧","b":"新😀"}', 'length': 18, 'truncated': False}
    assert short['values']['generated'] == {'text': '["中",{"a":2,"z":1}]', 'length': 19, 'truncated': False}


def test_conflict_comparison_distinguishes_missing_from_null_and_missing_windows():
    result = merge({}, {'v': None}, {'v': 1})
    conflict = result['conflicts'][0]
    comparison = conflict['comparison']
    assert comparison['values']['base'] == {'missing': True}
    assert comparison['values']['current'] == {'text': 'null', 'length': 4, 'truncated': False}
    assert comparison['values']['generated'] == {'text': '1', 'length': 1, 'truncated': False}
    assert comparison['windows'] is None and conflict['base'] == {'missing': True} and conflict['current']['value'] is None
    long = '长' * 4000
    result = merge({}, {'v': long}, {'v': None})
    comparison = result['conflicts'][0]['comparison']
    assert comparison['values']['base'] == {'missing': True}
    assert comparison['values']['current'] == {'length': len(canonical(long)), 'truncated': True}
    assert comparison['values']['generated'] == {'text': 'null', 'length': 4, 'truncated': False}
    assert comparison['windows']['base_current'] is None and comparison['windows']['base_generated'] is None
    window = comparison['windows']['current_generated']
    assert window['before_length'] == len(canonical(long)) and window['after_length'] == 4
    assert window['first_difference'] == 0 and window['before']['different_omitted'] and not window['after']['different_omitted']
    assert window['after']['different'] == 'null' and len(window['before']['different']) == 160


def test_conflict_comparison_keeps_exact_large_integers_and_sorted_object_keys():
    first, second = 9007199254740993001, 9007199254740993002
    comparison = merge({'n': 0}, {'n': first}, {'n': second})['conflicts'][0]['comparison']
    assert comparison['values']['base'] == {'text': '0', 'length': 1, 'truncated': False}
    assert comparison['values']['current']['text'] == '9007199254740993001'
    assert comparison['values']['generated']['text'] == '9007199254740993002'
    assert comparison['values']['current']['text'] != comparison['values']['generated']['text']
    comparison = merge({'v': [{'b': 1, 'a': 2}]}, {'v': [{'b': first, 'a': 2}]}, {'v': [{'b': second, 'a': 2}]})['conflicts'][0]['comparison']
    assert comparison['values']['base']['text'] == '[{"a":2,"b":1}]'
    assert comparison['values']['current']['text'] == '[{"a":2,"b":9007199254740993001}]'
    assert comparison['values']['generated']['text'] == '[{"a":2,"b":9007199254740993002}]'


def test_merge_keeps_legacy_conflict_shape_and_adds_comparison_only_to_conflicts():
    result = merge({'a': 1, 'b': 1, 'c': 1}, {'a': 2, 'b': 1, 'c': 3}, {'a': 2, 'b': 2, 'c': 2})
    assert len(result['generated_changes']) == 1 and not result['preserved'] and len(result['conflicts']) == 1
    assert 'comparison' not in result['generated_changes'][0]
    conflict = result['conflicts'][0]
    assert conflict['path'] == '/c' and conflict['base'] == {'value': 1} and conflict['current'] == {'value': 3} and conflict['generated'] == {'value': 2}
    assert conflict['recommendation'] == 'current' and conflict['reason'] and 'choice' not in conflict
    assert conflict['comparison']['values']['current'] == {'text': '3', 'length': 1, 'truncated': False}
    assert result['root'] == {'a': 2, 'b': 2, 'c': 3} and result['unresolved'] == 1
