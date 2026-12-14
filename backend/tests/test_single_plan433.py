import copy
import json

import pytest

from app import main
from app.providers import ProviderError
from test_api import client, create, approved, planning_provider, forbid_api_external_calls
from test_workflow_plan import base_plan

USAGE = {"prompt_tokens": 20, "completion_tokens": 30}
BAD_JSON = '{"nodes":'


@pytest.fixture(autouse=True)
def block_external(forbid_api_external_calls):
    return forbid_api_external_calls


def model_queue(monkeypatch, responses):
    calls = []
    queue = list(responses)

    async def fake(*args, **kwargs):
        calls.append(args[2] if len(args) > 2 else kwargs.get("messages"))
        value = queue.pop(0)
        if isinstance(value, BaseException):
            raise value
        return value, USAGE

    monkeypatch.setattr(main, "call_model", fake)
    return calls


def generate_once(client, task, **body):
    return client.post(f"/api/tasks/{task['id']}/plan/generate-once", json={"revision": task["revision"], **body})


def test_single_generate_saves_one_candidate_but_keeps_configuration_unconfirmed(client, monkeypatch):
    planning_provider(client)
    task = approved(client)
    before = copy.deepcopy(main.get_settings())
    calls = model_queue(monkeypatch, [json.dumps(base_plan(), ensure_ascii=False)])

    response = generate_once(client, task)

    assert response.status_code == 200, response.text
    saved = response.json()
    assert saved["plan_source"] == "model"
    assert saved["configuration_confirmed"] is False
    assert saved["workflow_plan"] == base_plan()
    operation = saved["planning_runs"][-1]
    assert operation["single_attempt"] is True
    assert operation["global_max_retries"] == before["max_retries"]
    assert operation["settings"]["max_retries"] == 0
    assert len(operation["attempts"]) == 1 and operation["attempts"][0]["status"] == "valid"
    assert operation["attempts"][0]["usage"] == USAGE
    assert len(calls) == 1
    assert main.get_settings() == before
    assert len(main.budgets.get(task["id"])["entries"]) == 1


def test_single_bad_json_calls_once_and_keeps_saved_graph_while_old_generate_still_repairs(client, monkeypatch):
    planning_provider(client)
    task = approved(client)
    model_queue(monkeypatch, [json.dumps(base_plan(), ensure_ascii=False)])
    first = client.post(f"/api/tasks/{task['id']}/plan/generate", json={"revision": task["revision"]})
    assert first.status_code == 200, first.text
    task = first.json()
    old_plan = copy.deepcopy(main.get_task(task["id"])["workflow_plan"])
    old_revision = task["revision"]
    before = copy.deepcopy(main.get_settings())

    single_calls = model_queue(monkeypatch, [BAD_JSON])
    response = generate_once(client, task)

    assert response.status_code == 422
    assert len(single_calls) == 1
    current = main.get_task(task["id"])
    assert current["workflow_plan"] == old_plan
    assert current["revision"] == old_revision
    assert current["status"] == "paused"
    operation = current["planning_runs"][-1]
    assert operation["single_attempt"] is True
    assert operation["settings"]["max_retries"] == 0
    assert len(operation["attempts"]) == 1
    assert operation["attempts"][0]["status"] == "invalid"
    assert operation["attempts"][0]["response_excerpt"] == BAD_JSON
    assert operation["attempts"][0]["usage"] == USAGE
    assert main.get_settings() == before

    repair_calls = model_queue(monkeypatch, [BAD_JSON, json.dumps(base_plan(), ensure_ascii=False)])
    repaired = client.post(f"/api/tasks/{task['id']}/plan/generate", json={"revision": old_revision})

    assert repaired.status_code == 200, repaired.text
    assert len(repair_calls) == 2
    assert repaired.json()["workflow_plan"] == base_plan()
    assert main.get_settings() == before


@pytest.mark.parametrize("body", [
    {"revision": 0},
    {"revision": -1},
    {"revision": "1"},
    {"revision": 1.5},
    {"revision": True},
    {"revision": 1, "auto_fix": False},
    {"revision": 1, "single_attempt": True},
])
def test_single_request_rejects_bad_revision_and_extra_fields_without_dispatch(client, body):
    task = create(client)
    before = len(main.get_task(task["id"])["planning_runs"])
    response = client.post(f"/api/tasks/{task['id']}/plan/generate-once", json=body)
    assert response.status_code == 422
    assert len(main.get_task(task["id"])["planning_runs"]) == before


def test_single_stale_revision_rejects_without_dispatch(client, monkeypatch):
    planning_provider(client)
    task = approved(client)
    calls = model_queue(monkeypatch, [json.dumps(base_plan(), ensure_ascii=False)])
    before = len(main.get_task(task["id"])["planning_runs"])

    response = client.post(f"/api/tasks/{task['id']}/plan/generate-once", json={"revision": task["revision"] - 1})

    assert response.status_code == 409
    assert calls == []
    assert len(main.get_task(task["id"])["planning_runs"]) == before


def test_single_rejects_agent_without_dispatch(client, monkeypatch):
    calls = model_queue(monkeypatch, [json.dumps(base_plan(), ensure_ascii=False)])
    task = create(client, app_type="agent")

    response = generate_once(client, task)

    assert response.status_code == 422
    assert "Workflow 或 Chatflow" in response.text
    assert calls == []
    assert main.get_task(task["id"])["planning_runs"] == []


