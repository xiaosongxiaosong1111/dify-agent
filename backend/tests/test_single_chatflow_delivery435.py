"""Chatflow single-shot generation, one-message edit, replanning review and dual delivery (435).

The whole task moves through the public task API only: POST /api/tasks, the explicit
manual intake API, /confirm, PATCH, /plan/generate-once, /messages, /build and
/delivery-bundle. It never seeds business state with store.put, save_task or
/intake/manual as a hidden store write path.

Model and Dify transports are fake; nothing here contacts or proves a real platform.
The original plan is the public node_guidance parameter-extractor advanced-chat
synthetic example. The eight business requirements and intake answers mirror what
that graph actually does: a model-based extraction of an explicitly provided
synthetic order number, echoed by the success template. They do not promise real
order validation, local text processing or any order/knowledge resource call. An
extraction miss only returns the current fixed prompt and is not treated as a model
failure. The one requested edit changes only the extraction-failure prompt, and the
second plan keeps every other node, edge and parameter.
"""
import copy
import hashlib
import io
import json
import zipfile

import pytest
import yaml

from app import main
from app.node_guidance import lookup
from test_api import client, forbid_api_external_calls, planning_provider

USAGE = {"prompt_tokens": 20, "completion_tokens": 30}
REQUIRED_FALSE = ("platform_checked", "business_verified", "network_requested", "task_changed")

# Public synthetic parameter-extractor advanced-chat example, not a business fixture.
EXAMPLE = lookup("advanced-chat", ["parameter-extractor"])["items"][0]
FIRST_PLAN = copy.deepcopy(EXAMPLE["example_plan"])
FAILURE_INDEX = next(index for index, node in enumerate(FIRST_PLAN["nodes"]) if node["id"] == "failure")
OLD_PROMPT = FIRST_PLAN["nodes"][FAILURE_INDEX]["config"]["template"]
NEW_PROMPT = "请补充准确的合成订单号。"
SECOND_PLAN = copy.deepcopy(FIRST_PLAN)
SECOND_PLAN["nodes"][FAILURE_INDEX]["config"]["template"] = NEW_PROMPT

DEMO_ORDER = "DEMO-001"
SUCCESS_TEMPLATE = next(node for node in FIRST_PLAN["nodes"] if node["id"] == "success")["config"]["template"]
SUCCESS_EXPECTED = SUCCESS_TEMPLATE.replace("{{ order }}", DEMO_ORDER)

# Eight requirements faithful to the synthetic extractor graph: it only extracts an
# explicitly supplied synthetic order number with the configured model and echoes it
# through the success template. No uppercase/local processing, no real validation and
# no order or knowledge resource is claimed or called.
REQ = {
    "goal": "仅演示从本轮对话文字中提取用户明确给出的合成订单号并原样回显；不实现真实订单校验、格式转换或本地大写处理。",
    "audience": "内部演示人员。",
    "input": "输入来自 Chatflow 本轮对话文字（sys.query）；用户可在文字中明确给出一个合成订单号。没有其他输入项；提取需要已配置的模型，不调用订单系统或外部服务。",
    "output": "提取成功时按成功模板回显提取到的订单号字符串；不做真实校验或格式转换。",
    "rules": f"仅把提取到的合成订单号填入成功分支模板并回显；成功模板为「{SUCCESS_TEMPLATE}」，只演示模板替换，不承诺校验真实业务。",
    "knowledge": "不使用任何知识来源、外部服务或已连接资源，仅用已配置模型提取；不调用订单系统。",
    "exceptions": "参数提取未成功时仅按固定提示「请补充明确订单号。」回显；该提示只表示未提取到订单号，不等于模型调用故障，也没有伪造成功。",
    "tests": f"仅核对模板：文字中明确给出合成订单号 {DEMO_ORDER} 时，成功模板回显「{SUCCESS_EXPECTED}」；未给出订单号时返回固定补充提示。不执行真实模型。",
}
MEMORY_ANSWER = "不保留跨轮上下文；本轮不启用会话记忆，每轮只处理本轮文字。"
DIALOGUE_ANSWER = "不需要开场白和建议问题；缺少订单号时直接提示补充。"
NEW_EXCEPTIONS = "参数提取未成功时仅按固定提示「请补充准确的合成订单号。」回显；该提示只表示未提取到订单号，不等于模型调用故障，也没有伪造成功。"
EDIT_MESSAGE = "请把提取失败的固定补充提示改成「请补充准确的合成订单号。」，其余规则保持不变。"

