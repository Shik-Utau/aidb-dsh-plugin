#!/usr/bin/env python3
"""Structured host adapter. stdin envelope is host-owned, never direct model JSON."""
import json
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"python"))
from aidb_plugin.operations import execute, managed_import_paths

def main():
    try:
        raw=sys.stdin.read(1024*1024+1)
        if len(raw)>1024*1024: raise ValueError("Operation request exceeds 1 MiB")
        request=json.loads(raw)
        runtime = request.get("runtime", {})
        sys.path[1:1] = managed_import_paths(runtime.get("aidb_root"))
        result=execute(request["operation"],request.get("args",{}),request.get("trusted_context",{}),runtime)
    except (ImportError, OSError, RuntimeError) as exc:
        result={"status":"needs_configuration","capability":"base","message":str(exc),"repair":"按照随包 README.md 修复 Python 3.12 科学环境或重新安装插件"}
    except (ValueError,KeyError,TypeError) as exc:
        result={"status":"needs_clarification","message":str(exc)}
    print(json.dumps(result,ensure_ascii=False,allow_nan=False))
    return 0

if __name__=="__main__": raise SystemExit(main())
