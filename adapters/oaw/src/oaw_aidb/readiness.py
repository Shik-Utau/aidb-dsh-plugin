"""Inspect a card's default operating context and project it into public metadata."""
from __future__ import annotations

from functools import lru_cache
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
from typing import Any

PROBE_TIMEOUT_SECONDS = 15
DEPENDENCY_CACHE_SECONDS = 30
REDACTED_PATH = "[redacted path]"
# Match quoted paths and paths embedded in diagnostics while preserving URLs and units.
_PATH_IN_TEXT = re.compile(
    r"""\b(?:https?|s3)://[^\s"']+|"""
    r"""["'](?:/|[A-Za-z]:[\\/]|\\\\)[^"'\r\n]+["']|"""
    r"""(?<![\w./\\])(?:file:/+|/+(?![\s/])|[A-Za-z]:[\\/]|\\\\)[^\s"'<>|,;()\[\]]+"""
)

_MISSING = {
    "python_missing": ("python", "Configure the scientific Python interpreter."),
    "python_unavailable": ("python", "The configured Python interpreter is unavailable."),
    "core_unavailable": ("aidb_root", "The AIDB core is unavailable."),
    "base_dependencies_unavailable": ("python", "The Python 3.12 scientific runtime failed its dependency check."),
    "runtime_probe_unavailable": ("python", "The scientific runtime status could not be verified."),
    "workspace_unavailable": ("workspace_root", "The card workspace cannot store session data."),
    "binding_missing": ("binding", "Select a database or configure a default database."),
    "binding_stale": ("binding", "The current binding is stale or unreadable. An operator must repair it."),
    "binding_required": ("binding", "Run aidb_query to initialize the configured default binding."),
    "binding_read_only": ("binding", "Archiving requires a writable database binding."),
    "default_config_unavailable": ("default_config_path", "The configured default database is unavailable."),
    "database_unavailable": ("binding", "The bound database could not be read."),
    "database_probe_unavailable": ("binding", "Database access could not be verified."),
    "database_not_writable": ("binding", "The bound database storage is unavailable for writes."),
    "finetune_dependencies_unavailable": ("python", "The finetuning dependencies failed their import check."),
    "finetune_core_unavailable": ("aidb_root", "The finetuning configuration extractor is unavailable."),
    "checkpoint_missing": ("finetune_checkpoint", "Configure a finetuning checkpoint or supply a model for preparation."),
    "checkpoint_unavailable": ("finetune_checkpoint", "The configured finetuning checkpoint is unavailable."),
    "branch_missing": ("finetune_branch", "Configure a model branch or supply one for preparation."),
    "finetune_output_unavailable": ("finetune_output_root", "The finetuning output directory is unavailable."),
}


def _group(codes: list[str]) -> dict[str, Any]:
    return {
        "ready": not codes,
        "missing": [
            {"code": code, "field": _MISSING[code][0], "message": _MISSING[code][1]}
            for code in codes
        ],
    }


def _public_text(value: str, workspace: Path) -> str:
    if value.startswith("/") and not value.startswith("//") and Path(value).is_relative_to(workspace):
        relative = Path(value).relative_to(workspace)
        if ".." not in relative.parts:
            return _PATH_IN_TEXT.sub(_redact_match, relative.as_posix())
    if value.startswith(("/", "file:/", "\\\\")) or re.match(r"^[A-Za-z]:[\\/]", value):
        return REDACTED_PATH
    return _PATH_IN_TEXT.sub(_redact_match, value)


def _redact_match(match: re.Match[str]) -> str:
    return match[0] if match[0].startswith(("http://", "https://", "s3://")) else REDACTED_PATH


def public_result(value: Any, workspace: Path) -> Any:
    """Keep result fields and workspace-relative references, redacting host paths at the OAW seam."""
    if isinstance(value, str):
        return _public_text(value, workspace)
    if isinstance(value, list):
        return [public_result(item, workspace) for item in value]
    if isinstance(value, dict):
        return {_public_text(key, workspace): public_result(item, workspace) for key, item in value.items()}
    return value


