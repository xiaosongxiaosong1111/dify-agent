"""416: material evidence through normal model intake/planning, delivery, and source replacement.

All model and Dify transports are fake. Business state is created only through the
normal public HTTP API; no /intake/manual, save_task, store.put or approved helper is
used to seed requirements, conflicts, coverage or plans.
"""
import copy
import hashlib
import io
import json
import zipfile

import httpx
import pytest
import yaml

from test_api import client, planning_provider
from app import main


USAGE = {'prompt_tokens': 100, 'completion_tokens': 30}
A_NAME = 'public-policy-a.txt'
B_NAME = 'public-old-draft-b.txt'
B2_NAME = 'public-replacement-b.txt'

MATERIAL_A = (
    '公开合成退款政策（非真实业务）：普通商品退款期限为 30 天；'
    '定制商品（仅未拆封）为 7 天。退款期限以本资料为准。'
    '本资料仅用于公开合成测试。'
)
A_QUOTE = '普通商品退款期限为 30 天；定制商品（仅未拆封）为 7 天。'

MATERIAL_B = (
    '公开合成旧草稿（非真实业务）：普通商品退款期限为 15 天；定制商品为 7 天。'
    '此旧草稿未生效，仅供核对冲突。'
    '附录填充：' + '公开合成填充。' * 2000
)
B_QUOTE = '普通商品退款期限为 15 天；定制商品为 7 天。'

MATERIAL_B2 = (
    '公开合成替换草稿（非真实业务）：原旧草稿 15 天已撤回；'
    '现行政策仍为普通商品 30 天、定制商品（仅未拆封）7 天。'
    '本替换资料仅用于公开合成测试。'
)
B2_QUOTE = '原旧草稿 15 天已撤回'

REQ = {
    'goal': '根据我上传的两份公开合成资料，明确退款期限并只回答本任务范围。',
    'audience': '内部演示用户。',
    'input': '必填文本问题 query。',
    'output': '返回一段退款期限说明。',
    'rules': '以《公开合成退款政策》为准：普通商品退款期限为 30 天；定制商品（仅未拆封）为 7 天。旧草稿中的 15 天不再适用，也不得被采用。',
    'knowledge': '只使用我上传的公开合成资料 A 和 B；不访问任何外部服务；A 为现行政策，B 仅用于对照旧草稿。',
    'exceptions': '资料未覆盖的问题回答「资料未覆盖」，不猜测。',
    'tests': '问普通商品应回答 30 天；问定制商品应回答 7 天且说明仅未拆封。',
}
RULE_OLD_STATEMENT = '旧草稿中的 15 天不再适用，也不得被采用。'
FINAL_KNOWLEDGE = '只使用现行政策 A 回答；旧草稿不进入回答依据，不访问任何外部服务。'
FINAL_REQ = {**REQ, 'knowledge': FINAL_KNOWLEDGE}
ORIGINAL_MESSAGE = '\n'.join(REQ.values())
REPLACEMENT_MESSAGE = (
    '替换说明：旧草稿 B 已删除，新资料 B2 明确撤回 15 天；'
    '继续采用政策 A 的 30 天和 7 天，其余需求保持不变。'
)

CONFIG = {
    'dify_model_provider': 'fixture/provider',
    'dify_model': 'fixture-model',
    'temperature': 0.3,
    'max_tokens': 512,
    'model_parameters': {'response_format': 'text'},
    'dataset_ids': ['synthetic-public-refund-policy'],
    'retrieval_top_k': 2,
    'resource_plan': '仅本机静态合成，不导入 Dify；模型和知识库 ID 均为公开合成声明，未验证真实可用。',
}
INHERITED_MODEL = {
    'provider': 'fixture/provider',
    'name': 'fixture-model',
    'mode': 'chat',
    'completion_params': {'temperature': 0.3, 'max_tokens': 512, 'response_format': 'text'},
}
INDEPENDENT_MODEL = {
    'provider': 'fixture/independent',
    'name': 'fixture-strong',
    'mode': 'chat',
    'completion_params': {'temperature': 0, 'max_tokens': 300, 'response_format': 'text'},
}

FIRST_SYSTEM = (
    '只依据检索到的现行公开合成退款政策回答：普通商品退款期限为 30 天；'
    '定制商品（仅未拆封）为 7 天；资料未覆盖时回答「资料未覆盖」。'
)
SECOND_SYSTEM = (
    '只依据检索到的现行公开合成退款政策回答：普通商品退款期限为 30 天；'
    '定制商品（仅未拆封）为 7 天；旧草稿已撤回；资料未覆盖时回答「资料未覆盖」。'
)


