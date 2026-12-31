import copy
import json

import pytest

from test_api import client, approved, create, forbid_api_external_calls
from test_node_models import plan as node_model_plan
from app import main
from app.plan_text_codec import parse


def thinking_plan(value):
    p = node_model_plan()
    p['nodes'][1]['config']['model']['completion_params']['thinking'] = value
    return p


def plan_text(value):
    return json.dumps(value, ensure_ascii=False, separators=(',', ':'))


def reordered(value):
    if isinstance(value, dict):
        return {key: reordered(value[key]) for key in reversed(list(value))}
    if isinstance(value, list):
        return [reordered(item) for item in value]
    return value


def save_plan(client, task, value, *, form='plan'):
    body = {'revision': task['revision'], form: plan_text(value) if form == 'plan_text' else value}
    return client.post(f"/api/tasks/{task['id']}/plan", json=body)


def preview(client, task, value):
    return client.post(f"/api/tasks/{task['id']}/plan/change-preview", json={'revision': task['revision'], 'plan_text': plan_text(value)})


def workflow_with_plan(client, value):
    task = approved(client)
    response = save_plan(client, task, value)
    assert response.status_code == 200, response.text
    saved = response.json()
    for kind in ('requirements', 'configuration'):
        response = client.post(f"/api/tasks/{saved['id']}/confirm", json={'revision': saved['revision'], 'kind': kind})
        assert response.status_code == 200, response.text
        saved = response.json()
    assert saved['configuration_confirmed'] and saved['requirements_confirmed']
    return saved


def agent_with_plan(client, value):
    task = create(client, 'agent')
    requirements = {k: '明确的测试规则' for k in main.REQ_KEYS}
    task = client.patch(f"/api/tasks/{task['id']}", json={
        'requirements': requirements,
        'configuration': {'dify_model_provider': 'langgenius/deepseek/deepseek', 'dify_model': 'deepseek-flash',
                          'resource_plan': '本机新建技术 Agent；部署内建配置 CLI／沙箱需核对，不配置业务工具。'},
    }).json()
    response = client.post(f"/api/tasks/{task['id']}/confirm", json={'revision': task['revision'], 'kind': 'requirements'})
    assert response.status_code == 200, response.text
    response = save_plan(client, task, value)
    assert response.status_code == 200, response.text
    return response.json()


@pytest.mark.parametrize('old,new', [(False, 0), (1, True), (0, 0.0)], ids=['false-to-0', '1-to-true', '0-to-0.0'])
@pytest.mark.parametrize('form', ['plan', 'plan_text'])
def test_typed_thinking_change_previews_saves_advances_and_invalidates(client, old, new, form):
    old_plan = thinking_plan(old)
    task = workflow_with_plan(client, old_plan)
    old_revision = task['revision']
    old_versions = len(task['versions'])

    new_plan = thinking_plan(new)
    checked = preview(client, task, new_plan)
    assert checked.status_code == 200, checked.text
    result = checked.json()
    assert result['content_changed'] is True and result['node_changes']['changed'] == 1
    assert main.get_task(task['id'])['workflow_plan']['nodes'][1]['config']['model']['completion_params']['thinking'] == old
    assert main.get_task(task['id'])['revision'] == old_revision

    response = save_plan(client, task, new_plan, form=form)
    assert response.status_code == 200, response.text
    saved = response.json()
    thinking = saved['workflow_plan']['nodes'][1]['config']['model']['completion_params']['thinking']
    assert type(thinking) is type(new) and thinking == new
    assert type(parse(saved['plan_text'])['nodes'][1]['config']['model']['completion_params']['thinking']) is type(new)
    assert saved['revision'] == old_revision + 1
    assert saved['plan_stale'] is False and saved['configuration_confirmed'] is False
    assert saved['artifact'] is None and saved['requirements_confirmed'] is True
    assert len(saved['versions']) == old_versions + 1
    previous = saved['versions'][-1]
    assert previous['revision'] == old_revision
    old_saved = previous['workflow_plan']['nodes'][1]['config']['model']['completion_params']['thinking']
    assert type(old_saved) is type(old) and old_saved == old


