"""Model and rule-tool structured JSON must reject lossy decimals without repair."""
import json
import pytest
from test_api import client, approved, planning_provider, forbid_api_external_calls
from test_node_models import plan
from test_planning import USAGE
from test_planning_tools import setup, save, generate, reply, tool, wire, ledger
from app import main
from app.providers import extract_json, JSONValueIntegrityError
from app.planning_tools import candidate_value

NUMBERS = ['1e-999', '0.123456789012345678901']
WRAPPERS = ['plain', 'fence', 'prose']


def candidate_text(number=None):
    value = plan()
    text = json.dumps(value, ensure_ascii=False, separators=(',', ':'))
    assert '"temperature":0.1' in text
    if number is not None:
        text = text.replace('"temperature":0.1', '"temperature":' + number, 1)
    return text


def wrapped(raw, wrapper):
    if wrapper == 'plain':
        return raw
    if wrapper == 'fence':
        return '```json\n' + raw + '\n```'
    return '公开前缀\n' + raw + '\n公开后缀'


@pytest.mark.parametrize('number', NUMBERS)
@pytest.mark.parametrize('wrapper', WRAPPERS)
def test_extract_json_and_candidate_value_reject_lossy_decimal_as_value_integrity(number, wrapper):
    text = wrapped(candidate_text(number), wrapper)
    for parser in (extract_json, candidate_value):
        with pytest.raises(JSONValueIntegrityError) as caught:
            parser(text)
        assert '小数' in str(caught.value) and number not in str(caught.value)


@pytest.mark.parametrize('number,expected', [
    ('0.2', 0.2), ('2e-1', 0.2), ('1.2500e-1', 0.125), ('0e999', 0.0), ('-0.0', -0.0),
])
@pytest.mark.parametrize('wrapper', WRAPPERS)
def test_wire_equivalent_decimals_survive_both_model_parsers(number, expected, wrapper):
    text = wrapped(candidate_text(number), wrapper)
    for parser in (extract_json, candidate_value):
        value = parser(text)
        temperature = value['nodes'][1]['config']['model']['completion_params']['temperature']
        assert temperature == expected


def test_large_integer_quoted_numbers_and_prose_digits_survive():
    raw = candidate_text().replace(
        '"schema_version":1',
        '"schema_version":1,"audit_number":900719925474099312345678901,'
        '"quote":"原文 \\"1e-999\\" 与 0.123456789012345678901 保留"',
        1,
    )
    for text in (raw, '公开前缀 1e-999 0.123456789012345678901\n' + raw + '\n公开后缀'):
        for parser in (extract_json, candidate_value):
            value = parser(text)
            assert value['audit_number'] == 900719925474099312345678901
            assert value['quote'] == '原文 "1e-999" 与 0.123456789012345678901 保留'
            assert value['nodes'][1]['config']['model']['completion_params']['temperature'] == 0.1


@pytest.mark.parametrize('number', NUMBERS)
@pytest.mark.parametrize('wrapper', WRAPPERS)
def test_generate_once_rejects_lossy_model_decimal_records_usage_and_keeps_plan(client, monkeypatch, number, wrapper):
    planning_provider(client)
    task = approved(client)
    saved = client.post(f"/api/tasks/{task['id']}/plan", json={'revision': task['revision'], 'plan': plan()})
    assert saved.status_code == 200, saved.text
    before = saved.json()
    raw = wrapped(candidate_text(number), wrapper)
    calls = []
    async def fake(*args, **kwargs):
        calls.append(True)
        return raw, USAGE
    monkeypatch.setattr(main, 'call_model', fake)
    response = client.post(f"/api/tasks/{task['id']}/plan/generate-once", json={'revision': before['revision']})
    assert response.status_code == 422, response.text[:300]
    assert '小数' in response.text and number not in response.text
    assert calls == [True]
    after = client.get(f"/api/tasks/{task['id']}").json()
    run = after['planning_runs'][-1]
    assert run['single_attempt'] is True and run['stop_reason'] == 'invalid_plan_format'
    assert len(run['attempts']) == 1 and run['attempts'][0]['status'] == 'invalid'
    assert run['attempts'][0]['usage'] == USAGE
    assert run['last_response_excerpt'] == raw and not run.get('last_candidate')
    assert number not in '\n'.join(run['diagnostics'])
    for key in ('revision', 'requirements', 'configuration', 'workflow_plan',
                'requirements_confirmed', 'configuration_confirmed', 'artifact', 'runs'):
        assert after.get(key) == before.get(key), key
    entries = main.budgets.get(task['id'])['entries']
    assert len(entries) == 1 and entries[0]['status'] == 'settled' and entries[0]['cost_basis'] == 'reported_usage'


@pytest.mark.parametrize('number', NUMBERS)
@pytest.mark.parametrize('wrapper', WRAPPERS)
def test_rule_tool_candidate_lossy_decimal_stops_without_repair_or_plan_change(client, monkeypatch, number, wrapper):
    task, p = setup(client)
    old = plan()
    saved = client.post(f"/api/tasks/{task['id']}/plan", json={'revision': task['revision'], 'plan': old})
    assert saved.status_code == 200, saved.text
    task = saved.json()
    assert save(client, task).status_code == 200
    raw = wrapped(candidate_text(number), wrapper)
    calls = wire(monkeypatch, [reply(call=tool()), reply(raw)])
    response = generate(client, task)
    assert response.status_code == 422, response.text[:300]
    assert len(calls) == 2
    current = main.get_task(task['id'])
    run = current['planning_runs'][-1]
    assert run['stop_reason'] == 'invalid_plan_format'
    assert run['tool_receipts'][0]['status'] == 'completed'
    assert '小数' in run['message'] and number not in run['message']
    assert run['last_response_excerpt'] == raw and not run.get('last_candidate')
    assert current['workflow_plan'] == old
    entries = ledger(client, task)['entries']
    assert len(entries) == 2 and all(e['status'] == 'settled' for e in entries)
    assert run['attempts'][-1]['usage'] == USAGE


@pytest.mark.parametrize('wrapper', WRAPPERS)
def test_rule_tool_candidate_wire_equivalent_decimal_still_succeeds(client, monkeypatch, wrapper):
    task, p = setup(client)
    assert save(client, task).status_code == 200
    raw = wrapped(candidate_text('0.2'), wrapper)
    calls = wire(monkeypatch, [reply(call=tool()), reply(raw)])
    response = generate(client, task)
    assert response.status_code == 200, response.text[:300]
    assert len(calls) == 2
    saved = main.get_task(task['id'])
    assert saved['workflow_plan']['nodes'][1]['config']['model']['completion_params']['temperature'] == 0.2
