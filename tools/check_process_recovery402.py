"""Host-side real OS-process recovery check for BACKLOG402.

Run from the project virtual environment::

    E:/workSpace/dify-agent/.venv/Scripts/python.exe tools/check_process_recovery402.py

The check creates one synthetic SQLite directory under
``work/process-recovery402/<uuid>``, starts a child process that really enters
the normal plan/generate and import API paths and then blocks inside inert model
and HTTP fakes, waits for the durable checkpoints, force-terminates only that
child, and starts a second child against the same SQLite to verify restart
recovery and idempotence.  It never reads production data, never talks to a real
provider or Dify instance, and never touches any process it did not create.
"""
from __future__ import annotations

import json
import os
import sqlite3
import subprocess
import sys
import time
import uuid
from decimal import Decimal
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
WORK_ROOT = (PROJECT_ROOT / "work" / "process-recovery402").resolve()
WORKER = PROJECT_ROOT / "tools" / "process_recovery402_worker.py"
REQUIREMENT_TEXT = "隔离检查：明确的合成业务规则"
REQ_KEYS = ("goal", "audience", "input", "output", "rules", "knowledge", "exceptions", "tests")
CHECKPOINT_TIMEOUT = 30.0
OVERALL_TIMEOUT = 120.0


class Failure(RuntimeError):
    pass


def now_iso():
    return time.strftime("%Y-%m-%dT%H:%M:%S%z")


def write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")
    os.replace(temporary, path)


def read_objects(db_path):
    """Read task/budget objects without mutating the synthetic database."""
    db_path = Path(db_path)
    if not db_path.is_file():
        raise FileNotFoundError(f"synthetic database missing: {db_path}")
    uri = db_path.resolve().as_uri() + "?mode=ro"
    connection = None
    mode = None
    try:
        connection = sqlite3.connect(uri, uri=True, timeout=10)
        connection.execute("SELECT 1 FROM objects LIMIT 1")
        mode = "sqlite_uri_ro"
    except sqlite3.Error:
        if connection is not None:
            connection.close()
        connection = sqlite3.connect(db_path.resolve().as_uri() + "?mode=rw", uri=True, timeout=10)
        connection.execute("PRAGMA query_only=ON")
        mode = "sqlite_query_only"
    try:
        rows = connection.execute("SELECT kind, id, value FROM objects").fetchall()
    finally:
        connection.close()
    tasks = {}
    ledgers = {}
    for kind, identifier, value in rows:
        parsed = json.loads(value)
        if kind == "task":
            tasks[identifier] = parsed
        elif kind == "task_budget":
            ledgers[identifier] = parsed
    return tasks, ledgers, mode


def terminate_owned(proc):
    if proc is None or proc.poll() is not None:
        return "already_exited"
    proc.terminate()
    try:
        proc.wait(timeout=10)
        return "terminate"
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait(timeout=10)
        return "kill"


def _windows_api():
    import ctypes
    from ctypes import wintypes
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    kernel32.WaitForSingleObject.restype = wintypes.DWORD
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.CloseHandle.restype = wintypes.BOOL
    kernel32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    kernel32.GetExitCodeProcess.restype = wintypes.BOOL
    return ctypes, kernel32


SYNCHRONIZE = 0x00100000
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
WAIT_OBJECT_0 = 0
WAIT_TIMEOUT = 258
ERROR_INVALID_PARAMETER = 87


