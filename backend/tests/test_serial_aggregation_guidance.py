"""443: serial reply/state aggregation guidance compiles, rejects unsafe variants, and is carried by planning requests."""
import copy
import json

import httpx
import pytest
import yaml

from test_api import client
from test_intake import new
from test_task_budget import provider
from app import main, node_guidance
from app.workflow_plan import compile_workflow_plan, validate_plan


@pytest.fixture(autouse=True)
def isolate_external_calls(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("本测试不得访问真实网络或调用真实模型")

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", forbidden)
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", forbidden)
    monkeypatch.setattr(main.DifyClient, "request", forbidden)
    monkeypatch.setattr(main, "call_model", forbidden)


def plan_task(plan, app_type="advanced-chat"):
    return {
        "id": "serial-aggregation-443",
        "name": "串联回复与状态聚合",
        "app_type": app_type,
        "configuration": {},
        "workflow_plan": plan,
    }


def compile_task(plan, app_type="advanced-chat"):
    return {"app_type": app_type, "configuration": {}, "workflow_plan": plan}


def serial_plan():
    return {
        "schema_version": 1,
        "conversation_variables": [{
            "name": "waiting", "var_type": "boolean", "initial_value": False,
            "description": "本会话是否处于等待", "persistence_policy": "per_conversation",
            "unwritten_policy": "retain_current",
        }],
        "nodes": [
            {"id": "start", "type": "start", "config": {"variables": []}},
            {"id": "choose", "type": "if-else", "config": {"cases": [{
                "case_id": "wait", "logical_operator": "and", "conditions": [{
                    "variable_selector": ["sys", "query"], "varType": "string",
                    "comparison_operator": "is", "value": "wait",
                }],
            }]}},
            {"id": "branch_true", "type": "code", "config": {
                "code_language": "python3",
                "code": "def main():\n    return {'reply': '等待状态已记录。', 'waiting': True}\n",
                "variables": [],
                "outputs": {"reply": {"type": "string"}, "waiting": {"type": "boolean"}},
            }},
            {"id": "branch_false", "type": "code", "config": {
                "code_language": "python3",
                "code": "def main():\n    return {'reply': '非等待状态已记录。', 'waiting': False}\n",
                "variables": [],
                "outputs": {"reply": {"type": "string"}, "waiting": {"type": "boolean"}},
            }},
            {"id": "merge_reply", "type": "variable-aggregator", "config": {
                "variables": [["branch_true", "reply"], ["branch_false", "reply"]],
                "output_type": "string", "selection_mode": "first_available",
            }},
            {"id": "merge_state", "type": "variable-aggregator", "config": {
                "variables": [["branch_true", "waiting"], ["branch_false", "waiting"]],
                "output_type": "boolean", "selection_mode": "first_available",
            }},
            {"id": "remember", "type": "assigner", "config": {"items": [{
                "variable_selector": ["conversation", "waiting"], "input_type": "variable",
                "operation": "over-write", "value": ["merge_state", "output"],
            }]}},
            {"id": "answer", "type": "answer", "config": {"answer": "{{#merge_reply.output#}}"}},
        ],
        "edges": [
            {"source": "start", "target": "choose"},
            {"source": "choose", "source_handle": "wait", "target": "branch_true"},
            {"source": "choose", "source_handle": "false", "target": "branch_false"},
            {"source": "branch_true", "target": "merge_reply"},
            {"source": "branch_false", "target": "merge_reply"},
            {"source": "merge_reply", "target": "merge_state"},
            {"source": "merge_state", "target": "remember"},
            {"source": "remember", "target": "answer"},
        ],
    }


def common_upstream_plan():
    return {
        "schema_version": 1,
        "conversation_variables": [{
            "name": "waiting", "var_type": "boolean", "initial_value": False,
            "description": "本会话是否处于等待", "persistence_policy": "per_conversation",
            "unwritten_policy": "retain_current",
        }],
        "nodes": [
            {"id": "start", "type": "start", "config": {"variables": []}},
            {"id": "prepare", "type": "code", "config": {
                "code_language": "python3",
                "code": "def main(text):\n    return {'waiting': text == 'wait'}\n",
                "variables": [{"variable": "text", "value_selector": ["sys", "query"]}],
                "outputs": {"waiting": {"type": "boolean"}},
            }},
            {"id": "choose", "type": "if-else", "config": {"cases": [{
                "case_id": "wait", "logical_operator": "and", "conditions": [{
                    "variable_selector": ["sys", "query"], "varType": "string",
                    "comparison_operator": "is", "value": "wait",
                }],
            }]}},
            {"id": "branch_true", "type": "template-transform", "config": {
                "template": "等待状态已记录。", "variables": [],
            }},
            {"id": "branch_false", "type": "template-transform", "config": {
                "template": "非等待状态已记录。", "variables": [],
            }},
            {"id": "merge_reply", "type": "variable-aggregator", "config": {
                "variables": [["branch_true", "output"], ["branch_false", "output"]],
                "output_type": "string", "selection_mode": "first_available",
            }},
            {"id": "remember", "type": "assigner", "config": {"items": [{
                "variable_selector": ["conversation", "waiting"], "input_type": "variable",
                "operation": "over-write", "value": ["prepare", "waiting"],
            }]}},
            {"id": "answer", "type": "answer", "config": {"answer": "{{#merge_reply.output#}}"}},
        ],
        "edges": [
            {"source": "start", "target": "prepare"},
            {"source": "prepare", "target": "choose"},
            {"source": "choose", "source_handle": "wait", "target": "branch_true"},
            {"source": "choose", "source_handle": "false", "target": "branch_false"},
            {"source": "branch_true", "target": "merge_reply"},
            {"source": "branch_false", "target": "merge_reply"},
            {"source": "merge_reply", "target": "remember"},
            {"source": "remember", "target": "answer"},
        ],
    }


def assert_rejected(plan):
    before = copy.deepcopy(plan)
    checked = validate_plan(plan_task(plan), plan)
    assert not checked["valid"] and checked["errors"] and plan == before
    text, compiled = compile_workflow_plan(compile_task(copy.deepcopy(plan)))
    assert not compiled["valid"] and not text
    return checked["errors"]


def native_edge_pairs(root):
    pairs = set()
    for row in root["workflow"]["graph"]["edges"]:
        data = row.get("data") if isinstance(row, dict) else None
        source = row.get("source") or (data or {}).get("source")
        target = row.get("target") or (data or {}).get("target")
        pairs.add((source, target))
    return pairs


SERIAL_EDGES = {
    ("start", "choose"),
    ("choose", "branch_true"),
    ("choose", "branch_false"),
    ("branch_true", "merge_reply"),
    ("branch_false", "merge_reply"),
    ("merge_reply", "merge_state"),
    ("merge_state", "remember"),
    ("remember", "answer"),
}


def test_serial_reply_and_state_aggregators_validate_and_compile():
    plan = serial_plan()
    before = copy.deepcopy(plan)
    checked = validate_plan(plan_task(plan), plan)
    assert checked["valid"], checked["errors"]
    assert plan == before

    text, compiled = compile_workflow_plan(compile_task(plan))
    assert compiled["valid"], compiled["errors"]
    assert plan == before
    root = yaml.safe_load(text)
    nodes = {row["id"]: row["data"] for row in root["workflow"]["graph"]["nodes"]}

    variables = root["workflow"]["conversation_variables"]
    assert len(variables) == 1
    assert variables[0]["name"] == "waiting"
    assert variables[0]["value_type"] == "boolean"
    assert variables[0]["value"] is False

    reply = nodes["merge_reply"]
    assert reply["type"] == "variable-aggregator" and reply["output_type"] == "string"
    assert reply["variables"] == [["branch_true", "reply"], ["branch_false", "reply"]]
    assert reply["advanced_settings"] == {"group_enabled": False, "groups": []}

    state = nodes["merge_state"]
    assert state["type"] == "variable-aggregator" and state["output_type"] == "boolean"
    assert state["variables"] == [["branch_true", "waiting"], ["branch_false", "waiting"]]
    assert state["advanced_settings"] == {"group_enabled": False, "groups": []}

    writers = [(node_id, node["items"]) for node_id, node in nodes.items() if node["type"] == "assigner"]
    assert len(writers) == 1
    node_id, items = writers[0]
    assert node_id == "remember" and len(items) == 1
    assert items[0]["variable_selector"] == ["conversation", "waiting"]
    assert items[0]["input_type"] == "variable"
    assert items[0]["operation"] == "over-write"
    assert items[0]["value"] == ["merge_state", "output"]
    assert "{{#merge_reply.output#}}" == nodes["answer"]["answer"]

    rule = next(
        rule for rule in node_guidance.lookup("advanced-chat", ["assigner"])["items"][0]["rules"]
        if "串联拓扑" in rule
    )
    assert "控制流只让两分支分别连入回复聚合" in rule
    assert "再由merge_reply依次连状态聚合" in rule
    assert "无需两分支直连merge_state" in rule
    assert "两聚合都须有来自两分支的真实边" not in rule
    assert native_edge_pairs(root) == SERIAL_EDGES


def test_branch_bypassing_merge_reply_into_merge_state_is_rejected():
    plan = serial_plan()
    plan["edges"] += [
        {"source": "branch_true", "target": "merge_state"},
        {"source": "branch_false", "target": "merge_state"},
    ]
    errors = assert_rejected(plan)
    assert any(
        "merge_state" in error or "answer" in error or "并行" in error or "上游" in error
        for error in errors
    )


def test_dangling_parallel_aggregator_is_rejected_even_when_config_is_present():
    plan = serial_plan()
    plan["edges"] = [
        edge for edge in plan["edges"]
        if not (edge["source"] == "merge_reply" and edge["target"] == "merge_state")
    ]
    plan["edges"].append({"source": "merge_reply", "target": "remember"})
    assert {"source": "merge_reply", "target": "remember"} in plan["edges"]
    assert {"source": "merge_state", "target": "remember"} in plan["edges"]
    assert not any(edge["target"] == "merge_state" for edge in plan["edges"])
    errors = assert_rejected(plan)
    assert any(
        "merge_state" in error and ("实际上游" in error or "没有任何候选" in error)
        for error in errors
    )


def test_fabricated_default_producer_is_rejected():
    plan = serial_plan()
    state = next(node for node in plan["nodes"] if node["id"] == "merge_state")
    state["config"]["variables"] = [["branch_true", "waiting"], ["ghost_producer", "waiting"]]
    assert not any(node["id"] == "ghost_producer" for node in plan["nodes"])
    assert not any(edge["source"] == "ghost_producer" for edge in plan["edges"])
    errors = assert_rejected(plan)
    assert any(
        error.startswith("变量聚合 merge_state：第 2 个候选") and "引用的节点不存在" in error
        for error in errors
    )


def test_missing_one_branch_candidate_is_rejected():
    plan = serial_plan()
    state = next(node for node in plan["nodes"] if node["id"] == "merge_state")
    state["config"]["variables"] = [["branch_true", "waiting"]]
    errors = assert_rejected(plan)
    assert any("没有任何候选" in error for error in errors)


def test_common_upstream_single_state_source_is_valid_without_extra_aggregator():
    plan = common_upstream_plan()
    checked = validate_plan(plan_task(plan), plan)
    assert checked["valid"], checked["errors"]
    text, compiled = compile_workflow_plan(compile_task(plan))
    assert compiled["valid"], compiled["errors"]
    nodes = {row["id"]: row["data"] for row in yaml.safe_load(text)["workflow"]["graph"]["nodes"]}
    aggregators = [node_id for node_id, node in nodes.items() if node["type"] == "variable-aggregator"]
    assert aggregators == ["merge_reply"]
    writers = [(node_id, node["items"]) for node_id, node in nodes.items() if node["type"] == "assigner"]
    assert len(writers) == 1 and writers[0][0] == "remember"
    assert writers[0][1][0]["value"] == ["prepare", "waiting"]


REQUIREMENTS = {
    "goal": "内部演示：维护每个会话的waiting布尔状态，query严格等于wait时标记true，其它输入标记false，并返回与会话状态分开的合成回复。",
    "audience": "内部演示人员使用公开合成文本，不代表真实客户或生产用户。",
    "input": "单个query字符串；严格等于wait时视为真，其它值（包括空白）视为假，不自动trim，不把空输入当错误。",
    "output": "固定合成回复，不输出状态判断以外的业务结论。",
    "rules": "只声明一个boolean会话状态waiting，初值false，按会话隔离且未更新保留；该变量全图唯一根writer，query严格等于wait时覆盖true，其它输入覆盖false；不新增其它状态或业务规则。",
    "knowledge": "不适用：不使用知识库、检索资料或外部接口、外部服务；无库、无外部依赖。",
    "exceptions": "技术失败时不把错误文本写进waiting，不伪造业务值；按技术错误停止或由平台报错，不转成业务结论。",
    "tests": "wait返回true且固定回复；other与空输入返回false且固定回复；技术失败不写状态、不作业务值。",
}

SPECIAL_ANSWERS = {
    "memory": "不依赖聊天历史；仅按本轮query更新waiting，不做多轮记忆。",
    "dialogue": "固定合成回复；不追问、不结束对话、不转人工。",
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
    current = client.get(f"/api/tasks/{task['id']}/intake").json()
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
    response = client.post(f"/api/tasks/{task['id']}/confirm", json={"revision": task["revision"], "kind": "requirements"})
    assert response.status_code == 200, response.text
    return response.json()


def test_real_planning_request_carries_serial_guidance_and_summary(client, monkeypatch):
    task = ready(client)
    candidate = serial_plan()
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

    _system, user = calls[0][0]["content"], json.loads(calls[0][1]["content"])
    assert user["user_selected_type"] == "advanced-chat"
    assigner = next(row for row in user["node_guidance"]["items"] if row["node_type"] == "assigner")
    assert any(
        "串联拓扑" in rule and "控制流只让两分支分别连入回复聚合" in rule
        and "再由merge_reply依次连状态聚合" in rule and "无需两分支直连merge_state" in rule
        and "merge_reply" in rule and "merge_state" in rule and "first_available" in rule
        for rule in assigner["rules"]
    )
    assert not any("两聚合都须有来自两分支的真实边" in rule for rule in assigner["rules"])
    assert any("聚合value配置不能代替控制流真实边" in rule and "无入边聚合" in rule and "虚构默认生产者" in rule and "false是有效候选" in rule for rule in assigner["rules"])
    assert user["node_guidance"]["verification"] == "static_guidance"
    assert user["node_guidance"]["runtime_verified"] is False

    summary = saved["planning_runs"][-1]["node_guidance"]
    assert summary["verification"] == "static_guidance" and summary["runtime_verified"] is False
    item = next(row for row in summary["items"] if row["id"] == assigner["id"])
    assert item["content_sha256"] == assigner["content_sha256"]


@pytest.mark.parametrize("app_type", ["workflow", "agent"])
def test_non_target_app_types_do_not_receive_serial_aggregation_guidance(app_type):
    task = {
        "id": "serial-aggregation-non-target",
        "app_type": app_type,
        "requirements": {
            "rules": "业务已明确分别合并回复与会话状态，使用merge_reply与merge_state串联，回复为string，状态为boolean。",
        },
        "workflow_plan": None,
    }
    value = node_guidance.for_task(task)
    dumped = json.dumps(value, ensure_ascii=False)
    assert "串联拓扑" not in dumped and "merge_reply" not in dumped and "merge_state" not in dumped
    assert all(row["node_type"] != "assigner" for row in value["items"])
    if app_type == "agent":
        assert value["items"] == []
        assert any("原生Agent" in note for note in value["notes"])
    else:
        assert "assigner" not in value["available_node_types"]
    summary = json.dumps(node_guidance.provenance(value), ensure_ascii=False)
    assert "/assigner/" not in summary and "串联拓扑" not in summary