CONFIG = {
    "dify_model_provider": "test/provider",
    "dify_model": "test-model",
    "resource_plan": "仅生成本机静态成果，不导入Dify。",
}


@pytest.fixture(autouse=True)
def block_external(forbid_api_external_calls):
    return forbid_api_external_calls


def generate_once(client, task):
    return client.post(f"/api/tasks/{task['id']}/plan/generate-once", json={"revision": task["revision"]})


def _bundle(client, task):
    return client.get(f"/api/tasks/{task['id']}/delivery-bundle", params={"revision": task["revision"]})


def _unpack(response):
    assert response.status_code == 200, response.text
    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        assert archive.testzip() is None
        files = {name: archive.read(name) for name in archive.namelist()}
    manifest = json.loads(files["manifest.json"])
    assert set(files) == set(manifest["files"]) | {"manifest.json"}
    for name, row in manifest["files"].items():
        assert len(files[name]) == row["bytes"]
        assert hashlib.sha256(files[name]).hexdigest() == row["sha256"]
    return files, manifest


def _plan_without_failure_prompt(plan):
    value = copy.deepcopy(plan)
    for node in value["nodes"]:
        if node["id"] == "failure":
            node["config"].pop("template", None)
    return value


def _dsl_failure_prompt(raw):
    root = yaml.safe_load(raw)
    template = None
    for node in root["workflow"]["graph"]["nodes"]:
        if node["id"] == "failure":
            template = node["data"].get("template")
            node["data"]["template"] = "__FAILURE_PROMPT__"
    return root, template


def _assert_single_run(run, global_settings):
    assert run["single_attempt"] is True
    assert run["settings"]["max_retries"] == 0
    assert run["global_max_retries"] == global_settings["max_retries"]
    assert len(run["attempts"]) == 1
    attempt = run["attempts"][0]
    assert attempt["status"] == "valid"
    assert attempt["usage"] == USAGE
    assert attempt["cost_basis"] == "reported_usage"
    assert attempt["estimated_cost_usd"] > 0


def _message_review(context):
    """Build a source-checked intake review for the one requested text edit."""
    requirements = context["requirements"]
    sources = context["intake_sources"]
    edit_source = next(row for row in sources if row["kind"] == "message" and row["text"] == EDIT_MESSAGE)
    checks = []
    for topic in context["intake_standard"]:
        topic_id = topic["id"]
        if topic_id == "exceptions":
            evidence = {"kind": "message", "id": edit_source["id"], "quote": NEW_PROMPT}
        elif isinstance(requirements.get(topic_id), str) and requirements[topic_id].strip():
            evidence = {"kind": "requirement", "id": topic_id, "quote": requirements[topic_id][:3000]}
        else:
            decision = next(row for row in sources
                            if row["kind"] == "decision" and row["id"].endswith(":" + topic_id))
            evidence = {"kind": "decision", "id": decision["id"], "quote": decision["text"][:3000]}
        checks.append({"topic": topic_id, "status": "complete",
                       "detail": f"{topic_id} 已按本轮原始说明复核。", "evidence": [evidence]})
    return {
        "message": "已记录提取失败提示的文案变更，其余规则保持不变，请复核。",
        "requirements_patch": {"exceptions": NEW_EXCEPTIONS},
        "intake_review": {"schema_version": 1, "checks": checks, "questions": []},
    }


