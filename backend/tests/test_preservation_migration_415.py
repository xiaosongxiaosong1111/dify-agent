"""415阶段二：保留DSL/恢复/环境切换的两个连续组合。

夹具边界：prepared/ready 是既有受控下游种子（显式 dify_app_id、导入回执
dsl_baseline、目标映射预览），不是“空任务模型准入”全链；414 已覆盖空任务链，
本文件不重跑。后续业务变化走正常 POST/PATCH/restore/merge/mapping 入口；仅复用
既有夹具内部的临时 Store 写入，不在本文件新增任意 store.put 造业务。全部源、
目标、模型和回执均为临时合成；意外 httpx 传输、真实 Dify 或模型调用直接 fail。
"""
import copy
import hashlib
import io
import json
import zipfile

import httpx
import pytest
import yaml

from test_api import client  # noqa: F401  正常API替身夹具
from test_dsl_roundtrip import APP, apply, capture, changed, confirm_and_build, prepared
from test_workflow_mapping_drafts import ready, save
from app import main
from app.dify import DifyClient
from app.dsl_roundtrip import digest, parse
from app.workflow_mapping_drafts import HISTORY, KIND


@pytest.fixture(autouse=True)
def forbid_external_calls(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail('415 隔离检查不得访问真实 HTTP、Dify 请求或调用真实模型')

    monkeypatch.setattr(httpx.HTTPTransport, 'handle_request', forbidden)
    monkeypatch.setattr(httpx.AsyncHTTPTransport, 'handle_async_request', forbidden)
    monkeypatch.setattr(main, 'call_model', forbidden)
    monkeypatch.setattr(DifyClient, 'request', forbidden)
    monkeypatch.setattr(DifyClient, 'export_dsl', forbidden)
    monkeypatch.setattr(DifyClient, 'import_new', forbidden)


def _env(client, name, base_url):
    response = client.post('/api/environments', json={
        'name': name, 'base_url': base_url, 'version': '1.17.1',
        'console_token': 'test-console',
    })
    assert response.status_code == 201, response.text
    return response.json()


def _bundle(client, task_id, revision):
    return client.get(f'/api/tasks/{task_id}/delivery-bundle', params={'revision': revision})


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


def _ledger(task_id):
    # None/unknown 账本按原对象深比较；不重建、不清空。
    return copy.deepcopy(main.store.get('task_budget', task_id))


def test_restore_preserved_dsl_then_remerge_build_and_delivery(client):
    task, root = prepared(client)
    tid = task['id']
    current = changed(root)
    captured = capture(client, task, current)
    result, merge_preview = apply(client, captured)
    assert result.status_code == 200, result.text
    assert merge_preview['unresolved'] == 0 and merge_preview['validation']['valid'] is True
    built = confirm_and_build(client, result.json())

    snapshot_revision = built['revision']
    snapshot = built['versions'][-1]
    assert snapshot['revision'] == snapshot_revision
    assert snapshot['dsl_reference'] and snapshot['dsl_overlay']
    assert snapshot['artifact'] and snapshot['artifact']['revision'] == snapshot_revision
    version_id = snapshot['id']

    old_artifact_path = main.DATA_ROOT / tid / built['artifact']['filename']
    old_artifact_bytes = old_artifact_path.read_bytes()
    old_preserved_path = main.DATA_ROOT / tid / built['dsl_overlay']['filename']
    old_preserved_bytes = old_preserved_path.read_bytes()
    old_versions = copy.deepcopy(built['versions'])
    old_reference = copy.deepcopy(main.store.get('dsl_reference', built['dsl_reference']['id']))
    ledger = _ledger(tid)

    # 正常配置改动形成后续修订；手改保留仍是旧修订，必须被重新确认。
    changed_task = client.patch(
        f'/api/tasks/{tid}', json={'configuration': {'temperature': 0.35}}).json()
    assert changed_task['revision'] == snapshot_revision + 1
    assert changed_task['requirements_confirmed'] is True
    assert changed_task['configuration_confirmed'] is False
    assert changed_task['artifact'] is None and changed_task['dify_app_id'] is None
    assert changed_task['dsl_reference'] == built['dsl_reference']
    assert changed_task['dsl_overlay'] == built['dsl_overlay']
    assert _ledger(tid) == ledger

    before_restore_task = copy.deepcopy(main.get_task(tid))
    before_restore_versions = copy.deepcopy(changed_task['versions'])
    before_restore_runs = copy.deepcopy(changed_task['runs'])
    before_restore_messages = copy.deepcopy(changed_task['messages'])
    before_restore_confirmations = copy.deepcopy(changed_task['confirmations'])
    preview_response = client.get(
        f'/api/tasks/{tid}/versions/{version_id}/restore-preview',
        params={'revision': changed_task['revision']})
    assert preview_response.status_code == 200, preview_response.text
    restore_preview = preview_response.json()
    assert restore_preview['verification'] == 'local_history_restore_preview_only'
    assert restore_preview['task_changed'] is False
    assert restore_preview['network_requested'] is False
    assert restore_preview['historical_revision'] == snapshot_revision
    assert restore_preview['review_token']
    assert main.get_task(tid) == before_restore_task

    payload = {
        'revision': changed_task['revision'],
        'version_id': version_id,
        'review_token': restore_preview['review_token'],
        'acknowledge_restore': True,
    }
    restore_response = client.post(f'/api/tasks/{tid}/restore', json=payload)
    assert restore_response.status_code == 200, restore_response.text
    restored = restore_response.json()
    assert restored['revision'] == changed_task['revision'] + 1
    assert restored['requirements'] == snapshot['requirements']
    assert restored['configuration'] == snapshot['configuration']
    assert restored['workflow_plan'] == snapshot['workflow_plan']
    assert restored['dsl_reference'] == snapshot['dsl_reference']
    assert restored['dsl_overlay'] == snapshot['dsl_overlay']
    assert restored['requirements_confirmed'] is False
    assert restored['configuration_confirmed'] is False
    assert restored['artifact'] is None and restored['dify_app_id'] is None
    assert restored['versions'][:len(old_versions)] == old_versions
    assert restored['versions'][:-1] == before_restore_versions
    assert restored['versions'][-1]['label'] == '恢复前保存'
    assert restored['versions'][-1]['revision'] == changed_task['revision']
    assert restored['runs'] == before_restore_runs
    assert restored['messages'] == before_restore_messages
    assert restored['confirmations'] == before_restore_confirmations
    assert _ledger(tid) == ledger
    assert old_artifact_path.read_bytes() == old_artifact_bytes
    assert old_preserved_path.read_bytes() == old_preserved_bytes
    assert main.store.get('dsl_reference', built['dsl_reference']['id']) == old_reference

    persisted = copy.deepcopy(main.get_task(tid))
    replay = client.post(f'/api/tasks/{tid}/restore', json=payload)
    assert replay.status_code == 409, replay.text
    assert main.get_task(tid) == persisted

    # 实际契约在配置确认处先调用 require_dsl_preservation；不能伪造 build 的文案。
    early_build = client.post(f'/api/tasks/{tid}/build', json={'revision': restored['revision']})
    assert early_build.status_code == 422, early_build.text
    assert main.get_task(tid)['artifact'] is None
    requirements_confirm = client.post(f'/api/tasks/{tid}/confirm', json={
        'revision': restored['revision'], 'kind': 'requirements'})
    assert requirements_confirm.status_code == 200, requirements_confirm.text
    configuration_confirm = client.post(f'/api/tasks/{tid}/confirm', json={
        'revision': restored['revision'], 'kind': 'configuration'})
    assert configuration_confirm.status_code == 422, configuration_confirm.text
    assert '保留' in configuration_confirm.text and '重新分析' in configuration_confirm.text
    assert main.get_task(tid)['artifact'] is None
    assert not (main.DATA_ROOT / tid / f"artifact-r{restored['revision']}.yaml").exists()

    # 正常重新 merge/apply 后才允许确认并构建到新修订。
    merge_preview_response = client.get(f'/api/tasks/{tid}/dsl-merge')
    assert merge_preview_response.status_code == 200, merge_preview_response.text
    merged_preview = merge_preview_response.json()
    assert merged_preview['unresolved'] == 0
    assert merged_preview['validation']['valid'] is True
    assert 'upper()' in merged_preview['content']
    applied = client.post(f'/api/tasks/{tid}/dsl-merge/apply', json={
        'revision': restored['revision'],
        'reference_id': merged_preview['reference_id'],
        'merge_token': merged_preview['merge_token'],
        'choices': {},
    })
    assert applied.status_code == 200, applied.text
    applied_task = applied.json()
    final_revision = applied_task['revision']
    assert final_revision == restored['revision'] + 1
    assert applied_task['dsl_overlay']['revision'] == final_revision
    new_preserved_path = main.DATA_ROOT / tid / applied_task['dsl_overlay']['filename']
    assert digest(parse(new_preserved_path.read_text(encoding='utf-8'), 'workflow')) == digest(current)
    assert old_preserved_path.read_bytes() == old_preserved_bytes
    assert old_artifact_path.read_bytes() == old_artifact_bytes

    final_task = confirm_and_build(client, applied_task)
    assert final_task['artifact']['revision'] == final_revision
    final_root = parse(main.artifact_path(final_task).read_text(encoding='utf-8'), 'workflow')
    assert digest(final_root) == digest(current)
    final_nodes = {node['id']: node for node in final_root['workflow']['graph']['nodes']}
    current_nodes = {node['id']: node for node in current['workflow']['graph']['nodes']}
    assert final_nodes['code'] == current_nodes['code']
    assert 'upper()' in final_nodes['code']['data']['code']
    assert final_nodes['code']['position'] == current_nodes['code']['position']
    assert final_task['requirements_confirmed'] is True
    assert final_task['configuration_confirmed'] is True
    assert _ledger(tid) == ledger

    files, manifest = _unpack(_bundle(client, tid, final_revision))
    artifact_name = f'dify-workflow-r{final_revision}.yaml'
    report_name = f'report-r{final_revision}.md'
    assert manifest['revision'] == final_revision
    assert manifest['task_id'] == tid
    assert manifest['app_type'] == 'workflow'
    assert manifest['environment_id'] == final_task['environment_id']
    assert manifest['artifact_verification'] == 'static_only'
    assert manifest['files'][artifact_name]['sha256'] == final_task['artifact']['sha256']
    assert files[artifact_name] == main.artifact_path(final_task).read_bytes()
    assert all(manifest[field] is False for field in (
        'platform_checked', 'business_verified', 'network_requested', 'task_changed'))
    report = files[report_name].decode()
    assert '## 实际 DSL 保留来源' in report
    assert final_task['dsl_reference']['id'] in report
    assert final_task['dsl_overlay']['filename'] in report
    assert f'当前修订：r{final_revision}' in report
    assert _bundle(client, tid, snapshot_revision).status_code == 409


def test_environment_switch_stales_draft_then_discard_upload_and_new_target_draft(client):
    task, target_e2, path, payload = ready(client)
    tid = task['id']
    saved = save(client, path, payload)
    assert saved['draft_revision'] == 1 and saved['restorable'] is True
    old_draft = copy.deepcopy(saved['record'])
    assert main.store.get(KIND, tid)['draft_revision'] == 1
    assert main.store.get(KIND, tid)['preview_token'] == old_draft['preview_token']
    old_reference_meta = copy.deepcopy(task['dsl_reference'])
    old_reference = copy.deepcopy(main.store.get('dsl_reference', old_reference_meta['id']))
    old_task = copy.deepcopy(main.get_task(tid))
    ledger = _ledger(tid)
    assert target_e2['id'] != task['environment_id']

    # 固定seed前提：旧引用确实来自prepared的APP/E1，且E1有同APP成功导入回执。
    assert old_reference['source_app_id'] == APP
    assert old_reference['environment_id'] == task['environment_id']
    assert any(run.get('kind') == 'import' and run.get('status') == 'success'
               and run.get('environment_id') == task['environment_id']
               and (run.get('result') or {}).get('app_id') == APP
               for run in old_task['runs'])

    source_e3 = _env(client, '415源环境E3', 'https://source-e3.example')
    assert source_e3['id'] != task['environment_id']
    assert not any(run.get('environment_id') == source_e3['id'] for run in old_task['runs'])
    switched_response = client.patch(f'/api/tasks/{tid}', json={
        'environment_id': source_e3['id'], 'expected_revision': task['revision']})
    assert switched_response.status_code == 200, switched_response.text
    switched = switched_response.json()
    assert switched['revision'] == task['revision'] + 1
    assert switched['requirements_confirmed'] is False
    assert switched['configuration_confirmed'] is False
    assert switched['artifact'] is None and switched['dify_app_id'] is None
    assert switched['environment_id'] == source_e3['id']
    assert switched['dsl_reference'] == old_reference_meta
    assert main.store.get('dsl_reference', old_reference_meta['id']) == old_reference
    assert switched['runs'] == old_task['runs']
    assert not any(run.get('environment_id') == source_e3['id'] for run in switched['runs'])
    assert switched['messages'] == old_task['messages']
    assert switched['versions'][:-1] == old_task['versions']
    assert switched['versions'][-1]['label'] == '修改前保存'
    assert switched['versions'][-1]['revision'] == old_task['revision']
    assert switched['versions'][-1]['dsl_reference'] == old_reference_meta
    assert _ledger(tid) == ledger

    draft_state = client.get(path + '/draft')
    assert draft_state.status_code == 200, draft_state.text
    draft_value = draft_state.json()
    assert draft_value['stale'] is True
    assert draft_value['restorable'] is False
    assert draft_value['restore_inputs'] is None
    assert draft_value['record'] == old_draft
    assert '方案已变化' in draft_value['blocker']
    assert main.store.get(KIND, tid)['preview_token'] == old_draft['preview_token']

    before_stale_write = copy.deepcopy(main.get_task(tid))
    old_revision_write = client.put(path + '/draft', json={**payload, 'draft_revision': 1})
    assert old_revision_write.status_code == 409, old_revision_write.text
    assert main.get_task(tid) == before_stale_write
    assert main.store.get(KIND, tid)['preview_token'] == old_draft['preview_token']
    current_write = client.put(path + '/draft', json={
        **payload, 'revision': switched['revision'], 'draft_revision': 1,
        'preview_token': 'f' * 64})
    assert current_write.status_code == 422, current_write.text
    assert main.get_task(tid) == before_stale_write
    assert main.store.get(KIND, tid)['preview_token'] == old_draft['preview_token']
    assert _ledger(tid) == ledger

    merge_blocked = client.get(f'/api/tasks/{tid}/dsl-merge')
    assert merge_blocked.status_code == 422, merge_blocked.text
    assert 'DSL 来源环境已变化' in merge_blocked.text
    assert '重新读取' in merge_blocked.text or '放弃' in merge_blocked.text
    assert main.get_task(tid) == before_stale_write

    # 固定seed回归：E1旧APP在E3没有匹配导入回执，baseline_for契约要求精确422。
    # 这是需要先显式discard的既有基线保护，不是产品bug，也不能改成上传直接通过。
    references_before = copy.deepcopy(main.store.list('dsl_reference'))
    probe_content = yaml.safe_dump(old_reference['current'], allow_unicode=True)
    probe = client.post(f'/api/tasks/{tid}/dsl-reference', json={
        'revision': switched['revision'], 'content': probe_content})
    assert probe.status_code == 422, probe.text
    assert '没有匹配源应用和环境的真实导入基线' in probe.text
    assert main.get_task(tid) == before_stale_write
    assert main.store.list('dsl_reference') == references_before
    assert main.store.get('dsl_reference', old_reference_meta['id']) == old_reference
    assert main.store.get(KIND, tid) == old_draft
    assert main.store.get(KIND, tid)['preview_token'] == old_draft['preview_token']
    assert main.store.get(KIND, tid)['draft_revision'] == 1
    assert _ledger(tid) == ledger

    current = main.get_task(tid)
    discard = client.post(f'/api/tasks/{tid}/dsl-reference/discard', json={
        'revision': current['revision'], 'acknowledge_loss': True})
    assert discard.status_code == 200, discard.text
    discarded = discard.json()
    assert discarded['dsl_reference'] is None and discarded['dsl_overlay'] is None
    assert discarded['requirements_confirmed'] is False
    assert discarded['configuration_confirmed'] is False
    assert discarded['artifact'] is None and discarded['dify_app_id'] is None
    assert main.store.get('dsl_reference', old_reference_meta['id']) == old_reference
    assert main.store.get(KIND, tid)['preview_token'] == old_draft['preview_token']
    assert _ledger(tid) == ledger

    new_root = copy.deepcopy(old_reference['current'])
    code_node = next(node for node in new_root['workflow']['graph']['nodes'] if node['id'] == 'code')
    code_node['data']['code'] += '\n# E3 uploaded synthetic marker\n'
    code_node['position']['x'] += 9
    upload = client.post(f'/api/tasks/{tid}/dsl-reference', json={
        'revision': discarded['revision'],
        'content': yaml.safe_dump(new_root, allow_unicode=True)})
    assert upload.status_code == 200, upload.text
    uploaded_task = upload.json()['task']
    new_reference_meta = uploaded_task['dsl_reference']
    new_reference = main.store.get('dsl_reference', new_reference_meta['id'])
    assert new_reference['environment_id'] == source_e3['id']
    assert new_reference['source'] == 'uploaded_file'
    assert new_reference['source_app_id'] is None
    assert new_reference['environment_fingerprint'] == [source_e3['base_url'], source_e3['version']]
    assert new_reference['task_id'] == tid
    assert uploaded_task['revision'] > discarded['revision']
    assert uploaded_task['dsl_overlay'] is None
    assert main.store.get('dsl_reference', old_reference_meta['id']) == old_reference
    assert _ledger(tid) == ledger

    source = client.get(f'/api/tasks/{tid}/dsl-merge')
    assert source.status_code == 200, source.text
    merged = source.json()
    assert merged['reference_id'] == new_reference_meta['id']
    assert merged['unresolved'] == 0
    assert merged['validation']['valid'] is True
    assert 'E3 uploaded synthetic marker' in merged['content']

    target_e4 = _env(client, '415目标环境E4', 'https://target-e4.example')
    request = {
        'revision': uploaded_task['revision'],
        'reference_id': merged['reference_id'],
        'merge_token': merged['merge_token'],
        'document_token': merged['document_token'],
        'choices': {},
        'parallel_reviews': {},
        'loop_reviews': {},
        'target_document_token': None,
        'target_parallel_reviews': {},
        'target_loop_reviews': {},
        'target_environment_id': target_e4['id'],
        'expected_target_connection_revision': target_e4.get('connection_revision'),
        'node_models_json': {},
        'dataset_mapping': {},
        'node_rerankers': {},
        'dependency_mapping': {},
        'additional_dependencies': [],
        'acknowledge_unverified_target': True,
        'acknowledge_retained_external_settings': True,
        'acknowledge_dependency_consolidation': False,
    }
    before_mapping = copy.deepcopy(main.get_task(tid))
    old_token = client.put(path + '/draft', json={
        **payload, 'revision': uploaded_task['revision'], 'draft_revision': 1})
    assert old_token.status_code == 409, old_token.text
    assert main.get_task(tid) == before_mapping
    assert main.store.get(KIND, tid)['preview_token'] == old_draft['preview_token']
    assert _ledger(tid) == ledger

    preview = client.post(path + '/preview', json=request)
    assert preview.status_code == 200, preview.text
    mapping = preview.json()
    assert mapping['revision'] == uploaded_task['revision']
    assert mapping['source_document_token'] == merged['document_token']
    assert mapping['source_environment_id'] == source_e3['id']
    assert mapping['target_environment']['id'] == target_e4['id']
    assert mapping['can_download'] is True and mapping['can_apply'] is False
    assert mapping['task_modified'] is False
    assert mapping['platform_verified'] is False
    assert mapping['business_verified'] is False
    assert mapping['target_resources_verified'] is False
    assert main.get_task(tid) == before_mapping

    bogus_token = client.put(path + '/draft', json={
        **request, 'draft_revision': 1, 'preview_token': 'f' * 64})
    assert bogus_token.status_code == 409, bogus_token.text
    assert main.get_task(tid) == before_mapping
    assert main.store.get(KIND, tid)['preview_token'] == old_draft['preview_token']
    assert _ledger(tid) == ledger

    save_payload = {**request, 'draft_revision': 1, 'preview_token': mapping['preview_token']}
    saved_two = save(client, path, save_payload)
    assert saved_two['draft_revision'] == 2
    assert saved_two['restorable'] is True
    assert saved_two['confirmed'] is False
    assert saved_two['can_apply'] is False
    assert saved_two['record']['payload']['target_environment_id'] == target_e4['id']
    assert saved_two['record']['source_revision'] == uploaded_task['revision']
    assert saved_two['record']['preview_token'] == mapping['preview_token']
    assert saved_two['record']['target_document_token'] == mapping['document_token']
    assert saved_two['record']['target_context_token'] == mapping['target_context_token']
    assert '不保存旧输出DSL' in saved_two['note']
    assert '任务、凭据与审批不变' in saved_two['note']
    assert main.store.get(HISTORY, tid + ':1') == old_draft
    assert main.store.get('dsl_reference', old_reference_meta['id']) == old_reference
    assert main.get_task(tid) == before_mapping
    assert _ledger(tid) == ledger