@pytest.mark.parametrize('form', ['plan', 'plan_text'])
def test_unchanged_and_reordered_keys_do_not_advance_revision(client, form):
    task = workflow_with_plan(client, thinking_plan(False))
    before = copy.deepcopy(main.get_task(task['id']))
    same = thinking_plan(False)
    checked = preview(client, task, reordered(same))
    assert checked.status_code == 200 and checked.json()['content_changed'] is False
    response = save_plan(client, task, reordered(same), form=form)
    assert response.status_code == 200, response.text
    saved = response.json()
    assert saved['revision'] == before['revision'] and len(saved['versions']) == len(before['versions'])
    assert saved['workflow_plan']['nodes'][1]['config']['model']['completion_params']['thinking'] is False
    assert saved['configuration_confirmed'] is True and saved['requirements_confirmed'] is True


def test_invalid_preview_save_and_stale_revision_leave_plan_unchanged(client):
    task = workflow_with_plan(client, thinking_plan(False))
    before = copy.deepcopy(main.get_task(task['id']))
    invalid = thinking_plan({'type': 'disabled'})
    response = save_plan(client, task, invalid)
    assert response.status_code == 422
    response = client.post(f"/api/tasks/{task['id']}/plan/change-preview", json={'revision': task['revision'], 'plan_text': '{"nodes":[],"nodes":[]}'})
    assert response.status_code == 422
    response = client.post(f"/api/tasks/{task['id']}/plan/change-preview", json={'revision': task['revision'], 'plan_text': '{"v":NaN}'})
    assert response.status_code == 422
    response = save_plan(client, task, thinking_plan(True), form='plan_text')
    assert response.status_code == 200
    changed = response.json()
    response = save_plan(client, {**changed, 'revision': task['revision']}, thinking_plan(0))
    assert response.status_code == 409
    current = main.get_task(task['id'])
    assert current['revision'] == changed['revision']
    assert current['workflow_plan']['nodes'][1]['config']['model']['completion_params']['thinking'] is True
    assert before['workflow_plan']['nodes'][1]['config']['model']['completion_params']['thinking'] is False


def test_stale_plan_resave_still_clears_stale_and_advances(client):
    old_plan = thinking_plan(False)
    task = workflow_with_plan(client, old_plan)
    patched = client.patch(f"/api/tasks/{task['id']}", json={'requirements': {'goal': '新的业务目标'}}).json()
    assert patched['plan_stale'] is True and patched['revision'] == task['revision'] + 1
    response = save_plan(client, patched, old_plan)
    assert response.status_code == 200, response.text
    saved = response.json()
    assert saved['revision'] == patched['revision'] + 1 and saved['plan_stale'] is False
    assert saved['workflow_plan']['nodes'][1]['config']['model']['completion_params']['thinking'] is False


def test_agent_shared_plan_save_compares_json_types_and_reorder(client):
    agent_plan = {'schema_version': 1, 'scope': 'text', 'system_prompt': '只回答虚构编号，无编号时说明资料不足。'}
    task = agent_with_plan(client, agent_plan)
    old_revision = task['revision']
    checked = preview(client, task, reordered(agent_plan))
    assert checked.status_code == 200 and checked.json()['content_changed'] is False
    response = save_plan(client, task, reordered(agent_plan), form='plan_text')
    assert response.status_code == 200 and response.json()['revision'] == old_revision

    changed_plan = copy.deepcopy(agent_plan)
    changed_plan['system_prompt'] = '只回答虚构编号；无编号时明确说明资料不足。'
    checked = preview(client, task, changed_plan)
    assert checked.status_code == 200 and checked.json()['content_changed'] is True
    response = save_plan(client, task, changed_plan, form='plan_text')
    assert response.status_code == 200, response.text
    saved = response.json()
    assert saved['revision'] == old_revision + 1
    assert saved['agent_plan']['system_prompt'] == changed_plan['system_prompt']
    assert saved['configuration_confirmed'] is False and saved['requirements_confirmed'] is True
    assert saved['versions'][-1]['revision'] == old_revision
    assert saved['versions'][-1]['agent_plan']['system_prompt'] == agent_plan['system_prompt']
    response = save_plan(client, {**saved, 'revision': old_revision}, changed_plan)
    assert response.status_code == 409
