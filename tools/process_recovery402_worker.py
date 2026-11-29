"""Isolated OS-process interruption worker for BACKLOG402.

Only ``tools/check_process_recovery402.py`` launches this file.  The worker
opens the synthetic SQLite directory passed on the command line, binds no
port, never starts a second real Dify/Sierra instance, and replaces every
model and HTTP dispatch point with an inert fake before serving any request.
"""
from __future__ import annotations

import argparse
import asyncio
import copy
import json
import os
import socket
import sys
import threading
import time
import traceback
import uuid
from decimal import Decimal
from pathlib import Path

REQUIREMENT_TEXT = "隔离检查：明确的合成业务规则"
APP_TYPE = "workflow"
SYNTHETIC_PROVIDER_KEY = "backlog402-synthetic-key-not-real"
SYNTHETIC_CONSOLE_TOKEN = "backlog402-synthetic-console-token-not-real"
PROJECT_ROOT = Path(__file__).resolve().parents[1]
ALLOWED_ROOT = (PROJECT_ROOT / "work" / "process-recovery402").resolve()
REQ_KEYS = ("goal", "audience", "input", "output", "rules", "knowledge", "exceptions", "tests")


def write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")
    os.replace(temporary, path)


def _norm(value):
    try:
        return os.path.normcase(str(Path(value or ".").resolve()))
    except OSError:
        return os.path.normcase(str(value))


def _is_under(value, root):
    try:
        return Path(value).resolve().is_relative_to(root)
    except OSError:
        return False


def verify_paths(work_directory, data_directory):
    """Resolve and anchor the run paths before creating or importing anything."""
    project_work = (PROJECT_ROOT / "work").resolve()
    nominal_root = PROJECT_ROOT / "work" / "process-recovery402"
    if not (ALLOWED_ROOT.is_relative_to(project_work) and nominal_root.resolve().is_relative_to(project_work)):
        raise RuntimeError("ALLOWED_ROOT escaped PROJECT_ROOT/work")
    work = Path(work_directory).resolve()
    data = Path(data_directory).resolve()
    if work.parent != ALLOWED_ROOT:
        raise RuntimeError("work directory is not directly under the BACKLOG402 root")
    try:
        uuid.UUID(work.name)
    except (ValueError, AttributeError):
        raise RuntimeError("work directory name is not a run UUID") from None
    if data != work / "data":
        raise RuntimeError("data directory is not the run directory's data child")
    if not data.is_relative_to(project_work):
        raise RuntimeError("data directory escaped PROJECT_ROOT/work")
    return work, data


def bootstrap(data_directory):
    """Set the isolated data directory and import app.main only after that."""
    resolved = Path(data_directory).resolve()
    if not resolved.is_relative_to(ALLOWED_ROOT):
        raise RuntimeError("synthetic data directory is outside the BACKLOG402 work root")
    expected_python = os.environ.get("BACKLOG402_EXPECTED_VENV_PYTHON", "")
    if expected_python and _norm(sys.executable) != _norm(expected_python):
        raise RuntimeError("child interpreter does not match the launching virtual environment")
    os.environ["FLOWCRAFT_DATA_DIR"] = str(resolved)
    backend = str((PROJECT_ROOT / "backend").resolve())
    script_directory = str(Path(__file__).resolve().parent)
    blocked = {_norm("."), _norm(script_directory), _norm(PROJECT_ROOT), _norm(PROJECT_ROOT / "tools")}
    filtered = []
    for entry in sys.path:
        if _norm(entry) in blocked:
            continue
        if _norm(entry) == _norm(backend):
            continue
        if _is_under(entry, PROJECT_ROOT):
            continue
        filtered.append(entry)
    sys.path[:] = [backend, *filtered]
    from app import main as application
    return application


def snapshot_from_store(main):
    """Safe identifiers only; never request bodies, keys, or provider payloads."""
    result = {"running_planning": [], "pending_imports": []}
    try:
        for task in main.store.list("task"):
            for operation in task.get("planning_runs", []):
                if operation.get("status") == "running":
                    result["running_planning"].append({"task_id": task["id"], "planning_run_id": operation.get("id")})
            for record in task.get("runs", []):
                if record.get("status") == "pending" and record.get("kind") == "import":
                    result["pending_imports"].append({"task_id": task["id"], "run_id": record.get("id")})
    except Exception:
        pass
    return result


def reserved_entry_from_store(main):
    try:
        for ledger in main.store.list("task_budget"):
            for entry in ledger.get("entries", []):
                if entry.get("status") == "reserved":
                    return {
                        "ledger_id": ledger.get("id"),
                        "entry_id": entry.get("id"),
                        "operation_id": entry.get("operation_id"),
                        "reserved_usd": entry.get("reserved_usd"),
                    }
    except Exception:
        pass
    return {}


