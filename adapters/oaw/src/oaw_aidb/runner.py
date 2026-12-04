"""OAW subprocess bridge to the untouched AIDB core (scripts/operate.py)."""
from __future__ import annotations

import json
import math
import os
from pathlib import Path
import signal
import subprocess
from tempfile import TemporaryFile
import time
from typing import Any
from uuid import uuid4

from open_agent_world.plugin_api import NodeResourceContext
from .readiness import inspect, public_result

PACKAGE_DIR = Path(__file__).resolve().parent


def _discover_core_root() -> Path:
    """Support both packaged layout (oaw_aidb/core/) and monorepo layout (repo root)."""
    bundled = PACKAGE_DIR / "core"
    if (bundled / "scripts" / "operate.py").is_file():
        return bundled
    for candidate in PACKAGE_DIR.parents:
        if (candidate / "scripts" / "operate.py").is_file() and (
            candidate / "python" / "aidb_plugin" / "operations.py"
        ).is_file():
            return candidate
    return bundled


CORE_ROOT = _discover_core_root()
OPERATE_SCRIPT = CORE_ROOT / "scripts" / "operate.py"
BUNDLED_AIDB_ROOT = CORE_ROOT / "runtime" / "aidb"
RUNTIME_CONFIG_FILE = "runtime.json"

MAX_STDIN_BYTES = 1024 * 1024
MAX_STDOUT_BYTES = 16 * 1024 * 1024
MAX_STDERR_BYTES = 16 * 1024 * 1024
STDERR_TAIL_BYTES = 65536
CANCEL_GRACE_SECONDS = 3.0
POLL_INTERVAL_SECONDS = 0.05

WRITE_OPERATIONS = frozenset({
    "archive",
    "archive_batch",
    "archive_batch_retry",
    "record_vasp_task",
    "export",
    "prepare_finetune",
    "confirm_finetune",
})

LONG_OPERATIONS = frozenset({
    "archive",
    "archive_batch",
    "archive_batch_retry",
    "record_vasp_task",
    "export",
    "prepare_finetune",
    "confirm_finetune",
})