def test_single_rejects_enabled_tool_policy_without_dispatch(client, monkeypatch):
    planning_provider(client)
    task = approved(client)
    calls = model_queue(monkeypatch, [json.dumps(base_plan(), ensure_ascii=False)])
    main.store.put("planning_tool_policy", task["id"], {"id": task["id"], "enabled": True, "policy_revision": 1, "scope_version": 3, "source_token": None, "history": []})
    before = len(main.get_task(task["id"])["planning_runs"])

    response = generate_once(client, task)

    assert response.status_code == 422
    assert "工具规划策略已启用" in response.text
    assert calls == []
    assert len(main.get_task(task["id"])["planning_runs"]) == before


def test_single_with_global_zero_still_dispatches_once_without_repair(client, monkeypatch):
    planning_provider(client)
    task = approved(client)
    main.store.put("settings", "execution", {"max_retries": 0, "max_minutes": 10, "max_cost_usd": 1.0})
    calls = model_queue(monkeypatch, [BAD_JSON])

    response = generate_once(client, task)

    assert response.status_code == 422
    assert len(calls) == 1
    operation = main.get_task(task["id"])["planning_runs"][-1]
    assert operation["single_attempt"] is True
    assert operation["settings"]["max_retries"] == 0
    assert operation["global_max_retries"] == 0
    assert len(operation["attempts"]) == 1
    assert main.get_settings()["max_retries"] == 0


def test_single_task_budget_block_dispatches_zero_calls(client, monkeypatch):
    planning_provider(client)
    task = approved(client)
    ledger = main.budgets.get(task["id"], create=True)
    ledger["limit_usd"] = "0"
    main.store.put("task_budget", task["id"], ledger)
    calls = model_queue(monkeypatch, [json.dumps(base_plan(), ensure_ascii=False)])

    response = generate_once(client, task)

    assert response.status_code == 422
    assert calls == []
    operation = main.get_task(task["id"])["planning_runs"][-1]
    assert operation["single_attempt"] is True
    assert all(attempt["status"] != "returned" for attempt in operation["attempts"])


def test_single_missing_pricing_dispatches_zero_calls(client, monkeypatch):
    planning_provider(client, pricing=False)
    task = approved(client)
    calls = model_queue(monkeypatch, [json.dumps(base_plan(), ensure_ascii=False)])

    response = generate_once(client, task)

    assert response.status_code == 422
    assert "单价" in response.text
    assert calls == []
    operation = main.get_task(task["id"])["planning_runs"][-1]
    assert operation["single_attempt"] is True
    assert operation["attempts"] == []


def test_single_chatflow_valid_plan_succeeds_once(client, monkeypatch):
    planning_provider(client)
    task = approved(client, app_type="advanced-chat")
    before = copy.deepcopy(main.get_settings())
    plan = base_plan("advanced-chat")
    calls = model_queue(monkeypatch, [json.dumps(plan, ensure_ascii=False)])

    response = generate_once(client, task)

    assert response.status_code == 200, response.text
    saved = response.json()
    assert saved["workflow_plan"] == plan
    assert saved["configuration_confirmed"] is False
    operation = saved["planning_runs"][-1]
    assert operation["single_attempt"] is True
    assert operation["settings"]["max_retries"] == 0
    assert len(operation["attempts"]) == 1 and operation["attempts"][0]["status"] == "valid"
    assert operation["attempts"][0]["usage"] == USAGE
    assert len(calls) == 1
    assert main.get_settings() == before


def test_single_provider_error_without_usage_keeps_old_plan_and_ledger(client, monkeypatch):
    planning_provider(client)
    task = approved(client)
    model_queue(monkeypatch, [json.dumps(base_plan(), ensure_ascii=False)])
    first = client.post(f"/api/tasks/{task['id']}/plan/generate", json={"revision": task["revision"]})
    assert first.status_code == 200, first.text
    task = first.json()
    tid = task["id"]
    old_plan = copy.deepcopy(main.get_task(tid)["workflow_plan"])
    old_revision = task["revision"]
    old_entries = copy.deepcopy(main.budgets.get(tid)["entries"])
    assert len(old_entries) == 1 and old_entries[0]["status"] == "settled"

    calls = model_queue(monkeypatch, [ProviderError("公开合成失败")])
    response = generate_once(client, task)

    assert response.status_code == 422
    assert len(calls) == 1
    current = main.get_task(tid)
    assert current["workflow_plan"] == old_plan
    assert current["revision"] == old_revision
    assert current["status"] == "paused"
    operation = current["planning_runs"][-1]
    assert operation["single_attempt"] is True
    assert operation["settings"]["max_retries"] == 0
    assert len(operation["attempts"]) == 1
    attempt = operation["attempts"][0]
    assert attempt["status"] == "unknown_usage"
    assert attempt["usage"] is None
    assert attempt["cost_basis"] == "reserved_unknown_usage"
    assert attempt["estimated_cost_usd"] == attempt["reserved_cost_usd"]

    ledger = main.budgets.get(tid)
    assert ledger["entries"][:-1] == old_entries
    assert len(ledger["entries"]) == 2
    entry = ledger["entries"][-1]
    assert entry["status"] == "unknown"
    assert entry["call_status"] == "failed_or_interrupted"
    assert entry["charged_usd"] is None
    assert entry["cost_basis"] == "reserved_unknown_usage"
    assert float(entry["reserved_usd"]) == attempt["reserved_cost_usd"]
    assert main.budgets.state(ledger)["unknown_count"] == 1

    history = client.get(f"/api/tasks/{tid}/planning").json()
    last = history["runs"][-1]
    assert last["single_attempt"] is True
    assert last["attempts"][0]["usage"] is None
    assert last["attempts"][0]["cost_basis"] == "reserved_unknown_usage"