def install_guards(main, mode, work_dir, state):
    import httpx

    async def fake_async_http(transport, request):
        state["async_http"] += 1
        payload = {
            "event": "async_http_dispatch_entered",
            "count": state["async_http"],
            "pid": os.getpid(),
            "ppid": os.getppid(),
            "method": getattr(request, "method", ""),
            "path": getattr(getattr(request, "url", None), "path", ""),
            "created_at": time.time(),
        }
        payload.update(snapshot_from_store(main))
        write_json(work_dir / (f"{mode}-http-dispatch.json"), payload)
        if mode == "verify":
            raise RuntimeError("BLOCKED_ASYNC_HTTP_DISPATCH")
        await asyncio.Event().wait()

    def fake_sync_http(transport, request):
        state["sync_http"] += 1
        write_json(work_dir / (f"{mode}-sync-http-dispatch.json"), {
            "event": "sync_http_dispatch_entered",
            "count": state["sync_http"],
            "pid": os.getpid(),
        })
        raise RuntimeError("BLOCKED_SYNC_HTTP_DISPATCH")

    httpx.AsyncHTTPTransport.handle_async_request = fake_async_http
    httpx.HTTPTransport.handle_request = fake_sync_http

    def blocked_create_connection(*args, **kwargs):
        state["socket_connect"] += 1
        raise RuntimeError("BLOCKED_SOCKET_CONNECT")

    socket.create_connection = blocked_create_connection


def install_model_fake(main, mode, work_dir, state):
    async def fake_call_model(*args, **kwargs):
        state["call_model"] += 1
        payload = {
            "event": "model_dispatch_entered",
            "count": state["call_model"],
            "pid": os.getpid(),
            "ppid": os.getppid(),
            "created_at": time.time(),
        }
        payload.update(reserved_entry_from_store(main))
        payload.update(snapshot_from_store(main))
        write_json(work_dir / (f"{mode}-model-dispatch.json"), payload)
        if mode == "verify":
            raise RuntimeError("BLOCKED_MODEL_DISPATCH")
        await asyncio.Event().wait()

    main.call_model = fake_call_model


def create_provider(client):
    response = client.post("/api/providers", json={
        "name": "BACKLOG402 synthetic provider",
        "provider": "custom",
        "base_url": "https://example.test/v1",
        "model": "synthetic-model",
        "api_key": SYNTHETIC_PROVIDER_KEY,
        "role": "main",
        "pricing": {"input_per_million_usd": 1, "output_per_million_usd": 1},
        "pricing_note": "synthetic rate for the isolated check; not a real bill",
    })
    if response.status_code != 201:
        raise RuntimeError(f"synthetic provider setup failed: HTTP {response.status_code}")
    return response.json()


def create_environment(client):
    response = client.post("/api/environments", json={
        "name": "BACKLOG402 synthetic Dify",
        "base_url": "https://dify.example",
        "version": "1.17.1",
        "console_token": SYNTHETIC_CONSOLE_TOKEN,
    })
    if response.status_code != 201:
        raise RuntimeError(f"synthetic environment setup failed: HTTP {response.status_code}")
    return response.json()


def create_task(client, main, env_id=None):
    response = client.post("/api/tasks", json={
        "name": "BACKLOG402 synthetic task",
        "app_type": APP_TYPE,
        "environment_id": env_id,
    })
    if response.status_code != 201:
        raise RuntimeError(f"synthetic task setup failed: HTTP {response.status_code}")
    task = response.json()
    # Mirror the established synthetic fixture: legacy intake/plan-review gates
    # are not the subject of this OS-process interruption check.
    task["intake_required"] = False
    task.pop("plan_review_required", None)
    main.store.put("task", task["id"], task)
    return task


def approve_task(client, main, env_id=None, provider_id=None):
    task = create_task(client, main, env_id=env_id)
    task_id = task["id"]
    requirements = {key: REQUIREMENT_TEXT for key in REQ_KEYS}
    response = client.patch(f"/api/tasks/{task_id}", json={"requirements": requirements})
    if response.status_code != 200:
        raise RuntimeError(f"synthetic requirements setup failed: HTTP {response.status_code}")
    task = response.json()
    response = client.post(f"/api/tasks/{task_id}/confirm", json={"kind": "requirements", "revision": task["revision"]})
    if response.status_code != 200:
        raise RuntimeError(f"synthetic requirements confirmation failed: HTTP {response.status_code}")
    configuration = {"dify_model_provider": "synthetic/provider", "dify_model": "synthetic-model"}
    if provider_id is not None:
        configuration["assistant_provider_id"] = provider_id
    response = client.patch(f"/api/tasks/{task_id}", json={"configuration": configuration})
    if response.status_code != 200:
        raise RuntimeError(f"synthetic configuration setup failed: HTTP {response.status_code}")
    task = response.json()
    response = client.post(f"/api/tasks/{task_id}/confirm", json={"kind": "configuration", "revision": task["revision"]})
    if response.status_code != 200:
        raise RuntimeError(f"synthetic configuration confirmation failed: HTTP {response.status_code}")
    return response.json()


