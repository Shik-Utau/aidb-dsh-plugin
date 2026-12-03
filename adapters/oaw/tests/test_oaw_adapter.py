"""Adapter tests for adapters/oaw (runs cleanly with or without open_agent_world installed)."""
from __future__ import annotations

import importlib.util
from pathlib import Path
import sys
import unittest

OAW_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = OAW_ROOT.parents[1]
sys.path.insert(0, str(OAW_ROOT / "src"))


class OawAdapterLayoutTests(unittest.TestCase):
    def test_pack_manifest_and_frontend_files_present(self) -> None:
        for rel in (
            "oaw.pack.toml",
            "pyproject.toml",
            "requirements-base.txt",
            "frontend/plugin.json",
            "frontend/package.json",
            "frontend/build.mjs",
            "frontend/index.tsx",
            "scripts/stage-oaw-pack.py",
        ):
            self.assertTrue((OAW_ROOT / rel).is_file(), f"Missing {rel}")

    def test_schemas_cover_all_twelve_tools(self) -> None:
        if importlib.util.find_spec("pydantic") is None:
            self.skipTest("pydantic not installed in this environment")
        from oaw_aidb import schemas

        expected = (
            "BindInput",
            "QueryInput",
            "ResultInput",
            "DetailInput",
            "ArchiveVaspInput",
            "ArchiveBatchInput",
            "ArchiveBatchReceiptInput",
            "ArchiveBatchRetryInput",
            "RecordVaspTaskInput",
            "ExportInput",
            "PrepareFinetuneInput",
            "ConfirmFinetuneInput",
        )
        for name in expected:
            self.assertTrue(hasattr(schemas, name), f"Missing schema {name}")

    def test_runner_discovers_repo_root_core(self) -> None:
        if importlib.util.find_spec("open_agent_world") is None:
            self.skipTest("open_agent_world host SDK not installed in this environment")
        from oaw_aidb import create_plugin, runner

        plugin = create_plugin()
        self.assertEqual(plugin.descriptor.id, "science.aidb")
        self.assertEqual(runner.CORE_ROOT, REPO_ROOT)
        self.assertEqual(runner.OPERATE_SCRIPT, REPO_ROOT / "scripts" / "operate.py")


if __name__ == "__main__":
    unittest.main()