def _writable_directory(path: Path) -> bool:
    try:
        while not path.exists() and not path.is_symlink() and path != path.parent:
            path = path.parent
        return path.is_dir() and os.access(path, os.W_OK | os.X_OK)
    except OSError:
        return False


def _read_binding(session_root: Path, session_id: str) -> tuple[str, dict[str, Any]]:
    try:
        value = json.loads((session_root / "binding.json").read_bytes())
    except (FileNotFoundError, NotADirectoryError):
        return "unbound", {}
    except (OSError, ValueError):
        return "stale", {}
    if not isinstance(value, dict):
        return "stale", {}
    try:
        if (
            value.get("session_id") == session_id
            and value.get("workspace") == str(session_root.parents[1])
            and re.fullmatch(r"[a-f0-9]{32}", value.get("binding_id", ""))
            and Path(value["config_path"]).is_absolute()
            and hashlib.sha256(Path(value["config_path"]).read_bytes()).hexdigest() == value["config_sha256"]
        ):
            return "bound", value
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return "stale", {}


def inspect(
    runtime: dict[str, Any], workspace: Path, session_id: str, operate_script: Path
) -> dict[str, Any]:
    """Report readiness for the card defaults without creating a session or database."""
    session_hash = hashlib.sha256(session_id.encode()).hexdigest()
    session_root = workspace / ".aidb-sessions" / session_hash
    state, binding = _read_binding(session_root, session_id)
    default = runtime.get("default_config_path")
    selected = binding.get("config_path") if state != "unbound" else default
    read_only = state == "unbound" or bool(binding.get("read_only"))
    if state == "unbound" and default:
        state = "default_available"
        selected = os.path.expanduser(default)
        if not Path(selected).is_absolute() or not Path(selected).is_file():
            state, selected = "default_unavailable", None

    python = runtime.get("python")
    interpreter = Path(os.path.expanduser(python)).absolute() if python else None
    python_ok = bool(interpreter and interpreter.is_file() and os.access(interpreter, os.X_OK))
    core_root = workspace / Path(os.path.expanduser(runtime["aidb_root"]))
    core_ok = operate_script.is_file() and (core_root / "ai_ready_db/cli.py").is_file()
    workspace_ok = _writable_directory(session_root)
    base = []
    if not python_ok:
        base.append("python_unavailable" if python else "python_missing")
    if not core_ok:
        base.append("core_unavailable")
    if not workspace_ok:
        base.append("workspace_unavailable")

    health = {}
    database = {}
    if python_ok and core_ok:
        health = _dependency_health(
            interpreter, operate_script, core_root, int(time.monotonic() // DEPENDENCY_CACHE_SECONDS)
        )
        if health.get("base"):
            base.append(health["base"])
        if selected:
            database = _run_probe(interpreter, operate_script, core_root, "database",
                                  {"config_path": selected, "read_only": read_only}, timeout=3)
    if state == "default_available" and database.get("readable") is False:
        state = "default_unavailable"
    writable = state == "bound" and not read_only and database.get("writable")
    binding_summary = {
        "status": state,
        "binding_id": binding.get("binding_id"),
        "default_configured": bool(default),
        "default_bound": state == "bound" and (
            read_only or bool(default and os.path.realpath(os.path.expanduser(default)) == selected)
        ),
        "writable": bool(writable),
        "record_count": database.get("record_count"),
    }
    unavailable = {
        "unbound": "binding_missing",
        "stale": "binding_stale",
        "default_unavailable": "default_config_unavailable",
    }.get(state)
    if database.get("unavailable"):
        base.append("database_probe_unavailable")
    read = base.copy()
    if unavailable:
        read.append(unavailable)
    elif state == "bound" and database.get("readable") is False:
        read.append("database_unavailable")

    archive = base.copy()
    if unavailable:
        archive.append(unavailable)
    elif read_only:
        archive.append("binding_read_only")
    elif database.get("writable") is False:
        archive.append("database_not_writable")

    finetune = read.copy()
    if state == "default_available":
        finetune.append("binding_required")
    if health.get("finetune"):
        finetune.append(health["finetune"])
    if core_ok and not (core_root / "skills/dpa-fine-tuning/scripts/utils/config_extractor.py").is_file():
        finetune.append("finetune_core_unavailable")
    checkpoint = runtime.get("finetune_checkpoint")
    if not checkpoint:
        finetune.append("checkpoint_missing")
    elif not (workspace / Path(os.path.expanduser(checkpoint))).is_file():
        finetune.append("checkpoint_unavailable")
    if not runtime.get("finetune_branch"):
        finetune.append("branch_missing")
    output = runtime.get("finetune_output_root")
    if output and not _writable_directory(workspace / Path(os.path.expanduser(output))):
        finetune.append("finetune_output_unavailable")

    return {
        "status": "ready" if not read else "needs_configuration",
        "session_id": session_id,
        "python_executable": python_ok,
        "core_available": core_ok,
        "binding": binding_summary,
        "readiness": {"read": _group(read), "archive": _group(archive), "finetune": _group(finetune)},
    }


@lru_cache(maxsize=32)
def _dependency_health(interpreter, operate_script, core_root, _time_bucket):
    # Imports are expensive. Only dependency health is cached, so binding and record counts stay live.
    result = _run_probe(interpreter, operate_script, core_root, "dependencies", {}, timeout=PROBE_TIMEOUT_SECONDS)
    return {"base": "runtime_probe_unavailable"} if result.get("unavailable") else result


def _run_probe(interpreter, operate_script, core_root, check, arguments, *, timeout):
    try:
        process = subprocess.run(
            [str(interpreter), "-E", "-B", __file__, str(operate_script.parents[1]), str(core_root), check],
            input=json.dumps(arguments),
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, check=True,
            cwd=core_root, timeout=timeout,
        )
        return json.loads(process.stdout)
    except (OSError, ValueError, subprocess.SubprocessError):
        return {"unavailable": True}


def _probe_dependencies(runtime: dict) -> dict:
    import importlib

    from aidb_plugin.environment import diagnose

    result = {}
    if diagnose("query", {}, runtime):
        result["base"] = "base_dependencies_unavailable"
    for module in ("dpdata", "torch", "deepmd.pt.utils.dataloader"):
        try:
            importlib.import_module(module)
        except Exception:
            result["finetune"] = "finetune_dependencies_unavailable"
            break
    return result


def _probe_database(config_path: str, read_only: bool) -> dict:
    import sqlite3

    from aidb_ops import workspace_config

    result = {"readable": False, "writable": False}
    try:
        config, _ = workspace_config(config_path, reading=read_only)
        storage = config["ase_sqlite"]
        database, sidecar = Path(storage["path"]), Path(storage["json_sidecar_path"])
        lock = sidecar.with_name(sidecar.name + ".aidb_ops.lock")
        lockable = _writable_file(lock)
        if lockable and database.is_file() and sidecar.is_file() and os.access(sidecar, os.R_OK):
            with sqlite3.connect(f"{database.as_uri()}?mode=ro", uri=True, timeout=0.5) as connection:
                result["record_count"] = connection.execute("SELECT COUNT(*) FROM systems").fetchone()[0]
            result["readable"] = True
        result["writable"] = not read_only and lockable and all(
            _writable_file(path) and _writable_directory(path.parent) for path in (database, sidecar)
        )
    except Exception:
        # Config parsers and SQLite can fail; only structured status leaves the probe.
        pass
    return result


def _writable_file(path: Path) -> bool:
    if path.exists() or path.is_symlink():
        return path.is_file() and os.access(path, os.W_OK)
    return _writable_directory(path.parent)


if __name__ == "__main__":
    from contextlib import redirect_stdout

    core, source, check = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3]
    sys.path[:0] = [str(core / "python"), str(core / "skills/ai-ready-db/scripts")]
    from aidb_plugin.operations import runtime_environment

    runtime = {"aidb_root": str(source), "python": sys.executable}
    _, _, env = runtime_environment(runtime)
    sys.path[2:2] = env["PYTHONPATH"].split(os.pathsep)
    with redirect_stdout(sys.stderr):
        outcome = _probe_dependencies(runtime) if check == "dependencies" else _probe_database(**json.load(sys.stdin))
    print(json.dumps(outcome))