def test_single_chatflow_generate_edit_review_and_two_deliveries(client, monkeypatch):
    planning_provider(client)
    # Requirements mirror the actual synthetic extractor template, not a text transform.
    assert OLD_PROMPT == "请补充明确订单号。"
    assert SUCCESS_TEMPLATE == "成功分支处理订单号 {{ order }}，不据此认定业务有效。"
    assert SUCCESS_EXPECTED == "成功分支处理订单号 DEMO-001，不据此认定业务有效。"
    assert SUCCESS_EXPECTED in REQ["tests"]
    calls, plan_contexts, interview_contexts = [], [], []

    async def model(provider, key, messages, **kwargs):
        prompt = messages[1]["content"]
        if prompt.startswith("当前任务资料："):
            context = json.loads(prompt.removeprefix("当前任务资料："))
            calls.append("message")
            interview_contexts.append(context)
            return json.dumps(_message_review(context), ensure_ascii=False), USAGE
        context = json.loads(prompt)
        calls.append("planning")
        plan_contexts.append(context)
        if len(plan_contexts) == 1:
            assert context["existing_plan_context"] is None
            assert context["requirements"] == REQ
            return json.dumps(FIRST_PLAN, ensure_ascii=False), USAGE
        baseline = context["existing_plan_context"]
        assert baseline is not None and baseline["plan"] == FIRST_PLAN
        assert baseline["stale"] is True
        assert baseline["changed_requirements_fields"] == ["exceptions"]
        assert context["requirements"] == {**REQ, "exceptions": NEW_EXCEPTIONS}
        return json.dumps(SECOND_PLAN, ensure_ascii=False), USAGE

    monkeypatch.setattr(main, "call_model", model)

    created = client.post("/api/tasks", json={"name": "435公开Chatflow连续链", "app_type": "advanced-chat"})
    assert created.status_code == 201, created.text
    task = created.json()
    url = f"/api/tasks/{task['id']}"
    assert task["app_type"] == "advanced-chat"
    assert task["intake_required"] is True
    assert task["workflow_plan"] is None and task["artifact"] is None
    assert not any(task["requirements"].values())

    # A: initial business requirements through the normal explicit intake API, no model call.
    intake = client.get(f"{url}/intake").json()
    expected_topics = {row["id"] for row in intake["standard"]}
    assert expected_topics == set(REQ) | {"memory", "dialogue"}
    answers = {**REQ, "memory": MEMORY_ANSWER, "dialogue": DIALOGUE_ANSWER}
    response = client.post(f"{url}/intake/manual", json={
        "revision": task["revision"], "context_token": intake["context_token"],
        "answers": answers, "acknowledge_review": True})
    assert response.status_code == 200, response.text
    task = response.json()
    assert task["requirements"] == REQ
    assert task["requirements_confirmed"] is False
    assert task["intake_review"]["source"] == "user_declared"
    assert calls == []

    response = client.post(f"{url}/confirm", json={"kind": "requirements", "revision": task["revision"]})
    assert response.status_code == 200, response.text
    task = response.json()
    assert task["requirements_confirmed"] is True and task["configuration_confirmed"] is False

    before_settings = copy.deepcopy(main.get_settings())

    response = client.patch(url, json={"configuration": CONFIG, "expected_revision": task["revision"]})
    assert response.status_code == 200, response.text
    task = response.json()
    assert task["requirements_confirmed"] is True and task["configuration_confirmed"] is False
    # The no-memory intake answer must match the actual configuration and plan.
    assert task["configuration"]["conversation_memory"] is False
    assert not FIRST_PLAN.get("conversation_variables")
    assert MEMORY_ANSWER.startswith("不保留跨轮上下文")

    # A: one-shot generation saves the original guidance-based plan.
    response = generate_once(client, task)
    assert response.status_code == 200, response.text
    task = response.json()
    assert task["workflow_plan"] == FIRST_PLAN and task["plan_source"] == "model"
    assert task["requirements_confirmed"] is True and task["configuration_confirmed"] is False
    assert task["artifact"] is None
    _assert_single_run(task["planning_runs"][-1], before_settings)
    assert calls == ["planning"]

    response = client.post(f"{url}/confirm", json={"kind": "configuration", "revision": task["revision"]})
    assert response.status_code == 200, response.text
    task = response.json()
    assert task["configuration_confirmed"] is True

    response = client.post(f"{url}/build", json={"revision": task["revision"]})
    assert response.status_code == 200, response.text
    first = response.json()
    first_revision = first["revision"]
    assert first["workflow_plan"] == FIRST_PLAN
    assert first["artifact"]["revision"] == first_revision
    assert first["artifact"]["validation"]["valid"] is True
    assert first["artifact"]["verification"] == "static_only"

    first_files, first_manifest = _unpack(_bundle(client, first))
    first_name = f"dify-advanced-chat-r{first_revision}.yaml"
    assert first_manifest["revision"] == first_revision
    assert first_manifest["app_type"] == "advanced-chat"
    assert first_manifest["files"][first_name]["sha256"] == first["artifact"]["sha256"]
    assert first_files[first_name] == main.artifact_path(first).read_bytes()
    assert all(first_manifest[field] is False for field in REQUIRED_FALSE)
    first_root, first_template = _dsl_failure_prompt(first_files[first_name])
    assert first_root["app"]["mode"] == "advanced-chat"
    assert first_template == OLD_PROMPT
    assert first_root["workflow"]["conversation_variables"] == []
    compiled_success = next(node["data"]["template"] for node in first_root["workflow"]["graph"]["nodes"]
                            if node["id"] == "success")
    # Template-only check: substitute the public DEMO-001 order value, never run the model.
    assert compiled_success == SUCCESS_TEMPLATE
    assert compiled_success.replace("{{ order }}", DEMO_ORDER) == SUCCESS_EXPECTED
    first_report = first_files[f"report-r{first_revision}.md"].decode()
    assert f"版本：r{first_revision}" in first_report
    assert "类型：advanced-chat" in first_report
    assert "尚无匹配的真实导入记录" in first_report

    # B: exactly one normal message changes only the failure supplementary prompt.
    response = client.post(f"{url}/messages", json={"revision": first_revision, "content": EDIT_MESSAGE})
    assert response.status_code == 200, response.text
    edited = response.json()
    assert len(interview_contexts) == 1
    assert edited["revision"] == first_revision + 1
    assert edited["workflow_plan"] == FIRST_PLAN
    assert edited["requirements"] == {**REQ, "exceptions": NEW_EXCEPTIONS}
    assert edited["requirements_confirmed"] is False and edited["configuration_confirmed"] is False
    assert edited["artifact"] is None and edited["plan_stale"] is True
    assert _bundle(client, first).status_code == 409
    edited_intake = client.get(f"{url}/intake").json()
    assert edited_intake["can_confirm"] is True and edited_intake["stale"] is False

    response = client.post(f"{url}/confirm", json={"kind": "requirements", "revision": edited["revision"]})
    assert response.status_code == 200, response.text
    edited = response.json()
    assert edited["requirements_confirmed"] is True

    # B: one-shot replanning returns a review candidate, not an automatic overwrite.
    response = generate_once(client, edited)
    assert response.status_code == 422, response.text
    pending = client.get(url).json()
    assert pending["revision"] == edited["revision"]
    assert pending["workflow_plan"] == FIRST_PLAN
    assert pending["artifact"] is None and pending["plan_stale"] is True
    second_run = pending["planning_runs"][-1]
    assert second_run["status"] == "paused" and second_run["stop_reason"] == "replanning_review"
    assert second_run["last_candidate"] == SECOND_PLAN
    _assert_single_run(second_run, before_settings)
    assert calls == ["planning", "message", "planning"]

    retained = client.get(f"{url}/planning/{second_run['id']}/candidate").json()
    assert json.loads(retained["plan_text"]) == SECOND_PLAN
    assert retained["formal_plan_changed"] is False
    assert retained["verification"] == "retained_candidate_unverified"

    # B: field-by-field comparison then explicit normal-API save.
    selection = client.get(f"{url}/planning/{second_run['id']}/candidate-selection",
                           params={"revision": pending["revision"]})
    assert selection.status_code == 200, selection.text
    metadata = selection.json()
    changes = metadata["changes"]
    assert len(changes) == 1
    row = changes[0]
    assert row["operation"] == "replace"
    assert row["path"] == ["nodes", FAILURE_INDEX, "config", "template"]
    assert json.loads(row["before"]["text"]) == OLD_PROMPT
    assert json.loads(row["after"]["text"]) == NEW_PROMPT
    assert metadata["formal_plan_changed"] is False
    assert metadata["network_requested"] is False
    assert metadata["business_verified"] is False

    composed = client.post(f"{url}/planning/{second_run['id']}/candidate-selection/compose", json={
        "revision": pending["revision"], "review_token": metadata["review_token"],
        "selected_ids": [row["id"]]})
    assert composed.status_code == 200, composed.text
    draft = composed.json()
    assert draft["selected_count"] == 1 and draft["formal_plan_changed"] is False
    assert json.loads(draft["plan_text"]) == SECOND_PLAN

    response = client.post(f"{url}/plan", json={
        "revision": pending["revision"], "plan_text": draft["plan_text"]})
    assert response.status_code == 200, response.text
    adopted = response.json()
    assert adopted["revision"] == pending["revision"] + 1
    assert adopted["workflow_plan"] == SECOND_PLAN
    assert adopted["plan_stale"] is False
    assert adopted["requirements_confirmed"] is True and adopted["configuration_confirmed"] is False

    response = client.post(f"{url}/confirm", json={"kind": "configuration", "revision": adopted["revision"]})
    assert response.status_code == 200, response.text
    adopted = response.json()
    assert adopted["configuration_confirmed"] is True

    response = client.post(f"{url}/build", json={"revision": adopted["revision"]})
    assert response.status_code == 200, response.text
    second = response.json()
    second_revision = second["revision"]
    assert second_revision == adopted["revision"]
    assert second["workflow_plan"] == SECOND_PLAN
    assert second["artifact"]["revision"] == second_revision
    assert second["artifact"]["validation"]["valid"] is True

    second_files, second_manifest = _unpack(_bundle(client, second))
    second_name = f"dify-advanced-chat-r{second_revision}.yaml"
    assert second_manifest["revision"] == second_revision
    assert second_manifest["app_type"] == "advanced-chat"
    assert second_manifest["files"][second_name]["sha256"] == second["artifact"]["sha256"]
    assert second_files[second_name] == main.artifact_path(second).read_bytes()
    assert second_files[second_name] != first_files[first_name]
    assert all(second_manifest[field] is False for field in REQUIRED_FALSE)
    second_report = second_files[f"report-r{second_revision}.md"].decode()
    assert f"版本：r{second_revision}" in second_report
    assert "类型：advanced-chat" in second_report
    assert "尚无匹配的真实导入记录" in second_report

    second_root, second_template = _dsl_failure_prompt(second_files[second_name])
    assert second_root["app"]["mode"] == "advanced-chat"
    assert second_template == NEW_PROMPT
    # Only the requested business wording differs in the compiled Chatflow DSL.
    assert first_root == second_root
    assert OLD_PROMPT in REQ["exceptions"] and NEW_PROMPT in NEW_EXCEPTIONS
    assert _plan_without_failure_prompt(FIRST_PLAN) == _plan_without_failure_prompt(SECOND_PLAN)

    # The first package and its artifact remain byte-identical and are not overwritten.
    old_path = main.DATA_ROOT / second["id"] / f"artifact-r{first_revision}.yaml"
    assert old_path.read_bytes() == first_files[first_name]
    assert _bundle(client, first).status_code == 409

    # Edit invalidated configuration/history and the new revision carries requirements forward.
    confirmation_rows = {(row["kind"], row["revision"], row.get("carried_from_revision"))
                         for row in second["confirmations"]}
    assert ("requirements", edited["revision"], None) in confirmation_rows
    assert ("requirements", second_revision, edited["revision"]) in confirmation_rows
    assert ("configuration", second_revision, None) in confirmation_rows
    assert any(row["revision"] == first_revision and row.get("workflow_plan") == FIRST_PLAN
               for row in second["versions"])
    assert any(row["revision"] == second_revision
               and (row.get("artifact") or {}).get("sha256") == second["artifact"]["sha256"]
               for row in second["versions"])

    # Both one-shot planning runs: single attempt, no retry, unchanged global settings.
    planning_runs = [run for run in second["planning_runs"] if run.get("single_attempt")]
    assert len(planning_runs) == 2
    for run in planning_runs:
        _assert_single_run(run, before_settings)
    assert main.get_settings() == before_settings
    assert calls == ["planning", "message", "planning"]
    assert len(plan_contexts) == 2 and len(interview_contexts) == 1
    ledger = main.budgets.get(second["id"])
    assert len(ledger["entries"]) == 3
    assert all(entry["status"] == "settled" for entry in ledger["entries"])
