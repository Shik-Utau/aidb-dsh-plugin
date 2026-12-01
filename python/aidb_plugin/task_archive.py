"""Lock the first binding and first nonempty domain before archiving task output."""
import fcntl
import hashlib
import json

from .archive import archive_vasp_result
from .service import AIDBError, _save


def record_vasp_task(service, snapshot):
    """Lock binding immediately and domain when supplied; success requires a locked domain."""
    if not isinstance(snapshot, dict) or set(snapshot) - {'source', 'domain', 'status', 'result_dir'}:
        raise AIDBError('任务快照字段无效', 'needs_clarification')
    source = snapshot.get('source')
    if (not isinstance(source, dict) or set(source) != {'provider', 'task_id'}
            or any(not isinstance(v, str) or not v.strip() or ':' in v for v in source.values())):
        raise AIDBError('任务来源需要明确 provider 与 task_id（不得含冒号）', 'needs_clarification')
    status = snapshot.get('status')
    if status not in ('pending', 'running', 'succeeded', 'failed', 'cancelled', 'unknown'):
        raise AIDBError('任务状态无效', 'needs_clarification')
    domain = snapshot.get('domain')
    if domain is not None and (not isinstance(domain, str) or not domain.strip()):
        raise AIDBError('domain 必须是非空字符串', 'needs_clarification')
    key = hashlib.sha256(json.dumps(source, sort_keys=True).encode()).hexdigest()
    folder = service.root / 'tasks'
    folder.mkdir(parents=True, exist_ok=True)
    with service.binding_guard(), (folder / (key + '.lock')).open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        path = folder / (key + '.json')
        binding = service.binding(writable=True)
        if path.exists():
            saved = json.loads(path.read_text())
            service.binding(saved['binding_id'], writable=True)
            if saved['domain'] is not None and domain is not None and domain != saved['domain']:
                raise AIDBError('任务的研究领域已锁定', 'metadata_conflict')
        else:
            saved = {'source': source, 'domain': None, 'binding_id': binding['binding_id']}
        lock_domain = saved['domain'] is None and domain is not None
        if lock_domain:
            saved['domain'] = domain
        if status == 'succeeded' and saved['domain'] is None:
            raise AIDBError('成功归档前必须明确 domain', 'needs_clarification')
        if not path.exists() or lock_domain:
            _save(path, saved)
        if status != 'succeeded':
            return {'archived': False, 'reason': status}
        result = archive_vasp_result(service, snapshot.get('result_dir'), source_ref=source, domain=saved['domain'])
        return {**result, 'archived': result.get('readback_verified') is True,
                **({'reason': result['status']} if not result.get('readback_verified') else {})}