def open_process_handle(pid):
    ctypes, kernel32 = _windows_api()
    handle = kernel32.OpenProcess(SYNCHRONIZE | PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
    if not handle:
        raise RuntimeError(f"OpenProcess failed for the controlled worker (WinError {ctypes.get_last_error()})")
    return handle


def wait_handle_exit(handle, timeout_seconds):
    ctypes, kernel32 = _windows_api()
    status = kernel32.WaitForSingleObject(handle, int(timeout_seconds * 1000))
    if status == WAIT_OBJECT_0:
        return True
    if status == WAIT_TIMEOUT:
        return False
    raise RuntimeError(f"WaitForSingleObject failed (status {status}, WinError {ctypes.get_last_error()})")


def close_process_handle(handle):
    _, kernel32 = _windows_api()
    kernel32.CloseHandle(handle)


def process_exit_code(handle):
    ctypes, kernel32 = _windows_api()
    code = ctypes.c_ulong()
    if not kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
        raise RuntimeError(f"GetExitCodeProcess failed (WinError {ctypes.get_last_error()})")
    return int(code.value)


def process_exited(pid):
    """True only when the PID is proven gone; query errors are failures."""
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return False
    if os.name == "nt":
        ctypes, kernel32 = _windows_api()
        handle = kernel32.OpenProcess(SYNCHRONIZE | PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if not handle:
            error = ctypes.get_last_error()
            if error == ERROR_INVALID_PARAMETER:
                return True
            raise RuntimeError(f"OpenProcess failed while checking the controlled worker (WinError {error})")
        try:
            return wait_handle_exit(handle, 0)
        finally:
            close_process_handle(handle)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return True
    except PermissionError as exc:
        raise RuntimeError("cannot query the controlled worker process") from exc
    return False


def wait_process_exit(pid, timeout=10.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if process_exited(pid):
            return True
        time.sleep(0.1)
    return process_exited(pid)


def short_child_reason(work_dir, names):
    """Safe failure reason only; never child stdout/stderr bodies."""
    for name in names:
        path = Path(work_dir) / name
        if not path.is_file():
            continue
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        reason = value.get("reason") or value.get("error_type")
        if reason:
            return str(reason)[:300]
    return None


def main():
    started = time.monotonic()
    run_id = str(uuid.uuid4())
    project_work = (PROJECT_ROOT / "work").resolve()
    nominal_root = PROJECT_ROOT / "work" / "process-recovery402"
    if not (WORK_ROOT.is_relative_to(project_work) and nominal_root.resolve().is_relative_to(project_work)):
        print(json.dumps({"passed": False, "failure": "WORK_ROOT escaped PROJECT_ROOT/work"}, ensure_ascii=False))
        return 2
    work_dir = (WORK_ROOT / run_id).resolve()
    if work_dir.parent != WORK_ROOT or work_dir.name != run_id:
        print(json.dumps({"passed": False, "failure": "work directory is not the unique run directory"}, ensure_ascii=False))
        return 2
    if not work_dir.is_relative_to(project_work):
        print(json.dumps({"passed": False, "failure": "work directory escaped PROJECT_ROOT/work"}, ensure_ascii=False))
        return 2
    work_dir.mkdir(parents=True, exist_ok=False)
    data_dir = work_dir / "data"
    data_dir.mkdir()
    db_path = data_dir / "flowcraft.sqlite3"
    report = {
        "check": "BACKLOG402 real OS process interruption and restart recovery",
        "run_id": run_id,
        "started_at": now_iso(),
        "python": sys.executable,
        "inputs": {
            "repo_root": str(PROJECT_ROOT),
            "worker_script": str(WORKER),
            "work_dir": str(work_dir),
            "data_dir": str(data_dir),
        },
        "path_anchors": {
            "project_work": str(project_work),
            "work_root": str(WORK_ROOT),
            "work_root_inside_project_work": WORK_ROOT.is_relative_to(project_work),
            "work_dir": str(work_dir),
            "work_dir_parent_is_work_root": work_dir.parent == WORK_ROOT,
            "run_id_matches_directory": work_dir.name == run_id,
            "data_dir": str(data_dir),
            "data_dir_is_run_dir_child": data_dir.resolve() == (work_dir / "data").resolve(),
        },
        "fixture_scope": {
            "legacy_setup": "Synthetic tasks mirror backend/tests/test_api.py approved(): intake_required=False and plan_review_required removed through the in-process Store so recovery behavior is isolated.",
            "not_new_user_admission": True,
            "scope": "Only OS interruption and restart-recovery facts are claimed; this is not complete new-user intake or plan-review acceptance.",
        },
        "isolation": {
            "production_data_read": False,
            "production_key_decrypted": False,
            "real_model_http_requests": 0,
            "real_dify_http_requests": 0,
            "production_processes_signalled": 0,
            "only_owned_children_terminated": True,
        },
        "checks": [],
        "passed": False,
    }
    hold_proc = None
    verify_proc = None
    hold_handles = None
    verify_handles = None
    hold_worker_handle = None

    def check(name, ok, detail=None):
        report["checks"].append({"name": name, "ok": bool(ok), "detail": detail})
        if not ok:
            raise Failure(name)

    def spawn(mode, extra=()):
        arguments = [
            sys.executable, str(WORKER),
            "--mode", mode,
            "--work-dir", str(work_dir),
            "--data-dir", str(data_dir),
            *extra,
        ]
        stdout_path = work_dir / f"{mode}-child.stdout.log"
        stderr_path = work_dir / f"{mode}-child.stderr.log"
        stdout_handle = stdout_path.open("wb")
        stderr_handle = stderr_path.open("wb")
        environment = os.environ.copy()
        environment["FLOWCRAFT_DATA_DIR"] = str(data_dir)
        environment["PYTHONIOENCODING"] = "utf-8"
        environment["PYTHONDONTWRITEBYTECODE"] = "1"
        environment["BACKLOG402_EXPECTED_VENV_PYTHON"] = sys.executable
        options = {}
        if os.name == "nt":
            options["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        process = subprocess.Popen(
            arguments,
            cwd=str(PROJECT_ROOT),
            stdin=subprocess.DEVNULL,
            stdout=stdout_handle,
            stderr=stderr_handle,
            env=environment,
            **options,
        )
        return process, (stdout_handle, stderr_handle)

    try:
        python_directory = Path(sys.executable).resolve().parent
        report["python_is_isolated_venv"] = (
            (python_directory / "pyvenv.cfg").exists()
            or (python_directory.parent / "pyvenv.cfg").exists()
        )
        check("host_python_is_current_virtualenv", report["python_is_isolated_venv"], sys.executable)
        check("worker_script_present", WORKER.is_file())
        check("worker_script_new_dir_inside_work_root", work_dir.is_relative_to(WORK_ROOT))

        # ---- First child: real API requests block inside inert dispatchers ----
        hold_started = time.monotonic()
        hold_proc, hold_handles = spawn("hold")
        report["hold_child_pid"] = hold_proc.pid
        check("hold_child_is_distinct_process", hold_proc.pid != os.getpid(), hold_proc.pid)
        context_path = work_dir / "hold-context.json"
        model_marker_path = work_dir / "hold-model-dispatch.json"
        http_marker_path = work_dir / "hold-http-dispatch.json"
        checkpoint_deadline = min(started + OVERALL_TIMEOUT, hold_started + CHECKPOINT_TIMEOUT)
        while True:
            if context_path.exists() and model_marker_path.exists() and http_marker_path.exists():
                break
            if hold_proc.poll() is not None:
                reason = short_child_reason(work_dir, ("hold-error.json", "worker-error-hold.json"))
                raise Failure("hold child exited before both durable dispatch checkpoints"
                              + (f": {reason}" if reason else ""))
            if time.monotonic() > checkpoint_deadline:
                reason = short_child_reason(work_dir, ("hold-error.json", "worker-error-hold.json"))
                raise Failure("both durable dispatch checkpoints were not reached within 30 seconds"
                              + (f": {reason}" if reason else ""))
            time.sleep(0.1)
        context = json.loads(context_path.read_text(encoding="utf-8"))
        model_marker = json.loads(model_marker_path.read_text(encoding="utf-8"))
        http_marker = json.loads(http_marker_path.read_text(encoding="utf-8"))
        launcher_pid = hold_proc.pid
        worker_pid = context.get("pid")
        worker_ppid = context.get("ppid")
        same_process = worker_pid == launcher_pid
        redirector_child = worker_ppid == launcher_pid
        report["hold_launcher_pid"] = launcher_pid
        report["hold_actual_worker_pid"] = worker_pid
        report["hold_actual_worker_ppid"] = worker_ppid
        check("hold_worker_identity_is_controlled", bool(worker_pid) and (same_process or redirector_child),
              {"launcher_pid": launcher_pid, "worker_pid": worker_pid, "worker_ppid": worker_ppid})
        check("hold_worker_is_not_parent", worker_pid != os.getpid())
        check("markers_and_context_same_worker",
              model_marker.get("pid") == worker_pid and http_marker.get("pid") == worker_pid
              and model_marker.get("ppid") == worker_ppid and http_marker.get("ppid") == worker_ppid,
              {"context_pid": worker_pid, "context_ppid": worker_ppid,
               "model_pid": model_marker.get("pid"), "model_ppid": model_marker.get("ppid"),
               "http_pid": http_marker.get("pid"), "http_ppid": http_marker.get("ppid")})
        if same_process:
            check("direct_worker_is_launcher", worker_pid == launcher_pid)
        else:
            check("redirector_markers_parent_is_launcher",
                  worker_ppid == launcher_pid and model_marker.get("ppid") == launcher_pid
                  and http_marker.get("ppid") == launcher_pid,
                  {"launcher_pid": launcher_pid, "worker_ppid": worker_ppid})
        check("hold_worker_python_matches_launching_venv",
              os.path.normcase(str(Path(context.get("python") or "").resolve()))
              == os.path.normcase(str(Path(sys.executable).resolve())),
              {"context_python": context.get("python"), "parent_python": sys.executable})
        check("hold_worker_data_dir_matches_launch_argument",
              os.path.normcase(str(Path(context.get("data_dir") or "").resolve()))
              == os.path.normcase(str(data_dir.resolve())),
              {"context_data_dir": context.get("data_dir"), "launch_data_dir": str(data_dir)})
        check("model_dispatch_count_is_one", model_marker.get("count") == 1, model_marker.get("count"))
        check("http_dispatch_count_is_one", http_marker.get("count") == 1, http_marker.get("count"))
        check("launcher_alive_at_checkpoint", hold_proc.poll() is None)
        report["markers"] = {
            "model_dispatch": {
                "event": model_marker.get("event"),
                "count": model_marker.get("count"),
                "pid": model_marker.get("pid"),
                "ppid": model_marker.get("ppid"),
                "entry_id": model_marker.get("entry_id"),
                "operation_id": model_marker.get("operation_id"),
                "reserved_usd": model_marker.get("reserved_usd"),
            },
            "http_dispatch": {
                "event": http_marker.get("event"),
                "count": http_marker.get("count"),
                "pid": http_marker.get("pid"),
                "ppid": http_marker.get("ppid"),
                "method": http_marker.get("method"),
                "path": http_marker.get("path"),
            },
        }

        # ---- Independent read-only check of the persisted checkpoints ----
        tasks, ledgers, read_mode = read_objects(db_path)
        report["checkpoint_read_mode"] = read_mode
        check("synthetic_database_only_two_tasks", len(tasks) == 2, len(tasks))
        model_id = context["model_task"]["id"]
        external_id = context["external_task"]["id"]
        model_task = tasks.get(model_id)
        external_task = tasks.get(external_id)
        check("model_task_persisted", model_task is not None)
        check("external_task_persisted", external_task is not None)
        expected_requirements = {key: REQUIREMENT_TEXT for key in REQ_KEYS}
        check("model_task_planning_status", model_task.get("status") == "planning", model_task.get("status"))
        check("model_requirements_saved", model_task.get("requirements") == expected_requirements)
        running_operations = [operation for operation in model_task.get("planning_runs", []) if operation.get("status") == "running"]
        check("model_planning_operation_running", len(running_operations) == 1, len(running_operations))
        operation = running_operations[0]
        check("model_planning_attempt_pending", any(attempt.get("status") == "pending" for attempt in operation.get("attempts", [])))
        ledger = ledgers.get(model_id) or {}
        reserved_entries = [entry for entry in ledger.get("entries", []) if entry.get("status") == "reserved"]
        check("model_budget_reserved", len(reserved_entries) == 1, len(reserved_entries))
        entry = reserved_entries[0]
        try:
            reserved_positive = Decimal(str(entry.get("reserved_usd"))) > 0
        except Exception:
            reserved_positive = False
        check("model_reserved_amount_positive", reserved_positive, entry.get("reserved_usd"))
        check("model_reserved_links_to_running_operation", entry.get("operation_id") == operation.get("id"))
        check("model_marker_matches_persisted_reservation",
              model_marker.get("entry_id") == entry.get("id") and model_marker.get("operation_id") == operation.get("id"),
              {"marker_entry_id": model_marker.get("entry_id"), "persisted_entry_id": entry.get("id")})
        check("external_task_importing_status", external_task.get("status") == "importing", external_task.get("status"))
        check("external_name_preserved", external_task.get("name") == context["external_task"]["name"])
        check("external_requirements_saved", external_task.get("requirements") == expected_requirements)
        pending_runs = [record for record in external_task.get("runs", [])
                        if record.get("status") == "pending" and record.get("kind") == "import"]
        check("external_run_pending", len(pending_runs) == 1, len(pending_runs))
        run = pending_runs[0]
        check("external_run_revision_persisted", run.get("revision") == context["external_task"]["revision"])
        check("external_run_identity_persisted", bool(run.get("id")) and bool(run.get("created_at")) and run.get("environment_id") == context["environment_id"])
        marker_pending_ids = {item.get("run_id") for item in http_marker.get("pending_imports") or []}
        check("http_marker_matches_persisted_pending_run", run.get("id") in marker_pending_ids,
              {"marker_pending_ids": sorted(marker_pending_ids), "persisted_run_id": run.get("id")})

        checkpoints = {
            "model_task_id": model_id,
            "model_revision": context["model_task"]["revision"],
            "model_planning_run_id": operation["id"],
            "model_planning_run_count": len(model_task.get("planning_runs", [])),
            "model_budget_entry_id": entry["id"],
            "model_entry_count": len(ledger.get("entries", [])),
            "model_entry_snapshot": {field: entry.get(field) for field in (
                "id", "operation_id", "revision", "provider_id", "pricing", "policy_revision", "reserved_usd", "status")},
            "external_task_id": external_id,
            "external_revision": context["external_task"]["revision"],
            "external_run_id": run["id"],
            "external_run_count": len(external_task.get("runs", [])),
            "external_run_snapshot": {field: run.get(field) for field in (
                "id", "kind", "revision", "environment_id", "app_type", "app_id", "environment_binding", "created_at")},
        }
        write_json(work_dir / "checkpoint-ids.json", checkpoints)
        report["input_files"] = {
            "hold_context": str(context_path),
            "dispatch_markers": [str(model_marker_path), str(http_marker_path)],
            "checkpoint_ids": str(work_dir / "checkpoint-ids.json"),
        }
        report["checkpoint"] = {
            "model_task_id": model_id,
            "model_planning_status": operation.get("status"),
            "model_entry_status": entry.get("status"),
            "model_reserved_usd": entry.get("reserved_usd"),
            "external_task_id": external_id,
            "external_task_status": external_task.get("status"),
            "external_run_status": run.get("status"),
        }

        # ---- Hold a synchronize handle to the controlled worker, then terminate
        #      only the launcher process owned by our Popen handle ----
        if os.name == "nt":
            hold_worker_handle = open_process_handle(worker_pid)
        report["worker_handle_held_before_termination"] = hold_worker_handle is not None
        if hold_worker_handle is not None:
            worker_alive_before = not wait_handle_exit(hold_worker_handle, 0)
        else:
            worker_alive_before = not process_exited(worker_pid)
        check("controlled_worker_alive_before_termination", worker_alive_before)
        report["hold_termination"] = terminate_owned(hold_proc)
        hold_code = hold_proc.returncode
        report["hold_exit_code"] = hold_code
        check("hold_child_terminated_by_parent", report["hold_termination"] in {"terminate", "kill"},
              report["hold_termination"])
        check("hold_child_exit_is_forced_nonzero", hold_code is not None and hold_code != 0, hold_code)
        if hold_worker_handle is not None:
            try:
                worker_exited = wait_handle_exit(hold_worker_handle, 10.0)
                if worker_exited:
                    report["hold_actual_worker_exit_code"] = process_exit_code(hold_worker_handle)
            finally:
                close_process_handle(hold_worker_handle)
                hold_worker_handle = None
        else:
            worker_exited = wait_process_exit(worker_pid, 10.0)
            if worker_exited:
                report["hold_actual_worker_exit_code"] = hold_proc.returncode
        report["hold_actual_worker_exited"] = worker_exited
        check("controlled_worker_process_exited", worker_exited)
        report["hold_stdout_file"] = str(work_dir / "hold-child.stdout.log")
        report["hold_stderr_file"] = str(work_dir / "hold-child.stderr.log")

        # ---- Second, brand-new child: real lifespan recovery on same SQLite ----
        verify_proc, verify_handles = spawn("verify", (
            "--hold-context", str(context_path),
            "--checkpoints", str(work_dir / "checkpoint-ids.json"),
        ))
        report["verify_child_pid"] = verify_proc.pid
        check("verify_child_is_new_process", verify_proc.pid != hold_proc.pid,
              {"hold": hold_proc.pid, "verify": verify_proc.pid})
        remaining = started + OVERALL_TIMEOUT - time.monotonic()
        check("overall_time_budget_remaining", remaining > 1, round(remaining, 3))
        try:
            verify_code = verify_proc.wait(timeout=remaining)
        except subprocess.TimeoutExpired:
            terminate_owned(verify_proc)
            raise Failure("verify child exceeded the 120 second overall host limit")
        report["verify_exit_code"] = verify_code
        result_path = work_dir / "verify-result.json"
        check("verify_result_written", result_path.exists())
        verify_result = json.loads(result_path.read_text(encoding="utf-8"))
        counts = verify_result.get("counts") or {}
        verify_worker_pid = verify_result.get("pid")
        verify_worker_ppid = verify_result.get("ppid")
        report["verify_launcher_pid"] = verify_proc.pid
        report["verify_actual_worker_pid"] = verify_worker_pid
        report["verify_actual_worker_ppid"] = verify_worker_ppid
        check("verify_worker_identity_is_controlled",
              bool(verify_worker_pid) and (verify_worker_pid == verify_proc.pid or verify_worker_ppid == verify_proc.pid),
              {"launcher_pid": verify_proc.pid, "worker_pid": verify_worker_pid, "worker_ppid": verify_worker_ppid})
        check("hold_and_verify_actual_worker_pids_differ",
              bool(verify_worker_pid) and verify_worker_pid != worker_pid and verify_proc.pid != hold_proc.pid,
              {"hold_worker_pid": worker_pid, "verify_worker_pid": verify_worker_pid,
               "hold_launcher_pid": hold_proc.pid, "verify_launcher_pid": verify_proc.pid})
        report["verify_result"] = {
            "passed": verify_result.get("passed"),
            "counts": counts,
            "actual_worker_pid": verify_worker_pid,
            "actual_worker_ppid": verify_worker_ppid,
            "model_task_status": verify_result.get("model_task_status"),
            "model_planning_status": verify_result.get("model_planning_status"),
            "model_entry_status": verify_result.get("model_entry_status"),
            "external_task_status": verify_result.get("external_task_status"),
            "external_run_status": verify_result.get("external_run_status"),
            "checks": verify_result.get("checks"),
        }
        check("verify_worker_exit_zero", verify_code == 0, verify_code)
        check("verify_worker_passed", verify_result.get("passed") is True)
        check("verify_zero_model_dispatch", counts.get("call_model") == 0, counts.get("call_model"))
        check("verify_zero_async_http_dispatch", counts.get("async_http") == 0, counts.get("async_http"))
        check("verify_zero_sync_http_dispatch", counts.get("sync_http") == 0, counts.get("sync_http"))
        check("verify_zero_socket_connect", counts.get("socket_connect") == 0, counts.get("socket_connect"))

        # ---- Final independent read of the same synthetic database ----
        final_tasks, final_ledgers, final_mode = read_objects(db_path)
        report["final_read_mode"] = final_mode
        check("final_task_count_unchanged", len(final_tasks) == len(tasks), {"before": len(tasks), "after": len(final_tasks)})
        final_model = final_tasks.get(model_id) or {}
        final_external = final_tasks.get(external_id) or {}
        final_operation_matches = [item for item in final_model.get("planning_runs", [])
                                   if item.get("id") == checkpoints["model_planning_run_id"]]
        check("final_model_planning_interrupted", len(final_operation_matches) == 1
              and final_operation_matches[0].get("status") == "interrupted")
        check("final_model_task_paused", final_model.get("status") == "paused", final_model.get("status"))
        final_entries = (final_ledgers.get(model_id) or {}).get("entries") or []
        final_entry_matches = [item for item in final_entries if item.get("id") == checkpoints["model_budget_entry_id"]]
        check("final_model_entry_present", len(final_entry_matches) == 1)
        final_entry = final_entry_matches[0]
        final_snapshot = checkpoints["model_entry_snapshot"]
        check("final_model_entry_unknown_not_settled_zero", final_entry.get("status") == "unknown"
              and final_entry.get("charged_usd") is None, final_entry.get("status"))
        check("final_model_reservation_identity_unchanged",
              all(final_entry.get(field) == final_snapshot.get(field) for field in (
                  "id", "operation_id", "revision", "provider_id", "pricing", "policy_revision", "reserved_usd")),
              None)
        check("final_model_ledger_count_unchanged", len(final_entries) == checkpoints["model_entry_count"], len(final_entries))
        final_runs = final_external.get("runs") or []
        final_run_matches = [item for item in final_runs if item.get("id") == checkpoints["external_run_id"]]
        check("final_external_run_present", len(final_run_matches) == 1)
        final_run = final_run_matches[0]
        check("final_external_task_error", final_external.get("status") == "error", final_external.get("status"))
        check("final_external_run_unknown", final_run.get("status") == "unknown", final_run.get("status"))
        final_run_snapshot = checkpoints["external_run_snapshot"]
        check("final_external_run_identity_unchanged",
              all(final_run.get(field) == final_run_snapshot.get(field) for field in (
                  "id", "kind", "revision", "environment_id", "app_type", "app_id", "environment_binding", "created_at")),
              None)
        check("final_external_run_count_unchanged", len(final_runs) == checkpoints["external_run_count"], len(final_runs))
        check("final_no_auto_model_or_http_dispatch",
              counts.get("call_model") == 0 and counts.get("async_http") == 0 and counts.get("sync_http") == 0)
        report["final"] = {
            "model_task_status": final_model.get("status"),
            "model_planning_status": final_operation_matches[0].get("status") if final_operation_matches else None,
            "model_entry_status": final_entry.get("status"),
            "model_reserved_usd": final_entry.get("reserved_usd"),
            "external_task_status": final_external.get("status"),
            "external_run_status": final_run.get("status"),
            "task_count": len(final_tasks),
            "model_entry_count": len(final_entries),
            "external_run_count": len(final_runs),
        }
        report["passed"] = True
    except Failure as exc:
        report["failure"] = str(exc)
    except BaseException as exc:
        report["failure"] = f"{type(exc).__name__}: {exc}"
    finally:
        if hold_worker_handle is not None:
            try:
                close_process_handle(hold_worker_handle)
            except Exception:
                pass
            hold_worker_handle = None
        if hold_proc is not None and hold_proc.poll() is None:
            report["hold_termination"] = terminate_owned(hold_proc)
        if verify_proc is not None and verify_proc.poll() is None:
            report["verify_termination"] = terminate_owned(verify_proc)
        for handles in (hold_handles, verify_handles):
            if handles:
                for handle in handles:
                    try:
                        handle.close()
                    except OSError:
                        pass
        report["finished_at"] = now_iso()
        report["duration_seconds"] = round(time.monotonic() - started, 3)
        write_json(work_dir / "report.json", report)

    summary = {
        "check": "BACKLOG402",
        "passed": report["passed"],
        "run_id": run_id,
        "work_dir": str(work_dir),
        "report": str(work_dir / "report.json"),
        "hold_child_pid": report.get("hold_child_pid"),
        "hold_actual_worker_pid": report.get("hold_actual_worker_pid"),
        "hold_actual_worker_exited": report.get("hold_actual_worker_exited"),
        "verify_child_pid": report.get("verify_child_pid"),
        "verify_actual_worker_pid": report.get("verify_actual_worker_pid"),
        "failure": report.get("failure"),
    }
    print(json.dumps(summary, ensure_ascii=False))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
