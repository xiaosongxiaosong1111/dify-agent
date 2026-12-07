"""Normal-page Workflow dual delivery and post-delivery failure chain (414).

All model/Dify transports are fake. The task starts from the public POST /api/tasks
contract and never uses test_api.create/approved, main.store.put, save_task or
/intake/manual to seed business state.
"""
import copy
import hashlib
import io
import json
import zipfile

import httpx
import pytest

from test_api import client, planning_provider
from app import main


USAGE = {'prompt_tokens': 100, 'completion_tokens': 30}
REQUIRED_FALSE = ('platform_checked', 'business_verified', 'network_requested', 'task_changed')

REQ = {
    'goal': '将单条公开文本转成大写，仅完成这一次文本转换。',
    'audience': '内部演示用户。',
    'input': '必填文本 query；空白时提示重新输入。',
    'output': '返回 result 字符串，内容为大写文本。',
    'rules': '去除首尾空白后转成大写，不改动内部空白。',
    'knowledge': '不使用额外资料或外部服务，仅做本地文本转换。',
    'exceptions': '空白输入返回「请输入非空文本」；失败时不伪造成功。',
    'tests': '输入 abc 返回 ABC；输入空白返回「请输入非空文本」。',
}
FIRST_MESSAGE = '\n'.join(REQ.values())
EDIT_MESSAGE = '请把空白输入的固定回复改成「请填写非空文本」，其余规则保持不变。'
NEW_EXCEPTIONS = '空白输入返回「请填写非空文本」；失败时不伪造成功。'
INVALID_MESSAGE = '请重新核对需求来源，不要修改任何规则。'


def _plan(code):
    return {
        'schema_version': 1,
        'nodes': [
            {'id': 'start', 'type': 'start', 'config': {'variables': [
                {'variable': 'query', 'label': '问题', 'type': 'text-input', 'required': True}]}},
            {'id': 'code', 'type': 'code', 'config': {
                'code_language': 'python3', 'code': code,
                'variables': [{'variable': 'query', 'value_selector': ['start', 'query']}],
                'outputs': {'result': {'type': 'string', 'children': None}}}},
            {'id': 'end', 'type': 'end', 'config': {'outputs': [
                {'variable': 'result', 'value_selector': ['code', 'result']}]}},
        ],
        'edges': [{'source': 'start', 'target': 'code'}, {'source': 'code', 'target': 'end'}],
    }


FIRST_CODE = (
    "def main(query: str) -> dict:\n"
    "    text = query.strip()\n"
    "    if not text:\n"
    "        return {'result': '请输入非空文本'}\n"
    "    return {'result': text.upper()}\n"
)
SECOND_CODE = FIRST_CODE.replace('请输入非空文本', '请填写非空文本')
FIRST_PLAN = _plan(FIRST_CODE)
SECOND_PLAN = copy.deepcopy(FIRST_PLAN)
SECOND_PLAN['nodes'][1]['config']['code'] = SECOND_CODE
INVALID_PLAN = {'schema_version': 1, 'nodes': [], 'edges': []}