def read_runtime_config(storage_path: Path) -> dict[str, Any]:
    path = storage_path / RUNTIME_CONFIG_FILE
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def write_runtime_config(storage_path: Path, config: dict[str, Any]) -> None:
    storage_path.mkdir(parents=True, exist_ok=True)
    target = storage_path / RUNTIME_CONFIG_FILE
    tmp = target.with_name(f"{target.name}.{uuid4().hex}.tmp")
    tmp.write_text(json.dumps(config, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(target)


def _nonempty(value: Any) -> str | None:
    if isinstance(value, str):
        trimmed = value.strip()
        return trimmed or None
    return None


def _configured_timeout(value: Any, default: float) -> float:
    try:
        seconds = float(value)
    except (ValueError, TypeError):
        return default
    return seconds if math.isfinite(seconds) and seconds > 0 else default


def resolve_runtime(storage_path: Path) -> tuple[dict[str, Any], str]:
    """Merge card runtime.json with environment fallbacks; return (runtime, workspace)."""
    saved = read_runtime_config(storage_path)
    python_path = _nonempty(saved.get("python")) or _nonempty(os.environ.get("OAW_AIDB_PYTHON"))
    aidb_root = (
        _nonempty(saved.get("aidb_root"))
        or _nonempty(os.environ.get("OAW_AIDB_ROOT"))
        or str(BUNDLED_AIDB_ROOT)
    )
    default_config_path = (
        _nonempty(saved.get("default_config_path"))
        or _nonempty(os.environ.get("OAW_AIDB_DEFAULT_CONFIG_PATH"))
        or _nonempty(os.environ.get("AI_READY_DB_CONFIG"))
    )
    workspace_root = (
        _nonempty(saved.get("workspace_root"))
        or _nonempty(os.environ.get("OAW_AIDB_WORKSPACE_ROOT"))
        or str(storage_path)
    )
    finetune_checkpoint = (
        _nonempty(saved.get("finetune_checkpoint"))
        or _nonempty(os.environ.get("OAW_AIDB_FINETUNE_CHECKPOINT"))
    )
    finetune_branch = (
        _nonempty(saved.get("finetune_branch"))
        or _nonempty(os.environ.get("OAW_AIDB_FINETUNE_BRANCH"))
    )
    finetune_output_root = (
        _nonempty(saved.get("finetune_output_root"))
        or _nonempty(os.environ.get("OAW_AIDB_FINETUNE_OUTPUT_ROOT"))
    )
    query_timeout = _configured_timeout(saved.get("query_timeout"), 60.0)
    batch_timeout = _configured_timeout(saved.get("batch_timeout"), 600.0)

    runtime: dict[str, Any] = {
        "aidb_root": aidb_root,
        "query_timeout": query_timeout,
        "batch_timeout": batch_timeout,
    }
    if python_path:
        runtime["python"] = python_path
    if default_config_path:
        runtime["default_config_path"] = default_config_path
    if finetune_checkpoint:
        runtime["finetune_checkpoint"] = finetune_checkpoint
    if finetune_branch:
        runtime["finetune_branch"] = finetune_branch
    if finetune_output_root:
        runtime["finetune_output_root"] = finetune_output_root

    return runtime, os.path.realpath(os.path.expanduser(workspace_root))


def session_id_for(node_id: str) -> str:
    return f"oaw:{node_id}"


def inspect_status(resource: NodeResourceContext, _arguments: dict[str, Any]) -> dict[str, Any]:
    """Inspect the same sanitized metadata shown by tools."""
    runtime, workspace = resolve_runtime(resource.storage_path)
    return inspect(runtime, Path(workspace), session_id_for(resource.node_id), OPERATE_SCRIPT,
                   verify_runtime=not resource.cancelled.is_set())


def _terminate_process_group(proc: subprocess.Popen[bytes]) -> None:
    try:
        os.killpg(proc.pid, signal.SIGTERM)
    except ProcessLookupError:
        return
    deadline = time.monotonic() + CANCEL_GRACE_SECONDS
    while time.monotonic() < deadline:
        proc.poll()
        try:
            os.killpg(proc.pid, 0)
        except ProcessLookupError:
            return
        time.sleep(POLL_INTERVAL_SECONDS)
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    try:
        proc.wait(timeout=2.0)
    except subprocess.TimeoutExpired:
        pass


def execute_operation(
    resource: NodeResourceContext,
    operation: str,
    arguments: dict[str, Any],
) -> dict[str, Any]:
    """Run an existing operation and return its public result with current card metadata."""
    runtime, workspace = resolve_runtime(resource.storage_path)
    workspace_path = Path(workspace)
    session_id = session_id_for(resource.node_id)
    if operation == "bind" and not arguments:
        return inspect(runtime, workspace_path, session_id, OPERATE_SCRIPT,
                       verify_runtime=not resource.cancelled.is_set())
    try:
        result = _run_operation(resource, operation, arguments, runtime, workspace_path, session_id)
    except OSError:
        result = {"status": "needs_configuration", "message": "无法访问 AIDB 运行环境或工作区。"}
    interrupted = resource.cancelled.is_set() or result.get("status") in ("cancelled", "timeout", "write_unverified")
    summary = inspect(runtime, workspace_path, session_id, OPERATE_SCRIPT, verify_runtime=not interrupted)
    finetune_output = None
    output = runtime.get("finetune_output_root")
    if output and operation in ("prepare_finetune", "confirm_finetune"):
        finetune_output = Path(os.path.realpath(workspace_path / os.path.expanduser(output)))
    public = public_result(result, workspace_path, finetune_output)
    return {**public, "binding": summary["binding"], "readiness": summary["readiness"]}


def _run_operation(
    resource: NodeResourceContext,
    operation: str,
    arguments: dict[str, Any],
    runtime: dict[str, Any],
    workspace_path: Path,
    session_id: str,
) -> dict[str, Any]:
    python_path = runtime.get("python")
    if not python_path:
        return {
            "status": "needs_configuration",
            "capability": "base",
            "message": "请配置 AIDB 科学环境 Python 3.12 解释器路径（卡片配置 python 或环境变量 OAW_AIDB_PYTHON）。",
            "repair": "在卡片设置中填写 Python 3.12 科学环境路径，或由平台在 worker-common.env 配置 OAW_AIDB_PYTHON。",
        }

    resolved_python = Path(os.path.expanduser(python_path)).absolute()
    if not resolved_python.is_file() or not os.access(resolved_python, os.X_OK):
        return {
            "status": "needs_configuration",
            "capability": "base",
            "message": "配置的 Python 解释器不可执行。",
            "repair": "确认 Python 3.12 科学虚拟环境已创建且路径有效。",
        }

    if not OPERATE_SCRIPT.is_file():
        return {
            "status": "needs_configuration",
            "capability": "base",
            "message": "缺少 AIDB 核心入口脚本。",
        }

    workspace_path.mkdir(parents=True, exist_ok=True)

    trusted_context: dict[str, Any] = {
        "session_id": session_id,
        "workspace": str(workspace_path),
    }
    if operation in ("archive_batch", "archive_batch_retry"):
        trusted_context["archive_batch_id"] = uuid4().hex

    payload = {
        "operation": operation,
        "args": arguments,
        "trusted_context": trusted_context,
        "runtime": runtime,
    }
    encoded = json.dumps(payload, ensure_ascii=False, allow_nan=False).encode("utf-8")
    if len(encoded) > MAX_STDIN_BYTES:
        return {"status": "needs_clarification", "message": "Operation request exceeds 1 MiB"}

    timeout = float(
        runtime["batch_timeout"] if operation in LONG_OPERATIONS else runtime["query_timeout"]
    )
    env = {
        key: value
        for key, value in os.environ.items()
        if not key.startswith("AI_READY_DB_") and key not in ("PYTHONPATH", "PYTHONHOME")
    }
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONPATH"] = str(workspace_path / Path(os.path.expanduser(runtime["aidb_root"])))

    unverified = "write_unverified" if operation in WRITE_OPERATIONS else "failed"
    with TemporaryFile() as stdin, TemporaryFile() as stdout, TemporaryFile() as stderr:
        stdin.write(encoded)
        stdin.seek(0)
        with subprocess.Popen(
            [str(resolved_python), "-B", str(OPERATE_SCRIPT)], stdin=stdin, stdout=stdout, stderr=stderr,
            cwd=workspace_path, env=env, start_new_session=True,
        ) as proc:
            deadline = time.monotonic() + timeout
            while True:
                exited = proc.poll() is not None
                stderr_size = os.fstat(stderr.fileno()).st_size
                if os.fstat(stdout.fileno()).st_size > MAX_STDOUT_BYTES or stderr_size > MAX_STDERR_BYTES:
                    _terminate_process_group(proc)
                    return {"status": unverified, "message": "AIDB 响应体积超出上限（16 MiB）。"}
                if exited:
                    break
                cancelled = resource.cancelled.is_set()
                if cancelled or time.monotonic() >= deadline:
                    _terminate_process_group(proc)
                    state = "cancelled" if cancelled else "timeout"
                    message = "AIDB 操作已取消。" if cancelled else f"AIDB 操作超时（{timeout:g}s）。"
                    if operation in WRITE_OPERATIONS:
                        state = "write_unverified"
                        message += "写入状态未核实，请查询或使用批次回执确认。"
                    return {"status": state, "message": message}
                resource.cancelled.wait(POLL_INTERVAL_SECONDS)
        stdout.seek(0)
        stdout_bytes = stdout.read(MAX_STDOUT_BYTES + 1)
        stderr.seek(max(0, stderr_size - STDERR_TAIL_BYTES))
        stderr_bytes = stderr.read(STDERR_TAIL_BYTES)
    if len(stdout_bytes) > MAX_STDOUT_BYTES:
        return {"status": unverified, "message": "AIDB 响应体积超出上限（16 MiB）。"}

    stdout_text = stdout_bytes.decode("utf-8", errors="replace").strip()
    stderr_text = stderr_bytes.decode("utf-8", errors="replace").strip()
    if not stdout_text:
        return {
            "status": unverified,
            "message": stderr_text[-2000:] or f"AIDB 子进程异常退出（code={proc.returncode}）。",
        }
    try:
        result = json.loads(stdout_text)
    except ValueError:
        return {
            "status": unverified,
            "message": f"AIDB 返回了非 JSON 输出：{stdout_text[-1000:]}",
        }
    if not isinstance(result, dict):
        return {"status": unverified, "message": "AIDB 返回了非对象响应。"}
    return result
