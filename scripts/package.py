#!/usr/bin/env python3
"""Build the managed AIDB Linux x86-64 ZIP from compiled code and a scientific environment."""
from importlib import metadata
from io import BytesIO
from pathlib import Path, PurePosixPath
import argparse
import hashlib
import json
import re
import subprocess
import tarfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
AIDB_SOURCE_REVISION = "a4876461835d127a29a7e5dd712d28402cc91164"
FIXED = ("plugin.yaml", "cordis.patch.yml", "lib/index.js", "lib/client.js", "scripts/operate.py",
    "locale/en.json", "locale/zh.json",
    "skills/ai-ready-db/SKILL.md", "skills/ai-ready-db/scripts/aidb_ops.py",
    "skills/ai-ready-db/references/interface-contract.md",
    "skills/ai-ready-db/templates/renaissance_config.yaml")
DEVELOPER_PATH = re.compile(rb"/(?:home|Users)/[^/\s]+/|/mnt/[a-z]/[U]sers/|[A-Za-z]:[\\/]Users[\\/]")

def runtime_bytes(path):
    source=ROOT/path
    if source.is_symlink() or not source.is_file() or not source.resolve().is_relative_to(ROOT):
        raise ValueError("Missing/unsafe runtime resource: "+path)
    content=source.read_bytes()
    if DEVELOPER_PATH.search(content):
        raise ValueError("Developer absolute path in runtime resource: "+path)
    return content

def aidb_source(checkout):
    """Export committed AIDB code and upstream metadata without reading local worktree changes."""
    exported = subprocess.check_output([
        "git", "-C", checkout, "archive", AIDB_SOURCE_REVISION, "ai_ready_db", "pyproject.toml", "README.md",
        "skills/dpa-fine-tuning/scripts/utils/config_extractor.py",
    ])
    source = {}
    with tarfile.open(fileobj=BytesIO(exported)) as archive:
        for member in archive:
            if member.isdir():
                continue
            path = PurePosixPath(member.name)
            if not member.isfile() or path.is_absolute() or ".." in path.parts:
                raise ValueError("Unsafe committed AIDB resource: " + member.name)
            source["runtime/aidb/" + path.as_posix()] = archive.extractfile(member).read()
    if "runtime/aidb/ai_ready_db/cli.py" not in source:
        raise ValueError("AIDB checkout does not contain ai_ready_db/cli.py")
    normalization = "runtime/aidb/ai_ready_db/core/normalization.py"
    before = b"        functional=functional,\n        calculation_type=calculation_type,\n    )\n    tm_set"
    after = before.replace(b"        calculation_type", b"        has_hubbard_u=has_hubbard_u,\n        calculation_type")
    if source[normalization].count(before) != 1:
        raise ValueError("AIDB normalization is missing the expected record ID call")
    source[normalization] = source[normalization].replace(before, after)
    return source


def scientific_dependencies(site_packages):
    """Select wheel-owned files, distributing each dependency's metadata and license with its code."""
    root = Path(site_packages).resolve(strict=True)
    files = set()
    versions = {}
    for distribution in metadata.distributions(path=[str(root)]):
        name = distribution.metadata["Name"]
        if not name or not distribution.files:
            raise ValueError("Incomplete distribution metadata in scientific site-packages")
        versions[name] = distribution.version
        for entry in distribution.files:
            path = PurePosixPath(entry.as_posix())
            if path.is_absolute() or ".." in path.parts or "__pycache__" in path.parts:
                continue
            if path.suffix in {".pyc", ".pth"} or path.name == "direct_url.json":
                continue
            source = root.joinpath(*path.parts)
            if not source.is_file() or source.is_symlink() or not source.resolve().is_relative_to(root):
                raise ValueError("Missing or unsafe installed scientific resource: " + path.as_posix())
            files.add(path)
    installed = {name.lower() for name in versions}
    if not {"ase", "pymatgen", "numpy", "sqlalchemy", "h5py", "pyyaml"} <= installed:
        raise ValueError("Supply the tested CPython 3.12 Linux x86-64 scientific environment")
    if not any(".cpython-312-x86_64-linux-gnu.so" in path.name for path in files):
        raise ValueError("Scientific environment must include CPython 3.12 Linux x86-64 extensions")
    return versions, {"runtime/site-packages/" + path.as_posix(): root.joinpath(*path.parts) for path in files}


def package(destination, checkout, site_packages):
    payload={name:runtime_bytes(name) for name in FIXED}
    for source in sorted((ROOT/"python/aidb_plugin").glob("*.py")):
        relative=source.relative_to(ROOT).as_posix()
        payload[relative]=runtime_bytes(relative)
    payload["README.md"]=runtime_bytes("release/README.md")
    metadata=json.loads(runtime_bytes("package.json"))
    metadata.pop("scripts",None)
    payload["package.json"]=(json.dumps(metadata,indent=2)+"\n").encode()
    provenance=json.loads((ROOT/"docs/source-fingerprints.json").read_text())
    source = aidb_source(checkout)
    versions, dependencies = scientific_dependencies(site_packages)
    provenance["managed_release_runtime"] = {
        "aidb_source_revision": AIDB_SOURCE_REVISION,
        "aidb_source_patches": ["Pass the normalized has_hubbard_u value to generate_record_id"],
        "platform": "linux-x86_64",
        "python": "3.12",
        "distributions": versions,
    }
    payload.update(source)
    payload["PROVENANCE.json"]=(json.dumps(provenance,indent=2,sort_keys=True)+"\n").encode()
    if not payload["lib/client.js"].lstrip().startswith(b"window.__ModuleLoader__.load"):
        raise ValueError("Client must be the official compiled ModuleLoader factory; build first")
    if b"sourceMappingURL" in payload["lib/client.js"]:
        raise ValueError("Client references development maps; rebuild without source maps")
    for name,content in payload.items():
        if DEVELOPER_PATH.search(content):raise ValueError("Developer path in "+name)
    target=Path(destination).expanduser().absolute()
    if target.exists():raise ValueError("Output already exists; select a new candidate path: "+str(target))
    target.parent.mkdir(parents=True,exist_ok=True)
    hashes = {}
    with zipfile.ZipFile(target,"x",compression=zipfile.ZIP_DEFLATED,compresslevel=6) as archive:
        def write(name, content):
            entry = zipfile.ZipInfo(name, date_time=(2026,1,1,0,0,0))
            entry.compress_type=zipfile.ZIP_DEFLATED
            entry.create_system=3
            entry.external_attr=0o100644<<16
            archive.writestr(entry, content, compresslevel=6)

        for name in sorted(payload.keys() | dependencies.keys()):
            content = payload[name] if name in payload else dependencies[name].read_bytes()
            hashes[name] = hashlib.sha256(content).hexdigest()
            write(name, content)
        write("PAYLOAD.sha256.json", (json.dumps(hashes, indent=2, sort_keys=True) + "\n").encode())
    with target.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    print(json.dumps({"file":str(target),"bytes":target.stat().st_size,
        "files":len(hashes)+1,"sha256":digest}))

if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination",help="New ZIP output path; compile first with scripts/build.mjs")
    parser.add_argument("--aidb-source", required=True, help="AIDB Git checkout; only committed files are exported")
    parser.add_argument("--site-packages", required=True, help="Tested CPython 3.12 Linux x86-64 scientific site-packages")
    options=parser.parse_args()
    try:package(options.destination, options.aidb_source, options.site_packages)
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:parser.exit(1,str(exc)+"\n")