def run_hold(main, work_dir, state):
    from fastapi.testclient import TestClient

    install_guards(main, "hold", work_dir, state)
    install_model_fake(main, "hold", work_dir, state)
    with TestClient(main.app) as client:
        provider = create_provider(client)
        environment = create_environment(client)
        model_task = approve_task(client, main, provider_id=provider["id"])
        external_task = approve_task(client, main, env_id=environment["id"])
        built = client.post(f"/api/tasks/{external_task['id']}/build", json={"revision": external_task["revision"]})
        if built.status_code != 200:
            raise RuntimeError(f"synthetic build setup failed: HTTP {built.status_code}")
        external_task = built.json()
        context = {
            "pid": os.getpid(),
            "ppid": os.getppid(),
            "python": sys.executable,
            "prefix": sys.prefix,
            "data_dir": os.environ.get("FLOWCRAFT_DATA_DIR"),
            "provider_id": provider["id"],
            "environment_id": environment["id"],
            "model_task": {
                "id": model_task["id"],
                "revision": model_task["revision"],
                "name": model_task["name"],
                "requirements": model_task["requirements"],
            },
            "external_task": {
                "id": external_task["id"],
                "revision": external_task["revision"],
                "name": external_task["name"],
                "requirements": external_task["requirements"],
                "kind": "import",
                "environment_id": environment["id"],
            },
        }
        write_json(work_dir / "hold-context.json", context)
        results = {}

        def dispatch_model():
            try:
                response = client.post(f"/api/tasks/{model_task['id']}/plan/generate", json={"revision": model_task["revision"]})
                results["model"] = response.status_code
            except BaseException as exc:
                results["model"] = "exception:" + type(exc).__name__

        def dispatch_external():
            try:
                response = client.post(f"/api/tasks/{external_task['id']}/import", json={"revision": external_task["revision"]})
                results["external"] = response.status_code
            except BaseException as exc:
                results["external"] = "exception:" + type(exc).__name__

        threads = [
            threading.Thread(target=dispatch_model, name="model-request", daemon=True),
            threading.Thread(target=dispatch_external, name="external-request", daemon=True),
        ]
        for thread in threads:
            thread.start()
        deadline = time.monotonic() + 25
        while time.monotonic() < deadline:
            if results:
                write_json(work_dir / "hold-error.json", {"reason": "a request returned instead of blocking", "results": results, "counts": dict(state)})
                raise SystemExit(4)
            if (work_dir / "hold-model-dispatch.json").exists() and (work_dir / "hold-http-dispatch.json").exists():
                break
            time.sleep(0.1)
        else:
            write_json(work_dir / "hold-error.json", {"reason": "dispatch checkpoint timeout", "counts": dict(state)})
            raise SystemExit(5)
        if state["call_model"] != 1 or state["async_http"] != 1 or state["sync_http"] != 0:
            write_json(work_dir / "hold-error.json", {"reason": "unexpected dispatch counts", "counts": dict(state)})
            raise SystemExit(6)
        write_json(work_dir / "hold-ready.json", {
            "pid": os.getpid(),
            "ppid": os.getppid(),
            "call_model": state["call_model"],
            "async_http": state["async_http"],
            "sync_http": state["sync_http"],
            "model_task_id": model_task["id"],
            "external_task_id": external_task["id"],
        })
        while True:
            time.sleep(0.5)


def _find(items, key, value):
    return [item for item in items or [] if item.get(key) == value]


def _stable_model(task):
    return {
        "status": task.get("status"),
        "revision": task.get("revision"),
        "requirements": task.get("requirements"),
        "configuration": task.get("configuration"),
        "planning": [
            (operation.get("id"), operation.get("status"), operation.get("stop_reason"),
             [(attempt.get("number"), attempt.get("status"), attempt.get("reserved_cost_usd")) for attempt in operation.get("attempts") or []])
            for operation in task.get("planning_runs") or []
        ],
    }


