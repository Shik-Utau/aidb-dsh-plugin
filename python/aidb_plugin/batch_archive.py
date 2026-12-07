"""Durable directory batches; each attempt uses the paired single-result archive."""
from __future__ import annotations

import fcntl
import json
import re
from datetime import datetime, timezone
from uuid import uuid4

from .archive import archive_vasp_result, read_archive_receipt
from .service import AIDBError, _save

SUCCESS = {"saved", "existing"}
UNVERIFIED = {"source_unverified", "write_unverified", "readback_failed", "readback_mismatch"}
MAX_ITEMS = 100


def category(item):
    if item.get("readback_verified") is True and item["status"] in SUCCESS:
        return item["status"]
    if item["status"] in UNVERIFIED or item["status"] == "running":
        return "unverified"
    if item["status"] == "not_executed":
        return "not_executed"
    return "failed"


def owned_batch(service, batch_id):
    if not isinstance(batch_id, str) or not re.fullmatch(r"[a-f0-9]{32}", batch_id):
        raise AIDBError("无效批次引用", "not_found")
    path = service.root / "archive-batches" / batch_id / "batch.json"
    try:
        value = json.loads(path.read_text())
    except FileNotFoundError:
        raise AIDBError("批次不存在", "not_found") from None
    if value.get("session_id") != service.session_id or value.get("workspace") != str(service.workspace):
        raise AIDBError("批次不属于当前会话和工作区", "not_found")
    service.binding(value.get("binding_id"))
    return path, value


def reconcile(service, value):
    """An interrupted in-flight attempt remains unknown unless a complete receipt survived."""
    for item in value["items"]:
        if item["status"] != "running":
            continue
        result = None
        receipt_id = item["attempts"][-1].get("receipt_id")
        if receipt_id:
            try:
                result = json.loads((service.root / "archive" / receipt_id / "receipt.json").read_text())
            except FileNotFoundError:
                pass
        if result is not None:
            if (result.get("session_id") != service.session_id or result.get("binding_id") != value["binding_id"]
                    or result.get("source_directory") != item["directory"]):
                raise AIDBError("归档尝试与批次身份不一致", "incomplete")
            fields = attempt_fields(result)
        else:
            fields = {"status": "write_unverified", "readback_verified": False,
                      "message": "操作中断，写入结果尚未核实；明确重试此原目录以查重并独立读回"}
        item.update(fields)
        item["attempts"][-1].update(fields)


def attempt_fields(result):
    return {k: result[k] for k in ("status", "receipt_id", "record_id", "source_id", "frame_index",
            "readback_verified", "database_status", "message", "mismatches", "candidate_ids") if k in result}


def source_identity(service, item):
    for attempt in item["attempts"]:
        receipt_id = attempt.get("receipt_id", "")
        if not re.fullmatch(r"[a-f0-9]{32}", receipt_id):
            raise AIDBError("无效归档尝试引用", "incomplete")
        path = service.root / "archive" / receipt_id / "verified-source.json"
        try:
            return json.loads(path.read_text())["source_id"]
        except FileNotFoundError:
            continue
    return None


def compact_attempt(value):
    result = dict(value)
    if isinstance(result.get("message"), str):
        result["message"] = result["message"][:4000]
    for key in ("candidate_ids", "mismatches"):
        if isinstance(result.get(key), list):
            result[key + "_count"] = len(result[key])
            result[key] = result[key][:20]
    return result


def batch_candidates(service, *, offset=0, limit=20):
    """Find owned current-binding references after a host discarded an aborted tool result."""
    binding = service.binding()
    if type(offset) is not int or type(limit) is not int or offset < 0 or not 1 <= limit <= 20:
        raise AIDBError("批次分页要求 offset >= 0、1 <= limit <= 20", "needs_clarification")
    values = []
    for path in (service.root / "archive-batches").glob("*/batch.json"):
        if not re.fullmatch(r"[a-f0-9]{32}", path.parent.name):
            continue
        try:
            value = json.loads(path.read_text())
        except (OSError, ValueError) as exc:
            raise AIDBError("批次目录未能完整读取，不能确认恢复候选：" + str(exc), "incomplete") from exc
        if (value.get("session_id") == service.session_id and value.get("workspace") == str(service.workspace)
                and value.get("binding_id") == binding["binding_id"]):
            values.append(value)
    values.sort(key=lambda value: (value.get("created_at", ""), value["batch_id"]), reverse=True)
    candidates = []
    for value in values[offset:offset + limit]:
        receipt = batch_page(service, value["batch_id"], limit=1)
        candidates.append({"batch_id": receipt["batch_id"], "status": receipt["status"],
            "created_at": value.get("created_at"), "summary": receipt["summary"],
            "directories": [item["directory"][:512] for item in value["items"][:5]],
            "directories_truncated": len(value["items"]) > 5 or any(len(item["directory"]) > 512 for item in value["items"][:5]),
            "attempt_count": sum(len(item["attempts"]) for item in value["items"])})
    return {"status": "complete", "kind": "aidb_batch_candidates", "operation": "archive_batch_candidates",
        "session_id": service.session_id, "binding_id": binding["binding_id"], "batches": candidates,
        "total": len(values), "offset": offset, "next_offset": offset + len(candidates) if offset + len(candidates) < len(values) else None,
        "requires_explicit_selection": True,
        "message": "候选仅限当前会话、工作区和绑定。核对目录、时间与状态后明确选择原 batch_id；未自动选择或重试。"}

