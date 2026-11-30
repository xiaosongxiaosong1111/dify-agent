"""Normal-page API chain: material -> conflicts -> intake -> config invalidation -> static delivery.

Synthetic text only. No legacy test_api.create/approved shortcut, no direct task field writes.
The plan is an explicit manual synthetic graph, not a model-generated plan.
"""
import copy
import hashlib
import io
import json
import zipfile

import httpx
import pytest
from fastapi.responses import Response

from test_api import client
from app import main


REQ = {
    "goal": "处理售后资料退款规则问答并返回可见回答。",
    "audience": "内部开发演示用户。",
    "input": "每次请求必须有必填 query 文字。",
    "output": "返回 answer 文字。",
    "rules": "退款期限为 7 天；其他规则保持。",
    "knowledge": "使用本轮上传的公开合成退款资料。",
    "exceptions": "缺少资料时返回固定提示，不伪造政策事实。",
    "tests": "资料写 30 天，草稿写 7 天，必须由用户裁定。",
}
RULES7 = REQ["rules"]
RULES30 = "退款期限为 30 天；其他规则保持。"
MATERIAL = "退款政策：退款期限为 30 天；其他规则保持。\n本资料为公开合成样例。"
MATERIAL_QUOTE = "退款期限为 30 天；其他规则保持。"

# Minimal synthetic advanced-chat graph with visible output; not the after-sales 23-node template.
MIN_PLAN = {
    "schema_version": 1,
    "nodes": [
        {"id": "start", "type": "start", "config": {"variables": []}},
        {
            "id": "grounded",
            "type": "template-transform",
            "config": {
                "template": "合成资料片段：退款期限为 30 天。用户问题：{{#sys.query#}}",
                "variables": [],
            },
        },
        {"id": "answer", "type": "answer", "config": {"answer": "{{#grounded.output#}}"}},
    ],
    "edges": [
        {"source": "start", "target": "grounded"},
        {"source": "grounded", "target": "answer"},
    ],
}


