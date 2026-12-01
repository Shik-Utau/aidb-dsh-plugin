#!/usr/bin/env python3
"""Run the real public operation loop from a fresh extracted release, never the worktree."""
import argparse
import base64
import hashlib
from io import BytesIO
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import zipfile

parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument("archive")
parser.add_argument("destination",help="New evidence directory (must not exist)")
options=parser.parse_args()
base=Path(options.destination).absolute()
base.mkdir(parents=True,exist_ok=False)
runtime={"aidb_root":os.environ["AIDB_TEST_ROOT"],"python":os.environ["AIDB_TEST_PYTHON"]}
fixtures=Path(os.environ["AIDB_VASP_FIXTURES"])
package=base/"unpacked-aidb"
with zipfile.ZipFile(options.archive) as bundle:bundle.extractall(package)
hashes=json.loads((package/"PAYLOAD.sha256.json").read_text())
assert all(hashlib.sha256((package/name).read_bytes()).hexdigest()==digest for name,digest in hashes.items())
workspace=base/"workspace"
workspace.mkdir()
context={"session_id":"release-primary","workspace":str(workspace)}
receipts=[]
def call(operation,args=None,owner=None):
    request={"operation":operation,"args":args or {},"trusted_context":owner or context,"runtime":runtime}
    proc=subprocess.run([runtime["python"],"-B",str(package/"scripts/operate.py")],input=json.dumps(request),
        text=True,capture_output=True,cwd=workspace,check=True,timeout=180)
    value=json.loads(proc.stdout)
    receipts.append({"operation":operation,"args":args or {},"context":owner or context,"value":value})
    return value
def config(name):
    path=workspace/(name+".yaml")
    path.write_text("ase_sqlite: {path: "+name+".db, json_sidecar_path: "+name+".json}\n")
    # Existing empty workspace construction is explicit test setup, never production.
    from ase.db import connect
    with connect(str(workspace/(name+".db"))) as db:db.count()
    (workspace/(name+".json")).write_text('{"records":{}}')
    return path
binding=call("bind",{"config_path":str(config("library"))})
assert binding["status"]=="bound",binding
assert binding["runtime"]["skill_script"]==str(package/"skills/ai-ready-db/scripts/aidb_ops.py")
assert binding["runtime"]["aidb_root"]==runtime["aidb_root"]
assert binding["runtime"]["python"]==runtime["python"]
empty=call("query",{"conditions":{"has_forces":True}})
assert empty["status"]=="complete" and empty["outcome"]=="zero_hits" and empty["matched_count"]==0,empty
raw_hashes={}
for sample in ("si-pbe-relax","nacl-static"):
    shutil.copytree(fixtures/sample,workspace/sample)
    for source in (fixtures/sample).iterdir():
        if source.is_file():raw_hashes[sample+"/"+source.name]=hashlib.sha256(source.read_bytes()).hexdigest()
saved=call("archive",{"directory":"si-pbe-relax"})
assert saved["status"]=="saved" and saved["readback_verified"],saved
assert saved["record_id"]=="97bb8f08332f083a0ba0de2c7aa26693",saved
query=call("query",{"conditions":{"has_forces":True}})
assert query["matched_count"]==1,query
detail=call("detail",{"result_id":query["result_id"],"index":1})
assert detail["status"]=="complete",detail
record=call("result",{"result_id":detail["result_id"]})["records"][0]
assert record["record_id"]==saved["record_id"]
assert record["energy"]==-43.38227814 and len(record["structure"]["sites"])==8,record
duplicate=call("archive",{"directory":"si-pbe-relax"})
assert duplicate["status"]=="existing" and duplicate["readback_verified"] and duplicate["record_id"]==saved["record_id"],duplicate
exported=call("export",{"result_id":query["result_id"],"index":1,"formats":["extxyz","extxyz","html"]})
assert exported["status"]=="complete" and len(exported["files"])==3,exported
files=[]
for file in exported["files"]:
    chunks=[]
    offset=0
    while True:
        part=call("export_file",{"export_id":exported["export_id"],"record_id":saved["record_id"],"file_id":file["file_id"],"offset":offset})
        assert part["status"]=="complete",part
        chunks.append(base64.b64decode(part["base64"]))
        if part["next_offset"] is None:break
        offset=part["next_offset"]
    content=b"".join(chunks)
    assert len(content)==file["bytes"] and hashlib.sha256(content).hexdigest()==file["sha256"]
    (base/file["filename"]).write_bytes(content)
    files.append(file)
