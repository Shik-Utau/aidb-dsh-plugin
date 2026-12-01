"""Persist bounded export receipts and authorize exact file bytes for the current binding."""
import base64
import hashlib
import json
import re
import shutil
from uuid import uuid4
from aidb_plugin.service import AIDBError, _save
from aidb_plugin.exports import export_record

MAX_FILE_BYTES=32*1024*1024
MAX_EXPORT_BYTES=64*1024*1024
MAX_RECEIPTS=32
MAX_STORED_BYTES=256*1024*1024


def storage_root(service):
    root=service.root/'exports'
    if service.root.resolve()!=service.root or root.resolve()!=root:
        raise AIDBError('导出存储范围已改变','not_found')
    return root


def generate(service, args, record_id, parent_session_id=None):
    formats=args.get('formats')
    if not isinstance(formats,list) or not formats or any(not isinstance(fmt,str) for fmt in formats):
        raise AIDBError('请明确请求 extxyz、poscar、html 或 temperature 格式','needs_clarification')
    if set(formats)-{'extxyz','poscar','html','temperature'}:
        raise AIDBError('不支持请求的导出格式','unsupported')
    formats=list(dict.fromkeys(formats+(['poscar','html'] if 'extxyz' in formats else [])))
    expected=args.get('binding_id')
    if args.get('result_id') is not None:
        selected_binding=service.result(args['result_id'])['binding_id']
        if expected is not None and expected!=selected_binding:
            raise AIDBError('此选择的数据库绑定不一致','stale_binding')
        expected=selected_binding
    detail=service.detail(record_id,binding_id=expected)
    files,issues=export_record(detail['record'],formats)
    # Unknown scientific MIME types preserve the canonical POSCAR/EXTXYZ names in dsh fileActions.
    for fmt,item in files.items():
        if fmt in ('poscar','extxyz'): item['media_type']='chemical/x-vasp-poscar' if fmt=='poscar' else 'chemical/x-extxyz'
    issues={fmt:str(message)[:2000] for fmt,message in issues.items()}
    export_id=uuid4().hex
    directory=storage_root(service)/export_id
    directory.mkdir(parents=True)
    items=[]
    try:
        total=0
        for fmt,value in files.items():
            content=value['content'].encode('utf-8')
            if len(content)>MAX_FILE_BYTES or total+len(content)>MAX_EXPORT_BYTES:
                issues[fmt]='导出文件超过交付大小上限'
                continue
            file_id=uuid4().hex
            try:
                (directory/file_id).write_bytes(content)
            except OSError as exc:
                issues[fmt]='文件生成失败：'+str(exc)[:1800]
                (directory/file_id).unlink(missing_ok=True)
                continue
            total+=len(content)
            items.append({'file_id':file_id,'format':fmt,'filename':value['filename'],
                          'media_type':value['media_type'],'bytes':len(content),
                          'sha256':hashlib.sha256(content).hexdigest(),'record_id':record_id})
        receipt={'kind':'aidb_export','status':'partial' if items and issues else 'complete' if items else 'unavailable',
                 'session_id':service.session_id,'workspace':str(service.workspace),'binding_id':detail['binding_id'],
                 'parent_session_id':parent_session_id,'export_id':export_id,'record_id':record_id,'fresh_read':True,
                 'requested_formats':formats,'files':items,'issues':issues,'delivery_status':'generated',
                 'training_suitability':'not_assessed; EXTXYZ admission checks labels, not convergence or fitness'}
        service.binding(detail['binding_id'])
        if len(json.dumps(receipt,ensure_ascii=False).encode())>32768: raise AIDBError('导出回执超过上限','unavailable')
        _save(directory/'receipt.json',receipt)
        # Oldest receipt sets expire together with their file bytes.
        roots=sorted((d for d in directory.parent.iterdir() if d.is_dir() and not d.is_symlink() and (d/'receipt.json').is_file()),key=lambda d:d.stat().st_mtime,reverse=True)
        stored=0
        for index,folder in enumerate(roots):
            size=sum(f.stat().st_size for f in folder.iterdir() if f.is_file() and not f.is_symlink())
            stored+=size
            if index>=MAX_RECEIPTS or stored>MAX_STORED_BYTES: shutil.rmtree(folder)
        return public_receipt(receipt)
    except Exception:
        shutil.rmtree(directory)
        raise


def public_receipt(value):
    return {key:item for key,item in value.items() if key!='workspace'}


def receipt(service,args):
    export_id=args.get('export_id')
    if not isinstance(export_id,str) or not re.fullmatch('[a-f0-9]{32}',export_id):
        raise AIDBError('无效的导出引用','not_found')
    directory=storage_root(service)/export_id
    try:
        if directory.is_symlink() or (directory/'receipt.json').is_symlink(): raise FileNotFoundError
        if (directory/'receipt.json').stat().st_size>32768: raise ValueError('导出回执超过上限')
        value=json.loads((directory/'receipt.json').read_text())
    except FileNotFoundError: raise AIDBError('导出已过期或不存在','not_found') from None
    if (value.get('session_id')!=service.session_id or value.get('workspace')!=str(service.workspace)
            or value.get('export_id')!=export_id or value.get('record_id')!=args.get('record_id')):
        raise AIDBError('导出不属于当前会话、工作区和记录','not_found')
    service.binding(value['binding_id'])
    return value,directory


def read_receipt(service,args):
    value,_=receipt(service,args)
    return public_receipt(value)


def read_file(service,args):
    value,directory=receipt(service,args)
    matches=[f for f in value['files'] if f['file_id']==args.get('file_id') and f['record_id']==args.get('record_id')]
    if len(matches)!=1: raise AIDBError('文件不属于此导出和记录','not_found')
    item=matches[0]
    if not re.fullmatch('[a-f0-9]{32}',item['file_id']): raise AIDBError('文件引用无效','not_found')
    path=directory/item['file_id']
    if path.is_symlink() or not path.is_file(): raise AIDBError('文件已不可用','unavailable')
    if path.stat().st_size!=item['bytes'] or item['bytes']>MAX_FILE_BYTES: raise AIDBError('文件大小不匹配','incomplete')
    content=path.read_bytes()
    if hashlib.sha256(content).hexdigest()!=item['sha256']: raise AIDBError('文件指纹不匹配','incomplete')
    offset=args.get('offset',0)
    if type(offset) is not int or not 0<=offset<=len(content): raise AIDBError('无效文件分页','needs_clarification')
    end=min(offset+65536,len(content))
    service.binding(value['binding_id'])
    return {'status':'complete','kind':'aidb_export_file','session_id':service.session_id,
            'binding_id':value['binding_id'],'export_id':value['export_id'],**item,'offset':offset,
            'base64':base64.b64encode(content[offset:end]).decode(),'next_offset':end if end<len(content) else None}
