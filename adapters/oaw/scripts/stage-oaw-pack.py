#!/usr/bin/env python3
"""Stage adapters/oaw + untouched repo core into a self-contained OAW Pack directory.

Usage:
  # Option 1: Stage using an upstream Ai-ready_Database git checkout (reuses scripts/package.py):
  python3 adapters/oaw/scripts/stage-oaw-pack.py /path/to/output/aidb --aidb-source /path/to/Ai-ready_Database

  # Option 2: Stage using a verified release tarball (aidb-dsh-plugin-*.tgz) for runtime/aidb/:
  python3 adapters/oaw/scripts/stage-oaw-pack.py /path/to/output/aidb --release-tgz /path/to/aidb-dsh-plugin-0.1.3-linux-x64.tgz
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import shutil
import sys
import tarfile

OAW_ADAPTER_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = OAW_ADAPTER_ROOT.parents[1]


def _copy_runtime_from_checkout(core_dir: Path, checkout: Path) -> None:
    sys.path.insert(0, str(REPO_ROOT / "scripts"))
    from package import AIDB_SOURCE_REVISION, aidb_source  # type: ignore[import-not-found]

    exported = aidb_source(str(checkout))
    for rel_path, data in exported.items():
        target = core_dir / rel_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)

    provenance = json.loads((REPO_ROOT / "docs" / "source-fingerprints.json").read_text(encoding="utf-8"))
    provenance["portable_runtime"] = {
        "aidb_revision": AIDB_SOURCE_REVISION,
        "patches": ["Pass has_hubbard_u to generate_record_id"],
        "platform": "linux-x86_64",
        "python_abi": "cp312",
        "scientific_dependencies": "requirements-science.lock",
    }
    (core_dir / "PROVENANCE.json").write_text(
        json.dumps(provenance, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )


def _copy_runtime_from_tgz(core_dir: Path, tgz_path: Path) -> None:
    with tarfile.open(tgz_path, "r:gz") as archive:
        for member in archive.getmembers():
            if not member.isfile():
                continue
            if member.name == "package/PROVENANCE.json":
                target = core_dir / "PROVENANCE.json"
            elif member.name.startswith("package/runtime/aidb/"):
                rel = member.name.removeprefix("package/")
                target = core_dir / rel
            else:
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            extracted = archive.extractfile(member)
            if extracted is not None:
                target.write_bytes(extracted.read())


def stage(destination: Path, *, aidb_source: Path | None, release_tgz: Path | None) -> dict[str, object]:
    if bool(aidb_source) == bool(release_tgz):
        raise ValueError("Provide exactly one of --aidb-source or --release-tgz")

    destination = destination.resolve()
    if destination.exists():
        shutil.rmtree(destination)

    shutil.copytree(
        OAW_ADAPTER_ROOT,
        destination,
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "node_modules", "dist", "scripts"),
    )

    core_dir = destination / "src" / "oaw_aidb" / "core"
    core_dir.mkdir(parents=True, exist_ok=True)

    shutil.copytree(
        REPO_ROOT / "python",
        core_dir / "python",
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
    )
    (core_dir / "scripts").mkdir(parents=True, exist_ok=True)
    shutil.copy2(REPO_ROOT / "scripts" / "operate.py", core_dir / "scripts" / "operate.py")
    shutil.copytree(
        REPO_ROOT / "skills",
        core_dir / "skills",
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
    )
    shutil.copy2(
        REPO_ROOT / "release" / "requirements-science.lock",
        core_dir / "requirements-science.lock",
    )

    if aidb_source is not None:
        _copy_runtime_from_checkout(core_dir, aidb_source)
    elif release_tgz is not None:
        _copy_runtime_from_tgz(core_dir, release_tgz)

    cli_py = core_dir / "runtime" / "aidb" / "ai_ready_db" / "cli.py"
    if not cli_py.is_file():
        raise RuntimeError(f"Staged runtime/aidb is incomplete; missing {cli_py}")

    file_count = sum(1 for p in destination.rglob("*") if p.is_file())
    sha = hashlib.sha256((core_dir / "scripts" / "operate.py").read_bytes()).hexdigest()[:16]
    return {"destination": str(destination), "files": file_count, "operate_sha256_prefix": sha}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path, help="Output directory for the staged OAW Pack")
    parser.add_argument("--aidb-source", type=Path, default=None, help="Path to Ai-ready_Database git checkout")
    parser.add_argument("--release-tgz", type=Path, default=None, help="Path to aidb-dsh-plugin-*.tgz release archive")
    args = parser.parse_args()
    summary = stage(args.destination, aidb_source=args.aidb_source, release_tgz=args.release_tgz)
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