def _stable_external(task):
    return {
        "status": task.get("status"),
        "revision": task.get("revision"),
        "requirements": task.get("requirements"),
        "configuration": task.get("configuration"),
        "runs": [
            (record.get("id"), record.get("status"), record.get("kind"), record.get("revision"),
             record.get("created_at"), record.get("environment_id"))
            for record in task.get("runs") or []
        ],
    }


def _stable_ledger(ledger):
    ledger = ledger or {}
    return {
        "policy_revision": ledger.get("policy_revision"),
        "limit_usd": ledger.get("limit_usd"),
        "entries": [
            (entry.get("id"), entry.get("status"), entry.get("reserved_usd"), entry.get("charged_usd"),
             entry.get("operation_id"), entry.get("revision"))
            for entry in ledger.get("entries") or []
        ],
    }


def run_verify(main, work_dir, context, checkpoints, state):
    from fastapi.testclient import TestClient

    install_guards(main, "verify", work_dir, state)
    install_model_fake(main, "verify", work_dir, state)
    checks = []

    def record(name, ok, detail=None):
        checks.append({"name": name, "ok": bool(ok), "detail": detail})

    model_id = context["model_task"]["id"]
    external_id = context["external_task"]["id"]
    with TestClient(main.app) as client:
        model_api = client.get(f"/api/tasks/{model_id}").json()
        external_api = client.get(f"/api/tasks/{external_id}").json()
        model_task = main.store.get("task", model_id)
        external_task = main.store.get("task", external_id)
        ledger = main.store.get("task_budget", model_id)
        external_ledger = main.store.get("task_budget", external_id) or {}
        retry = client.post(f"/api/tasks/{external_id}/import", json={"revision": external_api["revision"]})
        record("external_retry_rejected_409", retry.status_code == 409, retry.status_code)
        external_after_retry = main.store.get("task", external_id)
        ledger_after_retry = main.store.get("task_budget", model_id)

    record("first_startup_model_api_readable", model_api.get("id") == model_id)
    record("first_startup_external_api_readable", external_api.get("id") == external_id)
    record("model_task_paused", model_task.get("status") == "paused", model_task.get("status"))
    operations = _find(model_task.get("planning_runs"), "id", checkpoints["model_planning_run_id"])
    record("model_planning_run_present", len(operations) == 1, len(operations))
    operation = operations[0] if operations else {}
    record("model_planning_interrupted", operation.get("status") == "interrupted", operation.get("status"))
    record("model_planning_server_restart", operation.get("stop_reason") == "server_restart", operation.get("stop_reason"))
    attempts = operation.get("attempts") or []
    record("model_attempt_not_pending", all(attempt.get("status") != "pending" for attempt in attempts))
    record("model_attempt_usage_unknown", any(attempt.get("status") == "unknown_usage" for attempt in attempts))
    entries = (ledger or {}).get("entries") or []
    record("model_ledger_entry_count", len(entries) == checkpoints["model_entry_count"], len(entries))
    entry_matches = _find(entries, "id", checkpoints["model_budget_entry_id"])
    record("model_reserved_entry_present", len(entry_matches) == 1, len(entry_matches))
    entry = entry_matches[0] if entry_matches else {}
    snapshot = checkpoints["model_entry_snapshot"]
    record("model_entry_unknown", entry.get("status") == "unknown", entry.get("status"))
    record("model_entry_not_settled_zero", entry.get("status") != "settled" and entry.get("charged_usd") is None, entry.get("charged_usd"))
    record("model_reserved_amount_preserved", entry.get("reserved_usd") == snapshot.get("reserved_usd"), entry.get("reserved_usd"))
    record("model_entry_identity_preserved", all(entry.get(field) == snapshot.get(field) for field in (
        "id", "operation_id", "revision", "provider_id", "pricing", "policy_revision")), None)
    try:
        reserved_positive = Decimal(str(entry.get("reserved_usd"))) > 0
    except Exception:
        reserved_positive = False
    record("model_reserved_positive", reserved_positive)
    record("model_business_preserved", model_task.get("requirements") == context["model_task"]["requirements"]
           and model_task.get("revision") == context["model_task"]["revision"], None)
    record("model_no_new_planning_runs", len(model_task.get("planning_runs") or []) == checkpoints["model_planning_run_count"],
           len(model_task.get("planning_runs") or []))
    record("model_no_runs_created", not (model_task.get("runs") or []), len(model_task.get("runs") or []))

    record("external_task_error", external_task.get("status") == "error", external_task.get("status"))
    runs = external_task.get("runs") or []
    record("external_run_count", len(runs) == checkpoints["external_run_count"], len(runs))
    run_matches = _find(runs, "id", checkpoints["external_run_id"])
    record("external_run_present", len(run_matches) == 1, len(run_matches))
    run = run_matches[0] if run_matches else {}
    run_snapshot = checkpoints["external_run_snapshot"]
    record("external_run_unknown", run.get("status") == "unknown", run.get("status"))
    record("external_run_identity_preserved", all(run.get(field) == run_snapshot.get(field) for field in (
        "id", "kind", "revision", "environment_id", "app_type", "app_id", "environment_binding", "created_at")), None)
    record("external_business_preserved", external_task.get("requirements") == context["external_task"]["requirements"]
           and external_task.get("revision") == context["external_task"]["revision"]
           and external_task.get("name") == context["external_task"]["name"], None)
    record("retry_created_no_runs", len(external_after_retry.get("runs") or []) == checkpoints["external_run_count"],
           len(external_after_retry.get("runs") or []))
    record("retry_created_no_model_budget_entries", len((ledger_after_retry or {}).get("entries") or []) == checkpoints["model_entry_count"],
           len((ledger_after_retry or {}).get("entries") or []))
    record("retry_created_no_external_budget_entries", not (external_ledger.get("entries") or []),
           len(external_ledger.get("entries") or []))

    first_model = copy.deepcopy(model_task)
    first_external = copy.deepcopy(external_task)
    first_ledger = copy.deepcopy(ledger)
    with TestClient(main.app) as client:
        again_read = client.get(f"/api/tasks/{model_id}")
        model_again = main.store.get("task", model_id)
        external_again = main.store.get("task", external_id)
        ledger_again = main.store.get("task_budget", model_id)
    record("second_startup_api_readable", again_read.status_code == 200, again_read.status_code)
    record("second_startup_model_unchanged", _stable_model(first_model) == _stable_model(model_again))
    record("second_startup_external_unchanged", _stable_external(first_external) == _stable_external(external_again))
    record("second_startup_ledger_unchanged", _stable_ledger(first_ledger) == _stable_ledger(ledger_again))
    record("second_startup_no_model_dispatch", model_again.get("status") == "paused")
    record("second_startup_no_external_dispatch", external_again.get("status") == "error")

    record("no_model_dispatch_during_verify", state["call_model"] == 0, state["call_model"])
    record("no_async_http_dispatch_during_verify", state["async_http"] == 0, state["async_http"])
    record("no_sync_http_dispatch_during_verify", state["sync_http"] == 0, state["sync_http"])
    record("no_socket_connect_during_verify", state["socket_connect"] == 0, state["socket_connect"])

    result = {
        "mode": "verify",
        "pid": os.getpid(),
        "ppid": os.getppid(),
        "passed": all(item["ok"] for item in checks),
        "checks": checks,
        "counts": dict(state),
        "model_task_id": model_id,
        "external_task_id": external_id,
        "model_planning_status": operation.get("status"),
        "model_entry_status": entry.get("status"),
        "model_task_status": model_task.get("status"),
        "external_run_status": run.get("status"),
        "external_task_status": external_task.get("status"),
    }
    write_json(work_dir / "verify-result.json", result)
    return 0 if result["passed"] else 2


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=("hold", "verify"), required=True)
    parser.add_argument("--work-dir", required=True)
    parser.add_argument("--data-dir", required=True)
    parser.add_argument("--hold-context")
    parser.add_argument("--checkpoints")
    args = parser.parse_args(argv)
    try:
        work_dir, data_dir = verify_paths(args.work_dir, args.data_dir)
    except RuntimeError as exc:
        print(str(exc), file=sys.stderr)
        return 3
    state = {"call_model": 0, "async_http": 0, "sync_http": 0, "socket_connect": 0}
    try:
        application = bootstrap(str(data_dir))
        if args.mode == "hold":
            run_hold(application, work_dir, state)
            return 0
        context = json.loads(Path(args.hold_context).read_text(encoding="utf-8"))
        checkpoints = json.loads(Path(args.checkpoints).read_text(encoding="utf-8"))
        return run_verify(application, work_dir, context, checkpoints, state)
    except SystemExit:
        raise
    except BaseException:
        message = traceback.format_exc(limit=4)
        for secret in (SYNTHETIC_PROVIDER_KEY, SYNTHETIC_CONSOLE_TOKEN):
            message = message.replace(secret, "[synthetic-redacted]")
        write_json(work_dir / f"worker-error-{args.mode}.json", {
            "mode": args.mode,
            "error_type": "worker_exception",
            "message": message[:4000],
            "counts": dict(state),
        })
        return 70


if __name__ == "__main__":
    sys.exit(main())
