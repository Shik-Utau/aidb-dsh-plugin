"""OAW subprocess bridge to the untouched AIDB core (scripts/operate.py)."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import signal
import subprocess
import time
from typing import Any
from uuid import uuid4

from open_agent_world.plugin_api import NodeResourceContext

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
    query_timeout = float(saved.get("query_timeout") or 60.0)
    batch_timeout = float(saved.get("batch_timeout") or 600.0)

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

    return runtime, str(Path(workspace_root).expanduser().resolve())


def session_id_for(node_id: str) -> str:
    return f"oaw:{node_id}"


def read_binding(workspace: str, session_id: str) -> dict[str, Any] | None:
    session_hash = hashlib.sha256(session_id.encode("utf-8")).hexdigest()
    binding_path = Path(workspace) / ".aidb-sessions" / session_hash / "binding.json"
    if not binding_path.is_file():
        return None
    try:
        data = json.loads(binding_path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


def inspect_status(resource: NodeResourceContext, _arguments: dict[str, Any]) -> dict[str, Any]:
    """Fast local status inspection for card preview and workspace UI."""
    runtime, workspace = resolve_runtime(resource.storage_path)
    sid = session_id_for(resource.node_id)
    binding = read_binding(workspace, sid)
    python_path = runtime.get("python")
    python_ok = bool(
        python_path
        and Path(python_path).expanduser().is_file()
        and os.access(Path(python_path).expanduser(), os.X_OK)
    )
    aidb_root = Path(runtime["aidb_root"]).expanduser()
    core_ok = OPERATE_SCRIPT.is_file() and (aidb_root / "ai_ready_db" / "cli.py").is_file()
    return {
        "status": "ready" if (python_ok and core_ok) else "needs_configuration",
        "session_id": sid,
        "workspace": workspace,
        "python": python_path,
        "python_executable": python_ok,
        "aidb_root": str(aidb_root),
        "core_available": core_ok,
        "default_config_path": runtime.get("default_config_path"),
        "binding": (
            {
                "binding_id": binding.get("binding_id"),
                "config_path": binding.get("config_path"),
                "read_only": bool(binding.get("read_only", False)),
            }
            if binding
            else None
        ),
    }


def _terminate_process_group(proc: subprocess.Popen[bytes]) -> None:
    if proc.poll() is not None:
        return
    try:
        os.killpg(proc.pid, signal.SIGTERM)
    except ProcessLookupError:
        return
    deadline = time.monotonic() + CANCEL_GRACE_SECONDS
    while time.monotonic() < deadline:
        if proc.poll() is not None:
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
    """Run one structured AIDB operation via scripts/operate.py."""
    runtime, workspace = resolve_runtime(resource.storage_path)
    python_path = runtime.get("python")
    if not python_path:
        return {
            "status": "needs_configuration",
            "capability": "base",
            "message": "请配置 AIDB 科学环境 Python 3.12 解释器路径（卡片配置 python 或环境变量 OAW_AIDB_PYTHON）。",
            "repair": "在卡片设置中填写 Python 3.12 科学环境路径，或由平台在 worker-common.env 配置 OAW_AIDB_PYTHON。",
        }

    resolved_python = Path(python_path).expanduser()
    if not resolved_python.is_file() or not os.access(resolved_python, os.X_OK):
        return {
            "status": "needs_configuration",
            "capability": "base",
            "message": f"配置的 Python 解释器不可执行：{resolved_python}",
            "repair": "确认 Python 3.12 科学虚拟环境已创建且路径有效。",
        }

    if not OPERATE_SCRIPT.is_file():
        return {
            "status": "needs_configuration",
            "capability": "base",
            "message": f"缺少 AIDB 核心入口脚本：{OPERATE_SCRIPT}",
        }

    workspace_path = Path(workspace)
    workspace_path.mkdir(parents=True, exist_ok=True)

    trusted_context: dict[str, Any] = {
        "session_id": session_id_for(resource.node_id),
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

    proc = subprocess.Popen(
        [str(resolved_python), "-B", str(OPERATE_SCRIPT)],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        cwd=str(workspace_path),
        env=env,
        start_new_session=True,
    )

    assert proc.stdin is not None and proc.stdout is not None and proc.stderr is not None
    try:
        proc.stdin.write(encoded)
        proc.stdin.close()
    except BrokenPipeError:
        pass

    deadline = time.monotonic() + timeout
    while proc.poll() is None:
        if resource.cancelled.is_set():
            _terminate_process_group(proc)
            if operation in WRITE_OPERATIONS:
                return {
                    "status": "write_unverified",
                    "message": "操作已被取消；写入状态未核实，请查询或使用批次回执确认。",
                }
            return {"status": "cancelled", "message": "AIDB 操作已取消。"}
        if time.monotonic() >= deadline:
            _terminate_process_group(proc)
            if operation in WRITE_OPERATIONS:
                return {
                    "status": "write_unverified",
                    "message": f"操作超时（{timeout:g}s）；写入状态未核实，请使用回执接口确认。",
                }
            return {"status": "timeout", "message": f"AIDB 操作超时（{timeout:g}s）。"}
        time.sleep(POLL_INTERVAL_SECONDS)

    stdout_bytes = proc.stdout.read(MAX_STDOUT_BYTES + 1)
    stderr_bytes = proc.stderr.read(65536)
    if len(stdout_bytes) > MAX_STDOUT_BYTES:
        return {"status": "failed", "message": "AIDB 响应体积超出上限（16 MiB）。"}

    stdout_text = stdout_bytes.decode("utf-8", errors="replace").strip()
    stderr_text = stderr_bytes.decode("utf-8", errors="replace").strip()
    if not stdout_text:
        return {
            "status": "write_unverified" if operation in WRITE_OPERATIONS else "failed",
            "message": stderr_text[-2000:] or f"AIDB 子进程异常退出（code={proc.returncode}）。",
        }
    try:
        result = json.loads(stdout_text)
    except ValueError:
        return {
            "status": "write_unverified" if operation in WRITE_OPERATIONS else "failed",
            "message": f"AIDB 返回了非 JSON 输出：{stdout_text[-1000:]}",
        }
    if not isinstance(result, dict):
        return {"status": "failed", "message": "AIDB 返回了非对象响应。"}
    return result
