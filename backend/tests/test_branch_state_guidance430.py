"""430: public Chatflow branch-state example compiles, rejects unsafe variants, and is carried by the real planning request."""
import copy
import json
import re
from pathlib import Path

import httpx
import pytest
import yaml

from test_api import client
from test_intake import new
from test_task_budget import provider
from app import main
from app.workflow_plan import compile_workflow_plan, validate_plan

ROOT = Path(__file__).resolve().parents[2]
CONTRACT = ROOT / "docs/workflow-plan-contract.md"
HEADING = "## Complete Chatflow branch-state merge example"


@pytest.fixture(autouse=True)
def isolate_external_calls(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("本测试不得访问真实网络或调用真实模型")

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", forbidden)
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", forbidden)
    monkeypatch.setattr(main.DifyClient, "request", forbidden)
    monkeypatch.setattr(main, "call_model", forbidden)


def contract_example():
    text = CONTRACT.read_text(encoding="utf-8")
    section = text.split(HEADING + "\n", 1)[1]
    return json.loads(re.search(r"~~~json\n(.*?)\n~~~", section, re.S)[1])


def plan_task(plan, app_type="advanced-chat"):
    return {
        "id": "branch-state-430",
        "name": "分支状态合流",
        "app_type": app_type,
        "configuration": {},
        "workflow_plan": plan,
    }


def test_contract_example_compiles_with_boolean_merge_and_one_root_writer():
    plan = contract_example()
    before = copy.deepcopy(plan)
    content, checked = compile_workflow_plan(plan_task(plan))
    assert checked["valid"], checked["errors"]
    assert plan == before

    root = yaml.safe_load(content)
    variables = root["workflow"]["conversation_variables"]
    assert len(variables) == 1
    assert variables[0]["name"] == "waiting"
    assert variables[0]["value_type"] == "boolean"
    assert variables[0]["value"] is False

    nodes = {row["id"]: row["data"] for row in root["workflow"]["graph"]["nodes"]}
    merge = nodes["merge"]
    assert merge["type"] == "variable-aggregator"
    assert merge["output_type"] == "boolean"
    assert merge["variables"] == [["mark_true", "waiting"], ["mark_false", "waiting"]]
    assert merge["advanced_settings"] == {"group_enabled": False, "groups": []}

    writers = [(node_id, node["items"]) for node_id, node in nodes.items() if node["type"] == "assigner"]
    assert len(writers) == 1
    node_id, items = writers[0]
    assert node_id == "remember" and len(items) == 1
    assert items[0]["variable_selector"] == ["conversation", "waiting"]
    assert items[0]["input_type"] == "variable"
    assert items[0]["value"] == ["merge", "output"]

    for branch, expected in (("mark_true", True), ("mark_false", False)):
        code = next(row["config"]["code"] for row in plan["nodes"] if row["id"] == branch)
        scope = {}
        exec(code, scope)
        value = scope["main"]()["waiting"]
        assert value is expected and type(value) is bool


def test_mutually_exclusive_branch_writers_are_rejected_with_locations():
    valid = contract_example()
    broken = copy.deepcopy(valid)
    broken["nodes"] = [node for node in broken["nodes"] if node["id"] not in {"merge", "remember"}]
    broken["nodes"] += [
        {"id": "write_true", "type": "assigner", "config": {"items": [{
            "variable_selector": ["conversation", "waiting"], "input_type": "constant",
            "operation": "over-write", "value": True}]}},
        {"id": "write_false", "type": "assigner", "config": {"items": [{
            "variable_selector": ["conversation", "waiting"], "input_type": "constant",
            "operation": "over-write", "value": False}]}},
    ]
    broken["edges"] = [
        {"source": "start", "target": "choose"},
        {"source": "choose", "target": "mark_true", "source_handle": "wait"},
        {"source": "choose", "target": "mark_false", "source_handle": "false"},
        {"source": "mark_true", "target": "write_true"},
        {"source": "mark_false", "target": "write_false"},
        {"source": "write_true", "target": "answer"},
        {"source": "write_false", "target": "answer"},
    ]
    before = copy.deepcopy(broken)
    checked = validate_plan(plan_task(broken), broken)
    assert not checked["valid"] and broken == before
    conflicts = [error for error in checked["errors"] if "只允许一个根赋值节点" in error]
    assert len(conflicts) == 1, checked["errors"]
    conflict = conflicts[0]
    assert "conversation.waiting" in conflict
    assert "write_true" in conflict and "write_false" in conflict
    assert "items[0].variable_selector" in conflict
    assert validate_plan(plan_task(valid), valid)["valid"]


def test_string_branch_output_cannot_impersonate_boolean_aggregation():
    valid = contract_example()
    broken = copy.deepcopy(valid)
    for node_id in ("mark_true", "mark_false"):
        node = next(row for row in broken["nodes"] if row["id"] == node_id)
        node["config"]["outputs"]["waiting"]["type"] = "string"
    before = copy.deepcopy(broken)
    checked = validate_plan(plan_task(broken), broken)
    assert not checked["valid"] and broken == before
    assert any("与聚合输出 boolean 不一致" in error for error in checked["errors"])
    assert validate_plan(plan_task(valid), valid)["valid"]


def test_writer_cannot_read_sibling_branch_output_directly():
    valid = contract_example()
    broken = copy.deepcopy(valid)
    remember = next(row for row in broken["nodes"] if row["id"] == "remember")
    remember["config"]["items"][0]["value"] = ["mark_true", "waiting"]
    before = copy.deepcopy(broken)
    checked = validate_plan(plan_task(broken), broken)
    assert not checked["valid"] and broken == before
    assert any("mark_true" in error and "所有路径上游" in error for error in checked["errors"])
    assert validate_plan(plan_task(valid), valid)["valid"]


REQUIREMENTS = {
    "goal": "内部演示：维护每个会话的waiting布尔状态，query严格等于wait时标记true，其它输入标记false，并返回固定已记录回复。",
    "audience": "内部演示人员使用公开合成文本，不代表真实客户或生产用户。",
    "input": "单个query字符串；严格等于wait时视为真，其它值（包括空白）视为假，不自动trim，不把空输入当错误。",
    "output": "固定回复已记录本会话等待状态，不输出状态判断以外的业务结论。",
    "rules": "只声明一个boolean会话状态waiting，初值false，按会话隔离且未更新保留；该变量全图唯一根writer，query严格等于wait时覆盖true，其它输入覆盖false；不新增其它状态或业务规则。",
    "knowledge": "不适用：不使用知识库、检索资料或外部接口、外部服务；无库、无外部依赖。",
    "exceptions": "技术失败时不把错误文本写进waiting，不伪造业务值；按技术错误停止或由平台报错，不转成业务结论。",
    "tests": "wait返回true且固定回复；other与空输入返回false且固定回复；技术失败不写状态、不作业务值。",
}

SPECIAL_ANSWERS = {
    "memory": "不依赖聊天历史；仅按本轮query更新waiting，不做多轮记忆。",
    "dialogue": "固定回复已记录本会话等待状态；不追问、不结束对话、不转人工。",
    "retrieval": "不适用：不使用知识库或检索资料。",
    "external": "不适用：不调用外部接口或外部服务。",
    "conversation_state": "waiting为boolean；新会话初值false；query严格等于wait时覆盖true，其它输入（含空白）覆盖false；唯一根writer；未更新保留；按会话隔离。",
}


def ready(client):
    main_provider = provider(client)
    task = new(client, "advanced-chat", filled=False)
    task = client.patch(
        f"/api/tasks/{task['id']}",
        json={
            "requirements": REQUIREMENTS,
            "configuration": {
                "assistant_provider_id": main_provider["id"],
                "resource_plan": "仅本机静态构建和下载，不执行真实平台操作。",
            },
        },
    ).json()
    assert task["requirements"] == REQUIREMENTS
    current = client.get(f"/api/tasks/{task['id']}/intake").json()
    assert len(current["standard"]) == 13, [row["id"] for row in current["standard"]]
    default = "本项明确不适用：本任务只保留已明确的分支状态标记。"
    answers = {
        row["id"]: SPECIAL_ANSWERS.get(row["id"]) or REQUIREMENTS.get(row["id"]) or default
        for row in current["standard"]
    }
    response = client.post(
        f"/api/tasks/{task['id']}/intake/manual",
        json={
            "revision": task["revision"],
            "context_token": current["context_token"],
            "answers": answers,
            "acknowledge_review": True,
        },
    )
    assert response.status_code == 200, response.text
    task = response.json()
    assert task["requirements"] == REQUIREMENTS
    response = client.post(f"/api/tasks/{task['id']}/confirm", json={"revision": task["revision"], "kind": "requirements"})
    assert response.status_code == 200, response.text
    return response.json()


def test_actual_planning_request_carries_example_and_builds_native(client, monkeypatch):
    task = ready(client)
    candidate = contract_example()
    calls = []

    async def model(provider, key, messages, **kwargs):
        calls.append(copy.deepcopy(messages))
        return json.dumps(candidate), {"prompt_tokens": 100, "completion_tokens": 100}

    monkeypatch.setattr(main, "call_model", model)
    response = client.post(f"/api/tasks/{task['id']}/plan/generate", json={"revision": task["revision"]})
    assert response.status_code == 200, response.text
    saved = response.json()
    assert len(calls) == 1
    assert saved["workflow_plan"] == candidate
    assert task["requirements"] == REQUIREMENTS

    system, user = calls[0][0]["content"], json.loads(calls[0][1]["content"])
    assert HEADING in system
    shown = json.loads(re.search(r"## Complete Chatflow branch-state merge example.*?~~~json\n(.*?)\n~~~", system, re.S)[1])
    assert shown == candidate
    assert "Existing_plan_context remains the full preservation baseline" in system
    assert user["user_selected_type"] == "advanced-chat"
    assert user["requirements"] == REQUIREMENTS
    assert client.get(f"/api/tasks/{task['id']}").json()["requirements"] == user["requirements"]
    assert "ABC" not in json.dumps(user["requirements"], ensure_ascii=False)
    assert "大写" not in json.dumps(user["requirements"], ensure_ascii=False)
    assert user["existing_plan_context"] is None
    assigner = next(row for row in user["node_guidance"]["items"] if row["node_type"] == "assigner")
    assert any("first_available变量聚合" in rule for rule in assigner["rules"])

    response = client.post(f"/api/tasks/{task['id']}/confirm", json={"revision": saved["revision"], "kind": "configuration"})
    assert response.status_code == 200, response.text
    response = client.post(f"/api/tasks/{task['id']}/build", json={"revision": saved["revision"]})
    assert response.status_code == 200, response.text
    built = response.json()
    assert built["status"] == "draft_ready"
    assert built["artifact"]["verification"] == "static_only"
    assert not built.get("dify_app_id") and not built.get("runs")

    native = yaml.safe_load(client.get(f"/api/tasks/{task['id']}/artifact").text)
    variables = native["workflow"]["conversation_variables"]
    assert len(variables) == 1 and variables[0]["value_type"] == "boolean" and variables[0]["value"] is False
    nodes = {row["id"]: row["data"] for row in native["workflow"]["graph"]["nodes"]}
    assert nodes["merge"]["output_type"] == "boolean"
    assert nodes["merge"]["variables"] == [["mark_true", "waiting"], ["mark_false", "waiting"]]
    writers = [(node_id, node["items"]) for node_id, node in nodes.items() if node["type"] == "assigner"]
    assert len(writers) == 1 and writers[0][0] == "remember"
    assert writers[0][1][0]["value"] == ["merge", "output"]
    assert writers[0][1][0]["variable_selector"] == ["conversation", "waiting"]