from ase.io import read
ext=next(f for f in files if f["format"]=="extxyz")
atoms=read(str(base/ext["filename"]),format="extxyz")
assert len(atoms)==8 and abs(atoms.get_potential_energy()+43.38227814)<1e-7
poscar=next(f for f in files if f["format"]=="poscar")
pos=read(str(base/poscar["filename"]),format="vasp")
import numpy as np
assert len(pos)==8 and np.allclose(atoms.cell,pos.cell) and np.allclose(atoms.positions,pos.positions)
assert np.allclose(atoms.get_forces(),record["forces"])
# Browser-requested/native-saved claims are left to actual host/browser evidence.
refresh=call("export_receipt",{"export_id":exported["export_id"],"record_id":saved["record_id"]})
assert refresh["files"]==exported["files"]
assert call("result",{"result_id":query["result_id"],"summary":True})["total"]==1
other={"session_id":"release-other","workspace":str(workspace)}
assert call("bind",{"config_path":str(workspace/"library.yaml")},other)["status"]=="bound"
assert call("result",{"result_id":query["result_id"]},other)["status"]=="not_found"
assert call("export_receipt",{"export_id":exported["export_id"],"record_id":saved["record_id"]},other)["status"]=="not_found"
# Deliberately omitted file is a controlled temporary fixture fault.
repair=(workspace/"nacl-static/OUTCAR.gz").read_bytes()
(workspace/"nacl-static/OUTCAR.gz").unlink()
partial=call("archive_batch",{"directories":["si-pbe-relax","nacl-static"]})
assert partial["status"]=="partial" and partial["summary"]["existing"]==1 and partial["summary"]["failed"]==1,partial
(workspace/"nacl-static/OUTCAR.gz").write_bytes(repair)
retry=call("archive_batch_retry",{"batch_id":partial["batch_id"],"indices":[2]})
assert retry["status"]=="complete" and retry["batch_id"]==partial["batch_id"],retry
assert retry["items"][0]==partial["items"][0]
assert retry["items"][1]["attempt_count"]==2 and retry["unique_verified_record_count"]==2,retry
count=call("query",{"conditions":{"has_forces":True}})
assert count["matched_count"]==2,count
assert call("archive_batch_receipt",{"batch_id":partial["batch_id"]})["status"]=="complete"
with sqlite3.connect("file:"+str(workspace/"library.db")+"?mode=ro",uri=True) as connection:
    assert connection.execute("select count(*) from systems").fetchone()[0]==2
sidecar=json.loads((workspace/"library.json").read_text())
assert len(sidecar["records"])==2
for name,digest in raw_hashes.items():assert hashlib.sha256((workspace/name).read_bytes()).hexdigest()==digest
call("bind",{"config_path":str(config("switched"))})
for operation,args in (
    ("result",{"result_id":query["result_id"]}),
    ("export_receipt",{"export_id":exported["export_id"],"record_id":saved["record_id"]}),
    ("archive_batch_receipt",{"batch_id":partial["batch_id"]})):
    assert call(operation,args)["status"]=="stale_binding"
report={"zip_sha256":hashlib.sha256(Path(options.archive).read_bytes()).hexdigest(),
    "package":str(package),"runtime":binding["runtime"],"payload_files":len(hashes)+1,
    "record_id":saved["record_id"],"energy":record["energy"],"atoms":len(atoms),
    "batch_id":partial["batch_id"],"records_after_retry":2,"raw_file_hashes":raw_hashes,
    "files":files,"checks":["empty query","real paired archive","fresh detail",
    "duplicate existing","three exact-byte exports","independent ASE readback",
    "refresh receipts","session isolation","partial batch repair and explicit retry",
    "two actual SQLite and sidecar records","unchanged raw files","rebind expiration"]}
(base/"public-operation-report.json").write_text(json.dumps(report,indent=2))
(base/"public-operation-receipts.json").write_text(json.dumps(receipts,indent=2))
print(json.dumps(report,indent=2))