def batch_page(service, batch_id, *, offset=0, limit=20, item_index=None, attempt_offset=0):
    """Restore a bounded historical receipt under the current Session binding."""
    path, value = owned_batch(service, batch_id)
    with (path.parent / "lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            active = True
        else:
            active = False
            _, value = owned_batch(service, batch_id)
            reconcile(service, value)
    if type(offset) is not int or type(limit) is not int or offset < 0 or not 1 <= limit <= 20:
        raise AIDBError("批次分页要求 offset >= 0、1 <= limit <= 20", "needs_clarification")
    summary = dict(total=len(value["items"]), saved=0, existing=0, failed=0, unverified=0, not_executed=0)
    for item in value["items"]:
        kind = category(item)
        if kind in SUCCESS:
            receipt = read_archive_receipt(service, item.get("receipt_id"))
            if (receipt.get("record_id") != item.get("record_id") or receipt.get("binding_id") != value["binding_id"]
                    or receipt.get("source_directory") != item["directory"] or receipt.get("source_id") != item.get("source_id")
                    or receipt.get("readback_verified") is not True or receipt["status"] != item["status"]):
                raise AIDBError("批次项目与已核实归档回执不一致", "incomplete")
        summary[kind] += 1
    if item_index is not None:
        if type(item_index) is not int or not 1 <= item_index <= len(value["items"]) or type(attempt_offset) is not int or attempt_offset < 0:
            raise AIDBError("请选择有效目录序号和非负尝试偏移", "needs_clarification")
        selected = [value["items"][item_index - 1]]
        next_offset = None
    else:
        selected = value["items"][offset:offset + limit]
        next_offset = offset + limit if offset + limit < len(value["items"]) else None
    items = []
    for item in selected:
        start = attempt_offset if item_index is not None else max(0, len(item["attempts"]) - 5)
        count = 20 if item_index is not None else 5
        attempts = item["attempts"][start:start + count]
        items.append({**compact_attempt(item), "attempts": [compact_attempt(attempt) for attempt in attempts],
                      "attempt_count": len(item["attempts"]), "attempt_offset": start,
                      "attempt_next_offset": start + count if start + count < len(item["attempts"]) else None})
    status = "complete" if summary["saved"] + summary["existing"] == summary["total"] else "partial"
    return {**{k: v for k, v in value.items() if k not in {"workspace", "items"}},
            "status": "in_progress" if active else status, "summary": summary, "historical_receipt": True,
            "items": items, "offset": offset, "next_offset": next_offset,
            "counts_are_directory_outcomes": True,
            "unique_verified_record_count": len({i["record_id"] for i in value["items"] if category(i) in SUCCESS})}


def _discover_vasp_directories(workspace, parent_dir: str) -> list[str]:
    root = (workspace / parent_dir).resolve(strict=True)
    if not root.is_dir() or not root.is_relative_to(workspace):
        raise AIDBError("请选择当前工作区中的有效父目录", "needs_clarification")
    found = sorted(
        {
            path.parent.relative_to(workspace).as_posix()
            for pattern in ("vasprun.xml", "vasprun.xml.gz")
            for path in root.rglob(pattern)
            if path.is_file()
        }
    )
    if not found:
        raise AIDBError(f"目录下未找到任何 vasprun.xml / vasprun.xml.gz：{parent_dir}", "needs_clarification")
    if len(found) > MAX_ITEMS:
        raise AIDBError(f"扫描到 {len(found)} 个目录，超出单批上限 {MAX_ITEMS}，请分子目录归档", "needs_clarification")
    return found


def run_batch(service, args, *, parent_session_id=None, retry=False, batch_id=None):
    """Archive explicit directories or scan a workspace parent directory for vasprun.xml."""
    if retry:
        path, value = owned_batch(service, args.get("batch_id"))
        indices = args.get("indices")
        if indices is None:
            indices = [item["index"] for item in value["items"] if category(item) not in SUCCESS]
        if (not isinstance(indices, list) or not indices
                or any(type(i) is not int or not 1 <= i <= len(value["items"]) for i in indices)
                or len(indices) != len(set(indices))):
            raise AIDBError("请选择此批次中从 1 开始的待重试目录序号", "needs_clarification")
        if any(category(value["items"][i - 1]) in SUCCESS for i in indices):
            raise AIDBError("已核实成功项目保留；仅选择失败、未核实或未执行项目重试", "needs_clarification")
    else:
        parent_directory = args.get("parent_directory")
        directories = args.get("directories")
        if isinstance(parent_directory, str) and parent_directory.strip():
            directories = _discover_vasp_directories(service.workspace, parent_directory.strip())
        elif (isinstance(directories, list) and len(directories) == 1
              and isinstance(directories[0], str) and directories[0].strip()):
            candidate = (service.workspace / directories[0].strip()).resolve()
            if (candidate.is_dir() and candidate.is_relative_to(service.workspace)
                    and not (candidate / "vasprun.xml").is_file()
                    and not (candidate / "vasprun.xml.gz").is_file()):
                directories = _discover_vasp_directories(service.workspace, directories[0].strip())
        if (not isinstance(directories, list) or not 1 <= len(directories) <= MAX_ITEMS
                or any(not isinstance(d, str) or not d.strip() or len(d) > 4096 for d in directories)):
            raise AIDBError("请提供 1–100 个 VASP 结果目录，或提供包含 vasprun.xml 子目录的 parent_directory", "needs_clarification")
        binding = service.binding(writable=True)
        batch_id = batch_id or uuid4().hex
        if not re.fullmatch(r"[a-f0-9]{32}", batch_id):
            raise AIDBError("无效宿主批次引用", "needs_configuration")
        path = service.root / "archive-batches" / batch_id / "batch.json"
        value = {"operation": "archive_batch", "batch_id": batch_id, "session_id": service.session_id,
                 "workspace": str(service.workspace), "binding_id": binding["binding_id"],
                 "parent_session_id": parent_session_id, "created_at": datetime.now(timezone.utc).isoformat(),
                 "items": [{"index": i, "directory": d, "status": "not_executed", "readback_verified": False,
                            "attempts": []} for i, d in enumerate(directories, 1)]}
        indices = list(range(1, len(directories) + 1))
        path.parent.mkdir(parents=True, exist_ok=False)
    path.parent.mkdir(parents=True, exist_ok=True)
    with (path.parent / "lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise AIDBError("此批次仍在执行，请等待当前操作结束后明确重试", "in_progress") from None
        if not retry:
            _save(path, value)
        if retry:
            _, value = owned_batch(service, args.get("batch_id"))
            reconcile(service, value)
            indices = args.get("indices") or [i["index"] for i in value["items"] if category(i) not in SUCCESS]
            if any(category(value["items"][i - 1]) in SUCCESS for i in indices):
                raise AIDBError("所选项目已核实成功；保留其回执，不重新执行", "needs_clarification")
        persistence_error = None
        for index in indices:
            service.binding(value["binding_id"], writable=True)
            item = value["items"][index - 1]
            expected_source_id = source_identity(service, item)
            attempt = {"attempt": len(item["attempts"]) + 1, "status": "running", "receipt_id": uuid4().hex}
            item["attempts"].append(attempt)
            for key in ("record_id", "source_id", "frame_index", "database_status", "message", "mismatches", "candidate_ids"):
                item.pop(key, None)
            item.update(status="running", readback_verified=False, receipt_id=attempt["receipt_id"], expected_source_id=expected_source_id)
            try:
                _save(path, value)
            except OSError as exc:
                persistence_error = str(exc)
                break
            try:
                result = archive_vasp_result(service, item["directory"], parent_session_id=value.get("parent_session_id"),
                                             receipt_id=attempt["receipt_id"], expected_source_id=expected_source_id)
            except (OSError, ValueError) as exc:
                result = {"status": "write_unverified", "receipt_id": attempt["receipt_id"],
                          "readback_verified": False, "message": f"归档回执未持久完成，写入结果尚未核实：{exc}"}
            fields = attempt_fields(result)
            attempt.update(fields)
            item.update(fields)
            try:
                _save(path, value)
            except OSError as exc:
                persistence_error = str(exc)
                break
    restored = batch_page(service, value["batch_id"])
    if persistence_error is not None:
        restored.update(progress_persistence_failed=True,
                        message="批次进度未持久完成，已停止后续项目；以下依据原批次和已存归档回执恢复：" + persistence_error)
    return restored