@pytest.fixture(autouse=True)
def forbid_external_calls(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("跨阶段隔离测试不得访问真实 HTTP、模型或 Dify")

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", forbidden)
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", forbidden)
    monkeypatch.setattr(main.DifyClient, "request", forbidden)
    monkeypatch.setattr(main, "call_model", forbidden)


def new_normal_chat(client):
    response = client.post(
        "/api/tasks",
        json={"name": "410跨阶段合成任务", "app_type": "advanced-chat"},
    )
    assert response.status_code == 201, response.text
    task = response.json()
    assert task["intake_required"] is True
    assert task["plan_review_required"] is True
    assert task["requirements_confirmed"] is False
    assert task["configuration_confirmed"] is False
    response = client.patch(
        f"/api/tasks/{task['id']}",
        json={"requirements": REQ, "expected_revision": task["revision"]},
    )
    assert response.status_code == 200, response.text
    return response.json()


def upload_material(client, task):
    response = client.post(
        f"/api/tasks/{task['id']}/materials",
        files={"file": ("公开合成退款资料.md", MATERIAL.encode("utf-8"), "text/markdown")},
        data={"expected_revision": str(task["revision"])},
    )
    assert response.status_code == 200, response.text
    task = response.json()
    material = task["materials"][-1]
    assert material["status"] == "parsed" and material["text"] == MATERIAL
    response = client.patch(
        f"/api/tasks/{task['id']}/materials/{material['id']}",
        json={"revision": task["revision"], "reference_mode": "borrow"},
    )
    assert response.status_code == 200, response.text
    return response.json(), material["id"]


def conflict_review(material_id, rules=RULES7):
    return {
        "schema_version": 1,
        "conflicts": [
            {
                "id": "C1",
                "title": "退款期限冲突",
                "sources": [
                    {"kind": "requirement", "id": "rules", "quote": rules},
                    {"kind": "material", "id": material_id, "quote": MATERIAL_QUOTE},
                ],
                "question": "本次按 7 天还是 30 天处理退款？",
                "options": [
                    {
                        "id": "A",
                        "label": "保留 7 天草稿",
                        "requirements_patch": {"rules": RULES7},
                        "experience": "沿用原草稿",
                        "cost": "无",
                        "manual_work": "需核对资料",
                    },
                    {
                        "id": "B",
                        "label": "采用 30 天资料规则",
                        "requirements_patch": {"rules": RULES30},
                        "experience": "与公开合成资料一致",
                        "cost": "可能影响退款成本，待核对",
                        "manual_work": "需更新需求",
                    },
                ],
                "recommended_option_id": "A",
                "recommendation_reason": "两种来源都有原文，必须由用户选择，不自动判真。",
            }
        ],
        "notes": "人工合成冲突检查，仅验证来源、裁定和确认门禁。",
    }


def save_and_decide(client, task, material_id):
    response = client.post(
        f"/api/tasks/{task['id']}/conflicts",
        json={"revision": task["revision"], "review": conflict_review(material_id)},
    )
    assert response.status_code == 200, response.text
    task = response.json()
    assert task["conflict_enabled"] is True
    state = client.get(f"/api/tasks/{task['id']}/conflicts").json()
    assert state["review_token"]
    response = client.post(
        f"/api/tasks/{task['id']}/conflicts/decide",
        json={
            "revision": task["revision"],
            "review_token": state["review_token"],
            "conflict_id": "C1",
            "option_id": "B",
            "acknowledge_review": True,
            "acknowledge_replacement": True,
        },
    )
    assert response.status_code == 200, response.text
    task = response.json()
    assert task["requirements"]["rules"] == RULES30
    assert task["requirements_confirmed"] is False
    assert task["configuration_confirmed"] is False
    assert task["artifact"] is None
    state = client.get(f"/api/tasks/{task['id']}/conflicts").json()
    assert state["record"]["review"]["conflicts"] == []
    response = client.post(
        f"/api/tasks/{task['id']}/conflicts/confirm",
        json={
            "revision": task["revision"],
            "review_token": state["review_token"],
            "acknowledge_review": True,
        },
    )
    assert response.status_code == 200, response.text
    return response.json()


def manual_intake(client, task):
    state = client.get(f"/api/tasks/{task['id']}/intake").json()
    answers = {}
    for row in state["standard"]:
        answers[row["id"]] = task["requirements"].get(
            row["id"],
            "本项明确不适用：本轮只验证本地静态合成门禁，不包含该专项。",
        )
    response = client.post(
        f"/api/tasks/{task['id']}/intake/manual",
        json={
            "revision": task["revision"],
            "context_token": state["context_token"],
            "answers": answers,
            "acknowledge_review": True,
            "actor": "local_operator",
        },
    )
    assert response.status_code == 200, response.text
    return response.json()


def confirm_conflicts(client, task):
    state = client.get(f"/api/tasks/{task['id']}/conflicts").json()
    response = client.post(
        f"/api/tasks/{task['id']}/conflicts/confirm",
        json={
            "revision": task["revision"],
            "review_token": state["review_token"],
            "acknowledge_review": True,
        },
    )
    assert response.status_code == 200, response.text
    return response.json()


def confirm_requirements(client, task):
    response = client.post(
        f"/api/tasks/{task['id']}/confirm",
        json={"kind": "requirements", "revision": task["revision"]},
    )
    assert response.status_code == 200, response.text
    return response.json()


def save_manual_plan(client, task):
    response = client.post(
        f"/api/tasks/{task['id']}/plan",
        json={"revision": task["revision"], "plan": MIN_PLAN},
    )
    assert response.status_code == 200, response.text
    task = response.json()
    assert task["plan_source"] == "manual"
    assert task["plan_stale"] is False
    return task


def set_configuration(client, task, **overrides):
    configuration = {
        "dify_model_provider": "test/provider",
        "dify_model": "test-model",
        "dataset_ids": ["public-synthetic-faq"],
        "retrieval_top_k": 3,
        "conversation_memory": True,
        "memory_turns": 5,
        "resource_plan": "仅创建本地静态合成成果，不导入 Dify。",
        **overrides,
    }
    response = client.patch(
        f"/api/tasks/{task['id']}",
        json={
            "configuration": configuration,
            "expected_revision": task["revision"],
        },
    )
    assert response.status_code == 200, response.text
    return response.json()


def confirm_configuration(client, task):
    response = client.post(
        f"/api/tasks/{task['id']}/confirm",
        json={"kind": "configuration", "revision": task["revision"]},
    )
    assert response.status_code == 200, response.text
    return response.json()


def build(client, task):
    response = client.post(
        f"/api/tasks/{task['id']}/build",
        json={"revision": task["revision"]},
    )
    assert response.status_code == 200, response.text
    return response.json()


def bundle(client, task):
    return client.get(
        f"/api/tasks/{task['id']}/delivery-bundle",
        params={"revision": task["revision"]},
    )


def unpack(response):
    assert response.status_code == 200, response.text if response.status_code != 200 else ""
    assert response.headers["content-type"] == "application/zip"
    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        assert archive.testzip() is None
        files = {name: archive.read(name) for name in archive.namelist()}
    manifest = json.loads(files["manifest.json"])
    assert set(files) == set(manifest["files"]) | {"manifest.json"}
    for name, row in manifest["files"].items():
        assert len(files[name]) == row["bytes"]
        assert hashlib.sha256(files[name]).hexdigest() == row["sha256"]
    return files, manifest


def prepare_built(client):
    task = new_normal_chat(client)
    task, material_id = upload_material(client, task)
    task = save_and_decide(client, task, material_id)
    task = manual_intake(client, task)
    task = confirm_conflicts(client, task)
    task = confirm_requirements(client, task)
    task = save_manual_plan(client, task)
    task = set_configuration(client, task)
    task = confirm_configuration(client, task)
    return build(client, task), material_id


def coverage_items(task):
    return [
        {
            "id": "C_" + field,
            "requirement": text,
            "source": {"kind": "requirement", "id": field, "quote": text},
            "status": "planned",
            "evidence_ids": ["node:grounded"],
            "case_ids": [],
            "explanation": "人工声明当前计划节点映射；不是完整业务或运行通过。",
            "impact": "无",
            "cost": "无",
            "manual_work": "无",
        }
        for field, text in task["requirements"].items()
    ]


def save_confirm_coverage(client, task):
    response = client.post(
        f"/api/tasks/{task['id']}/coverage",
        json={"revision": task["revision"], "items": coverage_items(task)},
    )
    assert response.status_code == 200, response.text
    task = response.json()
    assert task["coverage_enabled"] is True
    assert task["coverage_review"]["source"] == "manual"
    state = client.get(f"/api/tasks/{task['id']}/coverage").json()
    assert state["review_token"]
    response = client.post(
        f"/api/tasks/{task['id']}/coverage/confirm",
        json={
            "revision": task["revision"],
            "review_token": state["review_token"],
            "acknowledge_review": True,
            "acknowledge_exclusions": False,
        },
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_normal_material_conflict_intake_build_and_current_bundle(client):
    assert httpx.HTTPTransport.handle_request.__name__ == "forbidden"
    assert main.call_model.__name__ == "forbidden"
    task, material_id = prepare_built(client)
    assert task["requirements"]["rules"] == RULES30
    assert task["plan_source"] == "manual"
    assert task["requirements_confirmed"] is True
    assert task["configuration_confirmed"] is True
    assert task["artifact"]["revision"] == task["revision"]
    assert task["artifact"]["verification"] == "static_only"
    before_task = copy.deepcopy(client.get(f"/api/tasks/{task['id']}").json())
    before_conflicts = client.get(f"/api/tasks/{task['id']}/conflicts").json()
    before_confirmation = copy.deepcopy(before_conflicts["record"]["confirmation"])
    assert before_confirmation["token"]
    assert before_conflicts["confirmed"] is True

    files, manifest = unpack(bundle(client, task))
    assert manifest["revision"] == task["revision"]
    assert manifest["task_id"] == task["id"]
    assert manifest["app_type"] == "advanced-chat"
    assert manifest["environment_id"] is None
    assert manifest["app_id"] is None
    assert manifest["artifact_verification"] == "static_only"
    assert manifest["platform_checked"] is False
    assert manifest["business_verified"] is False
    assert manifest["network_requested"] is False
    assert manifest["task_changed"] is False
    assert manifest["artifact_integrity_basis"] == "recorded_build_sha256"
    dsl_name = f"dify-advanced-chat-r{task['revision']}.yaml"
    assert dsl_name in files
    assert "退款期限为 30 天" in files[dsl_name].decode("utf-8")
    report_text = files[f"report-r{task['revision']}.md"].decode("utf-8")
    conflict_section = report_text.split("## 分歧与用户裁定", 1)[1]
    reported_conflicts, _ = json.JSONDecoder().raw_decode(
        conflict_section[conflict_section.index("{"):]
    )
    reported_confirmation = reported_conflicts["record"]["confirmation"]
    assert "token" not in reported_confirmation
    assert reported_confirmation["revision"] == before_confirmation["revision"]
    assert reported_confirmation["created_at"] == before_confirmation["created_at"]
    assert reported_conflicts["confirmed"] is True
    assert reported_conflicts["record"]["review"]["conflicts"] == []
    assert reported_conflicts["decisions"] == before_conflicts["decisions"]
    assert reported_conflicts["dismissals"] == before_conflicts["dismissals"]
    after_task = client.get(f"/api/tasks/{task['id']}").json()
    assert json.dumps(after_task, sort_keys=True, ensure_ascii=False) == json.dumps(
        before_task, sort_keys=True, ensure_ascii=False
    )
    after_conflicts = client.get(f"/api/tasks/{task['id']}/conflicts").json()
    assert after_conflicts["record"]["confirmation"] == before_confirmation
    assert after_conflicts["confirmed"] is True
    assert after_conflicts["revision"] == before_conflicts["revision"]


def test_coverage_confirmation_report_keeps_metadata_without_internal_token(client):
    task, _ = prepare_built(client)
    covered = save_confirm_coverage(client, task)
    assert covered["requirements_confirmed"] is True
    assert covered["configuration_confirmed"] is False
    assert covered["artifact"] is None
    coverage_state = client.get(f"/api/tasks/{covered['id']}/coverage").json()
    coverage_confirmation = copy.deepcopy(coverage_state["review"]["confirmation"])
    assert coverage_confirmation["token"]
    conflicts_state = client.get(f"/api/tasks/{covered['id']}/conflicts").json()
    conflict_confirmation = copy.deepcopy(conflicts_state["record"]["confirmation"])
    assert conflict_confirmation["token"]

    covered = confirm_configuration(client, covered)
    covered = build(client, covered)
    before_bundle_task = copy.deepcopy(client.get(f"/api/tasks/{covered['id']}").json())
    files, manifest = unpack(bundle(client, covered))
    assert manifest["revision"] == covered["revision"]
    assert manifest["artifact_verification"] == "static_only"

    report_text = files[f"report-r{covered['revision']}.md"].decode("utf-8")
    conflict_section = report_text.split("## 分歧与用户裁定", 1)[1]
    reported_conflicts, _ = json.JSONDecoder().raw_decode(
        conflict_section[conflict_section.index("{"):]
    )
    coverage_section = report_text.split("## 需求与方案覆盖", 1)[1]
    reported_coverage, _ = json.JSONDecoder().raw_decode(
        coverage_section[coverage_section.index("{"):]
    )
    assert "token" not in reported_conflicts["record"]["confirmation"]
    assert "token" not in reported_coverage["review"]["confirmation"]
    assert reported_conflicts["record"]["confirmation"]["revision"] == conflict_confirmation["revision"]
    assert reported_conflicts["record"]["confirmation"]["created_at"] == conflict_confirmation["created_at"]
    assert reported_coverage["review"]["confirmation"]["revision"] == coverage_confirmation["revision"]
    assert reported_coverage["review"]["confirmation"]["created_at"] == coverage_confirmation["created_at"]
    assert reported_coverage["review"]["confirmation"]["excluded_ids"] == coverage_confirmation["excluded_ids"]
    assert reported_coverage["confirmed"] is True
    assert reported_coverage["stale"] is False
    assert reported_coverage["review"]["source"] == "manual"
    assert reported_coverage["review"]["items"] == coverage_state["review"]["items"]

    after_task = client.get(f"/api/tasks/{covered['id']}").json()
    assert json.dumps(after_task, sort_keys=True, ensure_ascii=False) == json.dumps(
        before_bundle_task, sort_keys=True, ensure_ascii=False
    )
    after_conflicts = client.get(f"/api/tasks/{covered['id']}/conflicts").json()
    assert after_conflicts["record"]["confirmation"] == conflict_confirmation
    after_coverage = client.get(f"/api/tasks/{covered['id']}/coverage").json()
    assert after_coverage["review"]["confirmation"] == coverage_confirmation
    assert after_coverage["confirmed"] is True


def test_material_removal_and_explicit_dismiss_archives_old_row_and_requires_new_gates(client):
    baseline, material_id = prepare_built(client)
    old_revision = baseline["revision"]
    old_zip = bundle(client, baseline)
    old_files, old_manifest = unpack(old_zip)
    old_zip_hash = hashlib.sha256(old_zip.content).hexdigest()
    assert old_manifest["revision"] == old_revision

    response = client.post(
        f"/api/tasks/{baseline['id']}/conflicts",
        json={"revision": baseline["revision"], "review": conflict_review(material_id, RULES30)},
    )
    assert response.status_code == 200, response.text
    pending = response.json()
    pending_state = client.get(f"/api/tasks/{pending['id']}/conflicts").json()
    pending_revision = pending["revision"]
    pending_token = pending_state["review_token"]

    changed = client.patch(
        f"/api/tasks/{pending['id']}",
        json={"requirements": {"rules": RULES7}, "expected_revision": pending["revision"]},
    )
    assert changed.status_code == 200, changed.text
    changed = changed.json()
    removed = client.delete(
        f"/api/tasks/{changed['id']}/materials/{material_id}",
        params={"revision": changed["revision"]},
    )
    assert removed.status_code == 200, removed.text
    changed = removed.json()
    assert changed["requirements"]["rules"] == RULES7
    assert changed["requirements_confirmed"] is False
    assert changed["configuration_confirmed"] is False
    assert changed["artifact"] is None

    stale_dismiss = client.post(
        f"/api/tasks/{pending['id']}/conflicts/dismiss",
        json={
            "revision": pending_revision,
            "review_token": pending_token,
            "conflict_id": "C1",
            "reason": "旧修订撤销",
            "acknowledge_review": True,
            "acknowledge_dismissal": True,
        },
    )
    assert stale_dismiss.status_code == 409
    assert client.get(
        f"/api/tasks/{baseline['id']}/delivery-bundle",
        params={"revision": old_revision},
    ).status_code == 409
    assert client.post(
        f"/api/tasks/{changed['id']}/build",
        json={"revision": changed["revision"]},
    ).status_code == 422

    state = client.get(f"/api/tasks/{changed['id']}/conflicts").json()
    assert state["stale"] is True
    assert state["confirmed"] is False
    assert state["dismissal_candidates"] == [
        {"conflict_id": "C1", "missing_material_ids": [material_id]}
    ]
    dismissed = client.post(
        f"/api/tasks/{changed['id']}/conflicts/dismiss",
        json={
            "revision": changed["revision"],
            "review_token": state["review_token"],
            "conflict_id": "C1",
            "reason": "公开合成资料已删除，已复核其余现行来源后明确撤销该行。",
            "acknowledge_review": True,
            "acknowledge_dismissal": True,
        },
    )
    assert dismissed.status_code == 200, dismissed.text
    dismissed = dismissed.json()
    record = dismissed["conflict_dismissals"][-1]
    assert record["conflict"]["sources"][1]["id"] == material_id
    assert record["missing_material_ids"] == [material_id]
    assert record["source_revision"] == changed["revision"]
    assert record["result_revision"] == dismissed["revision"]
    assert dismissed["requirements"]["rules"] == RULES7
    assert dismissed["requirements_confirmed"] is False
    assert dismissed["configuration_confirmed"] is False
    assert dismissed["artifact"] is None
    assert client.post(
        f"/api/tasks/{dismissed['id']}/build",
        json={"revision": dismissed["revision"]},
    ).status_code == 422

    recovered = manual_intake(client, dismissed)
    recovered = confirm_conflicts(client, recovered)
    recovered = confirm_requirements(client, recovered)
    recovered = save_manual_plan(client, recovered)
    recovered = set_configuration(client, recovered)
    recovered = confirm_configuration(client, recovered)
    recovered = build(client, recovered)
    new_files, new_manifest = unpack(bundle(client, recovered))
    assert new_manifest["revision"] == recovered["revision"] > old_revision
    assert new_manifest["artifact_verification"] == "static_only"
    assert hashlib.sha256(old_zip.content).hexdigest() == old_zip_hash
    old_artifact = main.DATA_ROOT / baseline["id"] / f"artifact-r{old_revision}.yaml"
    old_dsl_name = f"dify-advanced-chat-r{old_revision}.yaml"
    assert old_artifact.read_bytes() == old_files[old_dsl_name]
    assert new_files[f"dify-advanced-chat-r{recovered['revision']}.yaml"]


def test_configuration_only_change_preserves_requirements_and_requires_new_build(client):
    baseline, _ = prepare_built(client)
    old_revision = baseline["revision"]
    assert bundle(client, baseline).status_code == 200
    changed = set_configuration(client, baseline, temperature=0.5)
    assert changed["revision"] == old_revision + 1
    assert changed["requirements_confirmed"] is True
    assert changed["configuration_confirmed"] is False
    assert changed["artifact"] is None
    assert changed["plan_stale"] is False
    assert changed["confirmations"][-1]["kind"] == "requirements"
    assert changed["confirmations"][-1]["carried_from_revision"] == old_revision
    assert client.get(
        f"/api/tasks/{baseline['id']}/delivery-bundle",
        params={"revision": old_revision},
    ).status_code == 409
    assert client.post(
        f"/api/tasks/{changed['id']}/build",
        json={"revision": changed["revision"]},
    ).status_code == 422
    rebuilt = confirm_configuration(client, changed)
    rebuilt = build(client, rebuilt)
    files, manifest = unpack(bundle(client, rebuilt))
    assert manifest["revision"] == rebuilt["revision"]
    assert manifest["artifact_verification"] == "static_only"
    assert f"dify-advanced-chat-r{rebuilt['revision']}.yaml" in files


@pytest.mark.parametrize(
    "marker",
    [
        "sk-" + "A" * 16,
        'api_key: "SYNTHETIC-SECRET-VALUE"',
        "Authorization: Bearer " + "B" * 24,
        'token: "SYNTHETIC-LOCAL-TOKEN-MARKER"',
    ],
    ids=["sk", "api_key", "bearer", "token"],
)
def test_generic_report_secret_still_rejected_without_echo(client, monkeypatch, marker):
    task, _ = prepare_built(client)
    original = main.report

    def injected(item_id):
        response = original(item_id)
        return Response(
            content=response.body + b"\n" + marker.encode("utf-8"),
            media_type=response.media_type,
        )

    monkeypatch.setattr(main, "report", injected)
    response = bundle(client, task)
    assert response.status_code == 422
    assert marker not in response.text