def _plan(system_prompt):
    return {
        'schema_version': 1,
        'nodes': [
            {'id': 'start', 'type': 'start', 'title': '开始', 'config': {'variables': [
                {'variable': 'query', 'label': '问题', 'type': 'text-input', 'required': True}]}},
            {'id': 'search', 'type': 'knowledge-retrieval', 'title': '现行政策检索', 'config': {
                'dataset_source': 'task',
                'query_variable_selector': ['start', 'query'],
                'top_k': 2,
                'score_threshold': None,
                'reranking_enable': False,
            }},
            {'id': 'grounded', 'type': 'llm', 'title': '按政策回答', 'config': {
                'system_prompt': system_prompt,
                'user_prompt': '{{#context#}}\n问题：{{#start.query#}}',
                'context_variable_selector': ['search', 'result'],
            }},
            {'id': 'independent', 'type': 'llm', 'title': '整理回答', 'config': {
                'system_prompt': '只把上游答案整理为一句说明，不添加新事实。',
                'user_prompt': '{{#grounded.text#}}',
                'model': copy.deepcopy(INDEPENDENT_MODEL),
            }},
            {'id': 'end', 'type': 'end', 'title': '结束', 'config': {'outputs': [
                {'variable': 'result', 'value_selector': ['independent', 'text']}]}},
        ],
        'edges': [
            {'source': 'start', 'target': 'search'},
            {'source': 'search', 'target': 'grounded'},
            {'source': 'grounded', 'target': 'independent'},
            {'source': 'independent', 'target': 'end'},
        ],
    }


FIRST_PLAN = _plan(FIRST_SYSTEM)
SECOND_PLAN = _plan(SECOND_SYSTEM)