@pytest.fixture(autouse=True)
def forbid_transport(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail('414必须只使用假模型/假Dify传输')

    monkeypatch.setattr(httpx.HTTPTransport, 'handle_request', forbidden)
    monkeypatch.setattr(httpx.AsyncHTTPTransport, 'handle_async_request', forbidden)
    monkeypatch.setattr(main.DifyClient, 'request', forbidden)
    monkeypatch.setattr(main, 'call_model', forbidden)


def _bundle(client, task):
    return client.get(f"/api/tasks/{task['id']}/delivery-bundle", params={'revision': task['revision']})


def _unpack(response):
    assert response.status_code == 200, response.text
    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        assert archive.testzip() is None
        files = {name: archive.read(name) for name in archive.namelist()}
    manifest = json.loads(files['manifest.json'])
    assert set(files) == set(manifest['files']) | {'manifest.json'}
    for name, row in manifest['files'].items():
        assert len(files[name]) == row['bytes']
        assert hashlib.sha256(files[name]).hexdigest() == row['sha256']
    return files, manifest


def _plan_without_code(plan):
    value = copy.deepcopy(plan)
    value['nodes'][1]['config'].pop('code')
    return value


def _synthetic_result(code, query):
    # Only the author's literal fixture code; never a supplier or Dify call.
    scope = {}
    exec(code, scope)
    return scope['main'](query)


def test_synthetic_plan_codes_match_declared_business():
    """Synthetic fixture behaviour only; not a Dify or supplier run."""
    assert FIRST_CODE.count('请输入非空文本') == 1
    assert SECOND_CODE == FIRST_CODE.replace('请输入非空文本', '请填写非空文本')
    assert SECOND_CODE.count('请填写非空文本') == 1
    assert FIRST_CODE != SECOND_CODE and FIRST_PLAN != SECOND_PLAN
    assert _plan_without_code(FIRST_PLAN) == _plan_without_code(SECOND_PLAN)
    assert FIRST_PLAN['nodes'][1]['config']['code'] == FIRST_CODE
    assert SECOND_PLAN['nodes'][1]['config']['code'] == SECOND_CODE

    for query, expected in {'  Ab  c  ': 'AB  C', 'a b': 'A B', 'A  B': 'A  B'}.items():
        for code in (FIRST_CODE, SECOND_CODE):
            assert _synthetic_result(code, query) == {'result': expected}
        assert _synthetic_result(FIRST_CODE, query) == _synthetic_result(SECOND_CODE, query)
    for blank in ('', '   ', '\t\n'):
        assert _synthetic_result(FIRST_CODE, blank) == {'result': '请输入非空文本'}
        assert _synthetic_result(SECOND_CODE, blank) == {'result': '请填写非空文本'}
        assert _synthetic_result(FIRST_CODE, blank) != _synthetic_result(SECOND_CODE, blank)


def test_normal_workflow_dual_delivery_and_failure_chain(client, monkeypatch):
    planning_provider(client)
    interview_contexts = []
    plan_contexts = []

    async def model(provider, key, messages, **kwargs):
        prompt = messages[1]['content']
        if prompt.startswith('当前任务资料：'):
            context = json.loads(prompt.removeprefix('当前任务资料：'))
            interview_contexts.append(context)
            topics = [row['id'] for row in context['intake_standard']]
            assert set(topics) == set(REQ)
            if len(interview_contexts) == 1:
                source = next(row for row in context['intake_sources']
                              if row['kind'] == 'message' and row['text'] == FIRST_MESSAGE)
                checks = [{
                    'topic': topic, 'status': 'complete', 'detail': '原始用户消息已逐字说明该项。',
                    'evidence': [{'kind': 'message', 'id': source['id'], 'quote': REQ[topic]}],
                } for topic in topics]
                result = {
                    'message': '需求已按原始说明整理，请复核。',
                    'requirements_patch': dict(REQ),
                    'intake_review': {'schema_version': 1, 'checks': checks, 'questions': []},
                }
            elif len(interview_contexts) == 2:
                source = next(row for row in context['intake_sources']
                              if row['kind'] == 'message' and row['text'] == EDIT_MESSAGE)
                review = copy.deepcopy(context['previous_intake'])
                for row in review['checks']:
                    if row['topic'] == 'exceptions':
                        row['evidence'] = [{'kind': 'message', 'id': source['id'], 'quote': '请填写非空文本'}]
                result = {
                    'message': '已记录新的空白输入回复，其余规则保持。',
                    'requirements_patch': {'exceptions': NEW_EXCEPTIONS},
                    'intake_review': review,
                }
            else:
                source = next(row for row in context['intake_sources']
                              if row['kind'] == 'message' and row['text'] == INVALID_MESSAGE)
                review = copy.deepcopy(context['previous_intake'])
                for row in review['checks']:
                    if row['topic'] == 'goal':
                        row['evidence'] = [{'kind': 'message', 'id': source['id'],
                                            'quote': '用户从未说过的伪造来源'}]
                result = {'message': '请核对来源。', 'requirements_patch': {}, 'intake_review': review}
            return json.dumps(result, ensure_ascii=False), USAGE

        context = json.loads(prompt)
        plan_contexts.append(context)
        if len(plan_contexts) == 1:
            assert context['existing_plan_context'] is None
            assert context['requirements'] == REQ
            assert context['intake_assessment']['can_confirm'] is True
            return json.dumps(FIRST_PLAN, ensure_ascii=False), USAGE
        if len(plan_contexts) == 2:
            baseline = context['existing_plan_context']
            assert baseline is not None and baseline['plan'] == FIRST_PLAN
            assert baseline['baseline_revision'] == first['revision']
            assert baseline['changed_requirements_fields'] == ['exceptions']
            assert context['requirements'] == {**REQ, 'exceptions': NEW_EXCEPTIONS}
            return json.dumps(SECOND_PLAN, ensure_ascii=False), USAGE
        assert context['existing_plan_context'] is not None
        return json.dumps(INVALID_PLAN, ensure_ascii=False), USAGE

    monkeypatch.setattr(main, 'call_model', model)

    created = client.post('/api/tasks', json={'name': '414公开Workflow连续链', 'app_type': 'workflow'})
    assert created.status_code == 201, created.text
    task = created.json()
    url = f"/api/tasks/{task['id']}"
    assert task['intake_required'] is True
    assert task['environment_id'] is None
    assert not any(task['requirements'].values())

    # A: original message source -> model intake -> confirm -> model plan -> build -> ZIP
    response = client.post(f'{url}/messages', json={'revision': task['revision'], 'content': FIRST_MESSAGE})
    assert response.status_code == 200, response.text
    task = response.json()
    assert len(interview_contexts) == 1
    intake = client.get(f'{url}/intake').json()
    assert intake['can_confirm'] is True
    assert {row['id'] for row in intake['standard']} == set(REQ)
    assert task['requirements'] == REQ
    assert task['requirements_confirmed'] is False
    assert task['workflow_plan'] is None and task['artifact'] is None

    configuration = {
        'dify_model_provider': 'test/provider',
        'dify_model': 'test-model',
        'resource_plan': '仅生成本机静态成果，不导入Dify。',
    }
    response = client.patch(url, json={'configuration': configuration, 'expected_revision': task['revision']})
    assert response.status_code == 200, response.text
    task = response.json()
    response = client.post(f'{url}/confirm', json={'revision': task['revision'], 'kind': 'requirements'})
    assert response.status_code == 200, response.text
    task = response.json()
    assert task['requirements_confirmed'] is True and task['configuration_confirmed'] is False

    response = client.post(f'{url}/plan/generate', json={'revision': task['revision']})
    assert response.status_code == 200, response.text
    task = response.json()
    assert task['workflow_plan'] == FIRST_PLAN
    assert task['plan_source'] == 'model'
    assert task['requirements_confirmed'] is True and task['configuration_confirmed'] is False
    assert task['artifact'] is None

    response = client.post(f'{url}/confirm', json={'revision': task['revision'], 'kind': 'configuration'})
    assert response.status_code == 200, response.text
    task = response.json()
    response = client.post(f'{url}/build', json={'revision': task['revision']})
    assert response.status_code == 200, response.text
    first = response.json()
    first_revision = first['revision']
    assert first['artifact']['revision'] == first_revision
    assert first['artifact']['validation']['valid'] is True
    assert first['artifact']['verification'] == 'static_only'

    first_files, first_manifest = _unpack(_bundle(client, first))
    first_name = f'dify-workflow-r{first_revision}.yaml'
    assert first_manifest['revision'] == first_revision
    assert first_manifest['app_type'] == 'workflow'
    assert first_manifest['files'][first_name]['sha256'] == first['artifact']['sha256']
    assert first_files[first_name] == main.artifact_path(first).read_bytes()
    assert all(first_manifest[field] is False for field in REQUIRED_FALSE)
    first_report = first_files[f'report-r{first_revision}.md'].decode()
    assert f'当前修订：r{first_revision}' in first_report
    assert f'已保存快照总数：{len(first["versions"])}' in first_report
    assert f'已保存确认总数：{len(first["confirmations"])}' in first_report
    assert '尚无匹配的真实导入记录' in first_report

    # B: one-sentence edit -> old gates invalid -> replanning review -> adopt -> second ZIP
    response = client.post(f'{url}/messages', json={'revision': first_revision, 'content': EDIT_MESSAGE})
    assert response.status_code == 200, response.text
    edited = response.json()
    assert edited['revision'] == first_revision + 1
    assert edited['workflow_plan'] == FIRST_PLAN
    assert edited['requirements'] == {**REQ, 'exceptions': NEW_EXCEPTIONS}
    assert edited['requirements_confirmed'] is False and edited['configuration_confirmed'] is False
    assert edited['artifact'] is None and edited['plan_stale'] is True
    assert _bundle(client, first).status_code == 409

    response = client.post(f'{url}/confirm', json={'revision': edited['revision'], 'kind': 'requirements'})
    assert response.status_code == 200, response.text
    edited = response.json()
    # Only the blank-input literal differs in the plan code; the normal
    # replanning mechanism still requires explicit review rather than auto-adopt.
    response = client.post(f'{url}/plan/generate', json={'revision': edited['revision']})
    assert response.status_code == 422, response.text
    pending = client.get(url).json()
    assert pending['revision'] == edited['revision']
    assert pending['workflow_plan'] == FIRST_PLAN and pending['artifact'] is None
    run = pending['planning_runs'][-1]
    assert run['status'] == 'paused' and run['stop_reason'] == 'replanning_review'
    assert run['last_candidate'] == SECOND_PLAN
    retained = client.get(f"{url}/planning/{run['id']}/candidate").json()
    assert json.loads(retained['plan_text']) == SECOND_PLAN
    assert retained['formal_plan_changed'] is False

    response = client.post(f'{url}/plan', json={'revision': edited['revision'], 'plan_text': retained['plan_text']})
    assert response.status_code == 200, response.text
    adopted = response.json()
    assert adopted['revision'] == edited['revision'] + 1
    assert adopted['workflow_plan'] == SECOND_PLAN and adopted['plan_stale'] is False
    assert adopted['requirements_confirmed'] is True and adopted['configuration_confirmed'] is False
    response = client.post(f'{url}/confirm', json={'revision': adopted['revision'], 'kind': 'configuration'})
    assert response.status_code == 200, response.text
    adopted = response.json()
    response = client.post(f'{url}/build', json={'revision': adopted['revision']})
    assert response.status_code == 200, response.text
    second = response.json()
    second_revision = second['revision']
    assert second_revision == adopted['revision']
    assert second['workflow_plan'] == SECOND_PLAN
    assert second['artifact']['revision'] == second_revision

    second_files, second_manifest = _unpack(_bundle(client, second))
    second_name = f'dify-workflow-r{second_revision}.yaml'
    assert second_manifest['revision'] == second_revision
    assert second_manifest['files'][second_name]['sha256'] == second['artifact']['sha256']
    assert second_files[second_name] == main.artifact_path(second).read_bytes()
    assert second_files[second_name] != first_files[first_name]
    assert all(second_manifest[field] is False for field in REQUIRED_FALSE)
    second_report = second_files[f'report-r{second_revision}.md'].decode()
    assert f'当前修订：r{second_revision}' in second_report
    assert f'已保存快照总数：{len(second["versions"])}' in second_report
    assert f'已保存确认总数：{len(second["confirmations"])}' in second_report
    assert f'从r{edited["revision"]}沿用' in second_report
    assert '尚无匹配的真实导入记录' in second_report

    old_path = main.DATA_ROOT / second['id'] / f'artifact-r{first_revision}.yaml'
    assert old_path.read_bytes() == first_files[first_name]
    assert _bundle(client, first).status_code == 409
    old_versions = [row for row in second['versions'] if row['revision'] == first_revision]
    assert any(row.get('workflow_plan') == FIRST_PLAN and row.get('artifact') == first['artifact']
               for row in old_versions)
    assert any(row['revision'] == second_revision
               and (row.get('artifact') or {}).get('sha256') == second['artifact']['sha256']
               for row in second['versions'])
    confirmation_rows = {(row['kind'], row['revision'], row.get('carried_from_revision'))
                         for row in second['confirmations']}
    assert ('requirements', edited['revision'], None) in confirmation_rows
    assert ('requirements', second_revision, edited['revision']) in confirmation_rows
    assert ('configuration', second_revision, None) in confirmation_rows

    # C: delivered task -> invalid source fails once and keeps the current plan/artifact/cost
    ledger_before = copy.deepcopy(main.budgets.get(second['id']))
    response = client.post(f'{url}/messages', json={'revision': second_revision, 'content': INVALID_MESSAGE})
    assert response.status_code == 200, response.text
    failed_interview = response.json()
    assert len(interview_contexts) == 3
    assert failed_interview['revision'] == second_revision
    assert failed_interview['workflow_plan'] == SECOND_PLAN
    assert failed_interview['artifact'] == second['artifact']
    assert failed_interview['requirements'] == second['requirements']
    assert failed_interview['requirements_confirmed'] is True
    assert failed_interview['configuration_confirmed'] is True
    assert failed_interview['status'] == second['status']
    attempt = failed_interview['interview_attempts'][-1]
    assert attempt['revision'] == second_revision and attempt['applied'] is False
    assert '引文不逐字' in attempt['reason']
    assert '自动重发' in attempt['reason'] or '未自动重试' in attempt['reason']
    ledger_after = main.budgets.get(second['id'])
    assert len(ledger_after['entries']) == len(ledger_before['entries']) + 1
    assert ledger_after['entries'][-1]['status'] == 'settled'
    stale_intake = client.get(f'{url}/intake').json()
    assert stale_intake['stale'] is True and stale_intake['can_confirm'] is False
    # Existing behavior: a new message makes intake stale and can_confirm=False,
    # but plan/generate may still draft. This test records that behavior; it does
    # not add a product prohibition or fabricate sources/confirmations.

    # C: unrepairable planning candidate -> needs_decision, old plan/artifact/cost retained
    ledger_before_plan = copy.deepcopy(main.budgets.get(second['id']))
    plan_calls_before = len(plan_contexts)
    response = client.post(f'{url}/plan/generate', json={'revision': failed_interview['revision']})
    assert response.status_code == 422, response.text
    assert len(plan_contexts) == plan_calls_before + 1
    failed_plan = client.get(url).json()
    assert failed_plan['revision'] == second_revision
    assert failed_plan['workflow_plan'] == SECOND_PLAN
    assert failed_plan['artifact'] == second['artifact']
    assert failed_plan['requirements_confirmed'] is True and failed_plan['configuration_confirmed'] is True
    assert failed_plan['status'] == 'paused'
    run = failed_plan['planning_runs'][-1]
    assert run['status'] == 'paused' and run['stop_reason'] == 'needs_decision'
    assert run['revision'] == second_revision and run['last_candidate'] == INVALID_PLAN
    assert run['attempts'][-1]['status'] == 'invalid'
    ledger_after_plan = main.budgets.get(second['id'])
    assert len(ledger_after_plan['entries']) == len(ledger_before_plan['entries']) + 1
    assert ledger_after_plan['entries'][-1]['status'] == 'settled'

    # D: reread task/versions/history; failures belong to the second delivered revision
    current = client.get(url).json()
    assert current['revision'] == second_revision
    assert current['workflow_plan'] == SECOND_PLAN
    assert current['artifact'] == second['artifact']
    assert any(row['revision'] == first_revision and row.get('workflow_plan') == FIRST_PLAN
               for row in current['versions'])
    assert any(row['revision'] == second_revision
               and (row.get('artifact') or {}).get('sha256') == second['artifact']['sha256']
               for row in current['versions'])
    assert current['interview_attempts'][-1]['revision'] == second_revision
    assert current['interview_attempts'][-1]['applied'] is False
    assert current['planning_runs'][-1]['stop_reason'] == 'needs_decision'
    ledger = main.budgets.get(second['id'])
    assert len(ledger['entries']) == 6
    assert all(row['status'] == 'settled' for row in ledger['entries'])
    assert len(interview_contexts) == 3 and len(plan_contexts) == 3