@pytest.fixture(autouse=True)
def forbid_transport(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail('416 must use only fake model/Dify transports and a temporary Store')

    monkeypatch.setattr(httpx.HTTPTransport, 'handle_request', forbidden)
    monkeypatch.setattr(httpx.AsyncHTTPTransport, 'handle_async_request', forbidden)
    monkeypatch.setattr(main.DifyClient, 'request', forbidden)
    monkeypatch.setattr(main, 'call_model', forbidden)


def _ok(response):
    assert response.status_code == 200, response.text
    return response.json()


def _upload(client, task, name, text):
    response = client.post(
        f"/api/tasks/{task['id']}/materials",
        files={'file': (name, text.encode('utf-8'), 'text/plain')},
        data={'expected_revision': str(task['revision'])},
    )
    task = _ok(response)
    material = next(row for row in task['materials'] if row['name'] == name)
    assert material['status'] == 'parsed' and material['text'] == text
    return task, material


def _reference(client, task, material):
    response = client.patch(
        f"/api/tasks/{task['id']}/materials/{material['id']}",
        json={'revision': task['revision'], 'reference_mode': 'borrow'},
    )
    return _ok(response)


def _messages(client, task, content):
    return _ok(client.post(
        f"/api/tasks/{task['id']}/messages",
        json={'revision': task['revision'], 'content': content},
    ))


def _conflict_review(a, b):
    return {
        'schema_version': 1,
        'conflicts': [{
            'id': 'C1',
            'title': '现行政策与旧草稿的退款期限冲突',
            'question': '普通商品的退款期限应采用哪份资料？',
            'sources': [
                {'kind': 'material', 'id': a['id'], 'quote': A_QUOTE},
                {'kind': 'material', 'id': b['id'], 'quote': B_QUOTE},
            ],
            'options': [
                {
                    'id': 'A',
                    'label': '采用现行政策 30 天，并排除旧草稿',
                    'requirements_patch': {'rules': REQ['rules'], 'knowledge': FINAL_KNOWLEDGE},
                    'experience': '回答与现行政策一致。',
                    'cost': '无额外费用。',
                    'manual_work': '仍需人工核对资料覆盖范围。',
                },
                {
                    'id': 'B',
                    'label': '沿用旧草稿 15 天',
                    'requirements_patch': {
                        'rules': '退款期限按旧草稿：普通商品 15 天，定制商品 7 天。',
                        'knowledge': '只使用旧草稿 B；不访问任何外部服务。',
                    },
                    'experience': '会与现行政策不一致。',
                    'cost': '无额外费用。',
                    'manual_work': '需要纠正用户已指出的旧规则。',
                },
            ],
            'recommended_option_id': 'A',
            'recommendation_reason': '原用户消息明确采用现行政策，旧草稿未生效。',
        }],
        'notes': '公开合成资料冲突；由操作者明确选择，不是模型或人类签收。',
    }


def _save_conflicts(client, task, review):
    return _ok(client.post(
        f"/api/tasks/{task['id']}/conflicts",
        json={'revision': task['revision'], 'review': review},
    ))


def _confirm_conflicts(client, task, token):
    return _ok(client.post(
        f"/api/tasks/{task['id']}/conflicts/confirm",
        json={'revision': task['revision'], 'review_token': token, 'acknowledge_review': True},
    ))


def _coverage_items(task, knowledge_material, knowledge_quote, a_id):
    rows = []
    for field, text in task['requirements'].items():
        source = {'kind': 'requirement', 'id': field, 'quote': text}
        evidence = ['node:grounded']
        if field == 'knowledge':
            evidence = ['node:search']
        elif field == 'output':
            evidence = ['node:independent']
        rows.append({
            'id': 'C_' + field,
            'requirement': text,
            'source': source,
            'status': 'planned',
            'evidence_ids': evidence,
            'case_ids': [],
            'explanation': '人工声明当前计划节点映射；不是运行或完整业务验证。',
            'impact': '无',
            'cost': '无',
            'manual_work': '无',
        })
    rows.append({
        'id': 'M_rules',
        'requirement': '资料 A 的退款期限事实作为当前规则依据。',
        'source': {'kind': 'material', 'id': a_id, 'quote': A_QUOTE},
        'status': 'planned',
        'evidence_ids': ['node:grounded'],
        'case_ids': [],
        'explanation': '材料证据只证明已声明来源，不代表模型理解或真实业务通过。',
        'impact': '无',
        'cost': '无',
        'manual_work': '无',
    })
    rows.append({
        'id': 'M_knowledge',
        'requirement': '当前替代资料的来源和范围。',
        'source': {'kind': 'material', 'id': knowledge_material['id'], 'quote': knowledge_quote},
        'status': 'planned',
        'evidence_ids': ['node:search'],
        'case_ids': [],
        'explanation': '只声明当前材料来源；资料原文仍须人工核对覆盖范围。',
        'impact': '无',
        'cost': '无',
        'manual_work': '无',
    })
    return rows


def _save_coverage(client, task, knowledge_material, knowledge_quote, a_id):
    return _ok(client.post(
        f"/api/tasks/{task['id']}/coverage",
        json={'revision': task['revision'], 'items': _coverage_items(task, knowledge_material, knowledge_quote, a_id)},
    ))


def _confirm_coverage(client, task, token):
    return _ok(client.post(
        f"/api/tasks/{task['id']}/coverage/confirm",
        json={
            'revision': task['revision'],
            'review_token': token,
            'acknowledge_review': True,
            'acknowledge_exclusions': False,
        },
    ))


def _confirm(client, task, kind):
    return _ok(client.post(
        f"/api/tasks/{task['id']}/confirm",
        json={'kind': kind, 'revision': task['revision']},
    ))


def _bundle(client, task, revision=None):
    return client.get(
        f"/api/tasks/{task['id']}/delivery-bundle",
        params={'revision': task['revision'] if revision is None else revision},
    )


def _unpack(response):
    assert response.status_code == 200, response.text
    assert response.headers['content-type'] == 'application/zip'
    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        assert archive.testzip() is None
        files = {name: archive.read(name) for name in archive.namelist()}
    manifest = json.loads(files['manifest.json'])
    assert set(files) == set(manifest['files']) | {'manifest.json'}
    for name, row in manifest['files'].items():
        assert len(files[name]) == row['bytes']
        assert hashlib.sha256(files[name]).hexdigest() == row['sha256']
    return files, manifest


def _report_parts(files, revision):
    text = files[f'report-r{revision}.md'].decode('utf-8')
    material_section = text.split('## 材料正文来源', 1)[1]
    material_line = next(line for line in material_section.splitlines() if line.strip().startswith('['))
    materials = json.loads(material_line)
    conflict_section = text.split('## 分歧与用户裁定', 1)[1]
    conflicts, _ = json.JSONDecoder().raw_decode(conflict_section[conflict_section.index('{'):])
    coverage_section = text.split('## 需求与方案覆盖', 1)[1]
    coverage, _ = json.JSONDecoder().raw_decode(coverage_section[coverage_section.index('{'):])
    return text, materials, conflicts, coverage


def _dsl(files, revision):
    text = files[f'dify-workflow-r{revision}.yaml'].decode('utf-8')
    return text, yaml.safe_load(text)


def _nodes(root):
    return {row['id']: row['data'] for row in root['workflow']['graph']['nodes']}


def _assert_static_bundle(files, manifest, revision):
    assert manifest['revision'] == revision
    assert manifest['artifact_verification'] == 'static_only'
    assert manifest['platform_checked'] is False
    assert manifest['business_verified'] is False
    assert manifest['network_requested'] is False
    assert manifest['task_changed'] is False
    assert f'dify-workflow-r{revision}.yaml' in files
    assert f'report-r{revision}.md' in files


def _assert_plan_prompts(root, expected_system):
    nodes = _nodes(root)
    prompts = {row['role']: row['text'] for row in nodes['grounded']['prompt_template']}
    assert prompts['system'] == expected_system
    assert '30 天' in prompts['system'] and '7 天' in prompts['system']
    assert nodes['search']['dataset_ids'] == CONFIG['dataset_ids']
    assert nodes['search']['multiple_retrieval_config']['top_k'] == 2
    assert nodes['grounded']['model'] == INHERITED_MODEL
    assert nodes['independent']['model'] == INDEPENDENT_MODEL


def test_material_evidence_and_replacement_invalidate_confirmations(client, monkeypatch):
    planning_provider(client)
    interviews, plans, calls = [], [], []

    async def model(provider, key, messages, **kwargs):
        prompt = messages[1]['content']
        if prompt.startswith('当前任务资料：'):
            context = json.loads(prompt.removeprefix('当前任务资料：'))
            interviews.append(copy.deepcopy(context))
            calls.append('interview')
            index = len(interviews)
            if index == 1:
                assert not any(context['requirements'].values())
                rows = {row['name']: row for row in context['materials']}
                assert set(rows) == {A_NAME, B_NAME}
                assert rows[A_NAME]['id'] == A_ID
                assert rows[A_NAME]['source_sha256'] == A_SHA
                assert rows[A_NAME]['reference_mode'] == 'borrow'
                assert rows[A_NAME]['excerpt_truncated'] is False
                assert rows[B_NAME]['source_sha256'] == B_SHA
                assert rows[B_NAME]['excerpt_truncated'] is True
                assert len(rows[B_NAME]['text']) == 12000
                assert rows[B_NAME]['full_text_length'] == len(MATERIAL_B)
                assert {row['id'] for row in context['intake_response_outline']['material_sources']} == {A_ID, B_ID}
                patch = dict(REQ)
                review = _review(context, 'a_message')
            elif index == 2:
                assert context['requirements'] == FINAL_REQ
                assert context['previous_intake'] is not None
                patch = {}
                review = _review(context, 'a_message')
                review['checks'][0]['detail'] = '冲突裁定后按当前修订重新复核。'
            else:
                assert context['requirements'] == FINAL_REQ
                rows = {row['name']: row for row in context['materials']}
                assert set(rows) == {A_NAME, B2_NAME}
                assert rows[B2_NAME]['id'] == B2_ID
                assert rows[B2_NAME]['source_sha256'] == B2_SHA
                assert rows[B2_NAME]['excerpt_truncated'] is False
                assert B_ID not in {row['id'] for row in context['materials']}
                assert B_SHA not in {row['source_sha256'] for row in context['materials']}
                patch = {}
                review = _review(context, 'b2_message')
            return json.dumps({
                'message': '公开合成资料已按当前来源核对，请复核。',
                'requirements_patch': patch,
                'intake_review': review,
            }, ensure_ascii=False), USAGE

        context = json.loads(prompt)
        plans.append(copy.deepcopy(context))
        calls.append('plan')
        if len(plans) == 1:
            assert context['existing_plan_context'] is None
            assert context['requirements'] == FINAL_REQ
            assert context['configuration']['dify_model_provider'] == CONFIG['dify_model_provider']
            assert context['configuration']['dataset_ids'] == CONFIG['dataset_ids']
            assert context['intake_assessment']['can_confirm'] is True
            assert context['coverage_scope']['enabled'] is False
            assert context['coverage_scope']['confirmed'] is False and context['coverage_scope']['stale'] is False
            rows = {row['name']: row for row in context['reference_materials']}
            assert set(rows) == {A_NAME, B_NAME}
            assert rows[A_NAME]['id'] == A_ID and rows[A_NAME]['source_sha256'] == A_SHA
            assert rows[A_NAME]['reference_mode'] == 'borrow'
            assert rows[A_NAME]['excerpt_truncated'] is False
            assert rows[B_NAME]['source_sha256'] == B_SHA and rows[B_NAME]['excerpt_truncated'] is True
            assert len(rows[B_NAME]['excerpt']) == 12000
            assert rows[B_NAME]['full_text_length'] == len(MATERIAL_B)
            assert any(row['kind'] == 'material' and row['id'] == A_ID
                       for check in context['intake_assessment']['record']['review']['checks']
                       for row in check['evidence'])
            return json.dumps(FIRST_PLAN, ensure_ascii=False), USAGE

        assert len(plans) == 2
        current = context['existing_plan_context']
        assert current is not None and current['plan'] == FIRST_PLAN
        assert current['changed_requirements_fields'] == []
        assert current['changed_configuration_fields'] == []
        assert context['requirements'] == FINAL_REQ
        assert context['coverage_scope']['enabled'] is True
        assert context['coverage_scope']['confirmed'] is False and context['coverage_scope']['stale'] is True
        assert context['intake_assessment']['can_confirm'] is True
        rules_check = next(row for row in context['intake_assessment']['record']['review']['checks'] if row['topic'] == 'rules')
        assert any(row['kind'] == 'material' and row['id'] == A_ID for row in rules_check['evidence'])
        knowledge_check = next(row for row in context['intake_assessment']['record']['review']['checks'] if row['topic'] == 'knowledge')
        assert any(row['kind'] == 'material' and row['id'] == B2_ID for row in knowledge_check['evidence'])
        rows = {row['name']: row for row in context['reference_materials']}
        assert set(rows) == {A_NAME, B2_NAME}
        assert rows[B2_NAME]['id'] == B2_ID and rows[B2_NAME]['source_sha256'] == B2_SHA
        assert rows[B2_NAME]['reference_mode'] == 'borrow'
        assert B_ID not in {row['id'] for row in context['reference_materials']}
        assert B_SHA not in {row['source_sha256'] for row in context['reference_materials']}
        return json.dumps(SECOND_PLAN, ensure_ascii=False), USAGE

    monkeypatch.setattr(main, 'call_model', model)

    created = client.post('/api/tasks', json={'name': '416公开合成资料链', 'app_type': 'workflow'})
    assert created.status_code == 201, created.text
    task = created.json()
    assert task['intake_required'] is True and not any(task['requirements'].values())
    url = f"/api/tasks/{task['id']}"

    task, material_a = _upload(client, task, A_NAME, MATERIAL_A)
    task, material_b = _upload(client, task, B_NAME, MATERIAL_B)
    A_ID, B_ID = material_a['id'], material_b['id']
    A_SHA, B_SHA = material_a['sha256'], material_b['sha256']
    task = _reference(client, task, material_a)
    task = _reference(client, task, material_b)

    # Normal model intake receives the actual material identities and bounded excerpts.
    response = client.post(f'{url}/messages', json={'revision': task['revision'], 'content': ORIGINAL_MESSAGE})
    task = _ok(response)
    assert task['requirements'] == REQ
    assert task['requirements_confirmed'] is False
    intake = _ok(client.get(f'{url}/intake'))
    assert intake['can_confirm'] is True and intake['stale'] is False

    # An explicit operator decision resolves the two-material conflict; unresolved conflict blocks confirmation.
    task = _save_conflicts(client, task, _conflict_review(material_a, material_b))
    conflict_state = _ok(client.get(f'{url}/conflicts'))
    assert conflict_state['confirmed'] is False and conflict_state['record']['review']['conflicts']
    assert client.post(f'{url}/confirm', json={'kind': 'requirements', 'revision': task['revision']}).status_code == 422
    decided = client.post(f'{url}/conflicts/decide', json={
        'revision': task['revision'],
        'review_token': conflict_state['review_token'],
        'conflict_id': 'C1',
        'option_id': 'A',
        'acknowledge_review': True,
        'acknowledge_replacement': True,
    })
    task = _ok(decided)
    assert task['requirements'] == FINAL_REQ
    assert task['requirements_confirmed'] is False and task['configuration_confirmed'] is False
    assert task['conflict_decisions'][-1]['selected_option']['id'] == 'A'
    conflict_state = _ok(client.get(f'{url}/conflicts'))
    assert conflict_state['record']['review']['conflicts'] == []
    task = _confirm_conflicts(client, task, conflict_state['review_token'])

    # The decision changed requirements, so the old intake review must not be reused.
    stale_intake = _ok(client.get(f'{url}/intake'))
    assert stale_intake['stale'] is True and stale_intake['can_confirm'] is False
    old_intake_token = stale_intake['context_token']
    assert client.post(f'{url}/confirm', json={'kind': 'requirements', 'revision': task['revision']}).status_code == 422
    task = _messages(client, task, '请按刚才的冲突裁定重新复核当前需求；只更新核对记录，不改规则。')
    assert task['requirements'] == FINAL_REQ
    refreshed_intake = _ok(client.get(f'{url}/intake'))
    assert refreshed_intake['can_confirm'] is True and refreshed_intake['stale'] is False
    assert refreshed_intake['context_token'] != old_intake_token
    task = _confirm(client, task, 'requirements')
    assert task['requirements_confirmed'] is True

    # Configuration is explicitly synthetic and does not read a real catalog.
    response = client.patch(url, json={'configuration': CONFIG, 'expected_revision': task['revision']})
    task = _ok(response)
    assert task['requirements_confirmed'] is True and task['configuration_confirmed'] is False
    task = _ok(client.post(f'{url}/plan/generate', json={'revision': task['revision']}))
    assert task['workflow_plan'] == FIRST_PLAN and task['plan_source'] == 'model'
    assert task['plan_stale'] is False

    task = _save_coverage(client, task, material_a, A_QUOTE, A_ID)
    coverage_state = _ok(client.get(f'{url}/coverage'))
    assert coverage_state['confirmed'] is False and coverage_state['review_token']
    task = _confirm_coverage(client, task, coverage_state['review_token'])
    task = _confirm(client, task, 'configuration')
    assert task['requirements_confirmed'] is True and task['configuration_confirmed'] is True
    task = _ok(client.post(f'{url}/build', json={'revision': task['revision']}))
    first = task
    first_revision = first['revision']
    assert first['artifact']['revision'] == first_revision
    assert first['artifact']['verification'] == 'static_only'

    files, manifest = _unpack(_bundle(client, first))
    _assert_static_bundle(files, manifest, first_revision)
    dsl_text, root = _dsl(files, first_revision)
    _assert_plan_prompts(root, FIRST_SYSTEM)
    assert '15 天' not in dsl_text
    report_text, material_rows, conflict_rows, coverage_rows = _report_parts(files, first_revision)
    assert [row['id'] for row in material_rows] == [A_ID, B_ID]
    assert '30 天' in report_text and '7 天' in report_text
    assert conflict_rows['decisions'][-1]['selected_option']['id'] == 'A'
    assert 'token' not in conflict_rows['record']['confirmation']
    assert coverage_rows['confirmed'] is True and coverage_rows['stale'] is False
    assert 'token' not in coverage_rows['review']['confirmation']
    assert any(row['source']['kind'] == 'material' and row['source']['id'] == A_ID
               for row in coverage_rows['review']['items'])

    first_budget = _ok(client.get(f'{url}/budget'))
    first_entries = copy.deepcopy(first_budget['entries'])
    assert calls == ['interview', 'interview', 'plan']
    assert [row['kind'] for row in first_entries] == ['interview', 'interview', 'plan']
    assert all(row['status'] == 'settled' and row['usage'] == USAGE for row in first_entries)

    # Scenario 2: delete the conflicting source after delivery.
    before_delete = _ok(client.get(url))
    old_bundle = _bundle(client, before_delete)
    assert old_bundle.status_code == 200
    old_zip_hash = hashlib.sha256(old_bundle.content).hexdigest()
    old_artifact = copy.deepcopy(before_delete['artifact'])
    old_versions = copy.deepcopy(before_delete['versions'])
    old_budget_entries = copy.deepcopy(first_entries)
    old_coverage = _ok(client.get(f'{url}/coverage'))
    old_conflicts = _ok(client.get(f'{url}/conflicts'))
    old_intake = _ok(client.get(f'{url}/intake'))
    assert old_coverage['confirmed'] is True and old_conflicts['confirmed'] is True
    assert old_intake['can_confirm'] is True
    old_coverage_token = old_coverage['review_token']
    old_conflict_token = old_conflicts['review_token']

    deleted = _ok(client.delete(
        f'{url}/materials/{B_ID}',
        params={'revision': str(before_delete['revision'])},
    ))
    assert [row['id'] for row in deleted['materials']] == [A_ID]
    assert deleted['requirements_confirmed'] is False and deleted['configuration_confirmed'] is False
    assert deleted['artifact'] is None and deleted['plan_stale'] is True
    assert deleted['versions'][:len(old_versions)] == old_versions
    assert deleted['versions'][-1]['artifact'] == old_artifact
    assert _ok(client.get(f'{url}/budget'))['entries'] == old_budget_entries
    assert _bundle(client, deleted, before_delete['revision']).status_code == 409

    deleted_intake = _ok(client.get(f'{url}/intake'))
    assert deleted_intake['stale'] is True and deleted_intake['can_confirm'] is False
    assert deleted_intake['context_token'] != old_intake['context_token']
    deleted_coverage = _ok(client.get(f'{url}/coverage'))
    assert deleted_coverage['stale'] is True and deleted_coverage['confirmed'] is False
    assert deleted_coverage['review_token'] != old_coverage_token
    assert deleted_coverage['review']['items'] == old_coverage['review']['items']
    assert client.post(f'{url}/coverage/confirm', json={
        'revision': deleted['revision'],
        'review_token': old_coverage_token,
        'acknowledge_review': True,
        'acknowledge_exclusions': False,
    }).status_code == 409
    assert _ok(client.get(f'{url}/coverage'))['confirmed'] is False
    deleted_conflicts = _ok(client.get(f'{url}/conflicts'))
    assert deleted_conflicts['stale'] is True and deleted_conflicts['confirmed'] is False
    assert deleted_conflicts['review_token'] != old_conflict_token
    assert deleted_conflicts['decisions'] == old_conflicts['decisions']
    assert client.post(f'{url}/conflicts/confirm', json={
        'revision': deleted['revision'],
        'review_token': old_conflict_token,
        'acknowledge_review': True,
    }).status_code == 409
    assert _ok(client.get(f'{url}/conflicts'))['confirmed'] is False
    assert client.post(f'{url}/confirm', json={
        'kind': 'requirements',
        'revision': before_delete['revision'],
    }).status_code == 409

    # Replace the deleted source with a new identity, re-interview and re-plan through normal APIs.
    task = deleted
    task, material_b2 = _upload(client, task, B2_NAME, MATERIAL_B2)
    B2_ID, B2_SHA = material_b2['id'], material_b2['sha256']
    assert B2_ID != B_ID and B2_SHA != B_SHA
    task = _reference(client, task, material_b2)
    task = _messages(client, task, REPLACEMENT_MESSAGE)
    assert task['requirements'] == FINAL_REQ
    replacement_intake = _ok(client.get(f'{url}/intake'))
    assert replacement_intake['can_confirm'] is True and replacement_intake['stale'] is False

    # Re-check conflicts after the material identity changed; the old decision audit is retained.
    task = _save_conflicts(client, task, {
        'schema_version': 1,
        'conflicts': [],
        'notes': '材料替换后复核：保留原裁定记录，当前没有新的未决冲突。',
    })
    assert task['conflict_decisions'] == old_conflicts['decisions']
    replacement_conflicts = _ok(client.get(f'{url}/conflicts'))
    task = _confirm_conflicts(client, task, replacement_conflicts['review_token'])
    task = _confirm(client, task, 'requirements')

    # The replacement plan differs from the saved plan, so normal planning retains a candidate
    # and requires explicit adoption; it does not overwrite the formal plan automatically.
    response = client.post(f'{url}/plan/generate', json={'revision': task['revision']})
    assert response.status_code == 422, response.text
    paused = _ok(client.get(url))
    assert paused['revision'] == task['revision'] and paused['workflow_plan'] == FIRST_PLAN
    run = paused['planning_runs'][-1]
    assert run['status'] == 'paused' and run['stop_reason'] == 'replanning_review'
    assert run['last_candidate'] == SECOND_PLAN
    assert run['scope_change_summary']['verification'] == 'replanning_review_summary'
    retained = _ok(client.get(f'{url}/planning/{run["id"]}/candidate'))
    assert json.loads(retained['plan_text']) == SECOND_PLAN
    assert retained['formal_plan_changed'] is False
    task = _ok(client.post(f'{url}/plan', json={'revision': paused['revision'], 'plan_text': retained['plan_text']}))
    assert task['workflow_plan'] == SECOND_PLAN and task['plan_source'] == 'manual'
    assert task['plan_stale'] is False and task['requirements_confirmed'] is True
    assert task['planning_runs'][-1]['stop_reason'] == 'replanning_review'

    task = _save_coverage(client, task, material_b2, B2_QUOTE, A_ID)
    coverage_state = _ok(client.get(f'{url}/coverage'))
    task = _confirm_coverage(client, task, coverage_state['review_token'])
    task = _confirm(client, task, 'configuration')
    task = _ok(client.post(f'{url}/build', json={'revision': task['revision']}))
    final = task
    final_revision = final['revision']
    assert final_revision > first_revision
    assert final['artifact']['revision'] == final_revision
    assert final['artifact']['verification'] == 'static_only'

    final_bundle = _bundle(client, final)
    assert final_bundle.status_code == 200
    assert hashlib.sha256(final_bundle.content).hexdigest() != old_zip_hash
    files, manifest = _unpack(final_bundle)
    _assert_static_bundle(files, manifest, final_revision)
    final_dsl_text, final_root = _dsl(files, final_revision)
    _assert_plan_prompts(final_root, SECOND_SYSTEM)
    assert '旧草稿已撤回' in final_dsl_text and '15 天' not in final_dsl_text
    report_text, material_rows, conflict_rows, coverage_rows = _report_parts(files, final_revision)
    assert [row['id'] for row in material_rows] == [A_ID, B2_ID]
    assert B_ID not in {row['id'] for row in material_rows}
    assert B_ID in report_text  # the original conflict decision audit is still present
    assert conflict_rows['decisions'] == old_conflicts['decisions']
    assert coverage_rows['confirmed'] is True and coverage_rows['stale'] is False
    assert any(row['source']['kind'] == 'material' and row['source']['id'] == B2_ID
               for row in coverage_rows['review']['items'])

    final_task = _ok(client.get(url))
    assert final_task['versions'][:len(deleted['versions'])] == deleted['versions']
    final_budget = _ok(client.get(f'{url}/budget'))
    final_entries = final_budget['entries']
    assert final_entries[:len(old_budget_entries)] == old_budget_entries
    assert [row['kind'] for row in final_entries] == ['interview', 'interview', 'plan', 'interview', 'plan']
    assert all(row['status'] == 'settled' and row['usage'] == USAGE for row in final_entries)
    assert calls == ['interview', 'interview', 'plan', 'interview', 'plan']
    assert _bundle(client, final, before_delete['revision']).status_code == 409


def _review(context, mode):
    topics = [row['id'] for row in context['intake_standard']]
    message = next(row for row in context['intake_sources']
                   if row['kind'] == 'message' and row['text'] == ORIGINAL_MESSAGE)
    rows = {row['name']: row for row in context['materials']}
    a = rows[A_NAME]
    checks = []
    for topic in topics:
        if topic == 'rules':
            evidence = [
                {'kind': 'material', 'id': a['id'], 'quote': A_QUOTE},
                {'kind': 'message', 'id': message['id'], 'quote': RULE_OLD_STATEMENT},
            ]
            detail = '现行政策 A 给出 30/7 天；用户原话明确旧草稿 15 天不采用。'
        elif topic == 'knowledge':
            if mode == 'b2_message':
                b2 = rows[B2_NAME]
                evidence = [{'kind': 'material', 'id': b2['id'], 'quote': B2_QUOTE}]
            else:
                evidence = [{'kind': 'message', 'id': message['id'], 'quote': REQ['knowledge']}]
            detail = '按用户明确授权使用现行政策 A；旧草稿只作对照。'
        else:
            evidence = [{'kind': 'message', 'id': message['id'], 'quote': REQ[topic]}]
            detail = '原始用户消息已逐字说明该项。'
        checks.append({'topic': topic, 'status': 'complete', 'detail': detail, 'evidence': evidence})
    return {'schema_version': 1, 'checks': checks, 'questions': []}
