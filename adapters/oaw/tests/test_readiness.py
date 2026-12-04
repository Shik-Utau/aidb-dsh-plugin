"""Exercise the status action and tools registered with the OAW SDK."""
from __future__ import annotations

import asyncio
import hashlib
from importlib.util import find_spec
import json
import os
from pathlib import Path
import shutil
import sqlite3
import sys
from tempfile import TemporaryDirectory
from threading import Event
import unittest
from unittest.mock import patch

from test_oaw_adapter import REPO_ROOT

if find_spec("open_agent_world") is None or find_spec("pydantic") is None:
    raise unittest.SkipTest("The OAW host SDK and Pydantic are required.")

from open_agent_world.plugin_api import NodeResourceContext, ResourceValidationError
from oaw_aidb import create_plugin, runner


class Registration:
    def __init__(self):
        self.tools = {}

    def register_asset(self, asset):
        pass

    def register_capability(self, definition, invoke):
        self.tools[definition.tool_name] = (definition, invoke)

    def register_node_type(self, definition):
        self.actions = definition.resource_actions

    def register_relationship(self, definition):
        pass

    def register_pack(self, definition):
        pass


class ReadinessTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.resource = NodeResourceContext("test-card", self.root / "managed", Event())
        self.resource.storage_path.mkdir()
        env = {
            key: value for key, value in os.environ.items()
            if not key.startswith(("OAW_AIDB_", "AI_READY_DB_"))
        }
        self.enterContext(patch.dict(os.environ, env, clear=True))
        self.registration = Registration()
        create_plugin().register(self.registration)

    async def node_resource_action(self, capability, action, arguments):
        return self.registration.actions[action].handler(self.resource, arguments)

    def tool(self, name, arguments):
        invoke = self.registration.tools[name][1]
        return asyncio.run(invoke(self, object(), arguments))

    def status(self):
        return self.registration.actions["status"].handler(self.resource, {})

    def configure(self, **config):
        (self.resource.storage_path / "runtime.json").write_text(json.dumps(config))

    def scientific_runtime(self, *, finetune=False):
        python = sys.executable if sys.version_info[:2] == (3, 12) else shutil.which("python3.12")
        if python is None:
            self.skipTest("The scientific runtime requires Python 3.12.")
        source = self.root / "private-runtime"
        modules = {
            "numpy.py": "", "ase.py": "", "h5py.py": "", "sqlalchemy.py": "",
            "yaml.py": "from json import loads as safe_load",
            "pymatgen/core.py": (
                "Element = str\n"
                "class Composition(dict):\n"
                "    valid = True\n"
                "    def __init__(self, formula): super().__init__({formula: 1})\n"
            ),
            "pymatgen/io/vasp/outputs.py": "Vasprun = Outcar = object",
            "ai_ready_db/__init__.py": "",
            "ai_ready_db/cli.py": "",
            "ai_ready_db/config.py": "import json\ndef load_config(path): return json.loads(path.read_text())",
            "ai_ready_db/core/normalization.py": "normalize_json_record = object",
            "ai_ready_db/ai_ready_db_Renaissance/local/local_workspace.py": (
                "class LocalASEWorkspace:\n"
                "    def __init__(self, config): pass\n"
                "    def select_records(self, conditions): return []\n"
            ),
            "skills/dpa-fine-tuning/scripts/utils/config_extractor.py": "",
        }
        if finetune:
            modules.update({"dpdata.py": "", "torch.py": "", "deepmd/pt/utils/dataloader.py": ""})
        for name, contents in modules.items():
            path = source / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(contents)
        return {"python": python, "aidb_root": str(source)}

    def database(self, rows=0):
        config = self.root / "private database.yaml"
        database = config.with_name("private-data.sqlite")
        database.with_suffix(".json").write_text("{}")
        with sqlite3.connect(database) as connection:
            connection.execute("CREATE TABLE systems (id INTEGER PRIMARY KEY)")
            connection.executemany("INSERT INTO systems VALUES (?)", ((i,) for i in range(rows)))
        config.write_text(json.dumps({
            "ase_sqlite": {"path": database.name, "json_sidecar_path": database.with_suffix(".json").name}
        }))
        return config

    def missing(self, summary, group):
        return {reason["code"] for reason in summary["readiness"][group]["missing"]}

    def test_agent_can_inspect_card_without_a_config_path(self):
        private_path = str(self.root / "private" / "missing-python")
        self.configure(python=private_path)

        status = self.status()
        self.assertEqual(self.tool("aidb_bind", {}), status)
        self.assertEqual(status["binding"]["status"], "unbound")
        self.assertFalse(status["binding"]["default_bound"])
        self.assertIsNone(status["binding"]["record_count"])
        for group in ("read", "archive", "finetune"):
            with self.subTest(group=group):
                self.assertFalse(status["readiness"][group]["ready"])
                self.assertIn(
                    "python_unavailable",
                    {reason["code"] for reason in status["readiness"][group]["missing"]},
                )
        self.assertNotIn(str(self.root), json.dumps(status))

    def test_default_database_is_queryable_without_a_path_and_stays_read_only(self):
        config = self.database(rows=3)
        self.configure(**self.scientific_runtime(), default_config_path=str(config))

        status = self.tool("aidb_bind", {})
        self.assertEqual(status["binding"]["status"], "default_available")
        self.assertFalse(status["binding"]["default_bound"])
        self.assertEqual(status["binding"]["record_count"], 3)
        self.assertTrue(status["readiness"]["read"]["ready"])
        self.assertFalse((self.resource.storage_path / ".aidb-sessions").exists())
        self.assertEqual(self.missing(status, "archive"), {"binding_read_only"})
        self.assertEqual(self.missing(status, "finetune"), {
            "binding_required", "finetune_dependencies_unavailable", "checkpoint_missing", "branch_missing",
        })

        query = self.tool("aidb_query", {"conditions": {"formula": "Si"}})
        self.assertEqual(query["status"], "complete")
        self.assertEqual(query["matched_count"], 0)
        self.assertEqual(query["binding"]["binding_id"], query["binding_id"])
        self.assertTrue(query["binding"]["default_bound"])
        self.assertFalse(query["binding"]["writable"])
        self.assertEqual(query["binding"]["record_count"], 3)
        self.assertEqual(query["binding"], self.status()["binding"])
        self.assertNotIn(str(self.root), json.dumps(query))

        self.configure(python=sys.executable)
        after_reset = self.status()["binding"]
        self.assertEqual(after_reset["binding_id"], query["binding_id"])
        self.assertFalse(after_reset["default_bound"])
        self.assertTrue(after_reset["read_only"])

    def test_explicit_bind_retains_result_and_enables_archive_and_finetune(self):
        config = self.database(rows=2)
        checkpoint = self.root / "private-model.pt"
        checkpoint.write_bytes(b"fixture checkpoint")
        self.configure(
            **self.scientific_runtime(finetune=True),
            default_config_path=str(config),
            finetune_checkpoint=str(checkpoint),
            finetune_branch="Materials",
        )
        result = self.tool("aidb_bind", {"config_path": str(config)})
        self.assertEqual(result["status"], "bound")
        self.assertEqual(result["session_id"], "oaw:test-card")
        self.assertEqual(result["binding"]["binding_id"], result["binding_id"])
        self.assertTrue(result["binding"]["default_bound"])
        self.assertTrue(result["binding"]["writable"])
        self.assertEqual(result["binding"]["record_count"], 2)
        self.assertIn("config_path", result["runtime"])
        self.assertNotIn(str(self.root), json.dumps(result))
        self.assertNotIn(str(REPO_ROOT), json.dumps(result))
        for group in ("read", "archive", "finetune"):
            self.assertEqual(result["readiness"][group], {"ready": True, "missing": []})

        with sqlite3.connect(config.with_name("private-data.sqlite")) as connection:
            connection.execute("INSERT INTO systems VALUES (3)")
        self.assertEqual(self.status()["binding"]["record_count"], 3)
        session_hash = hashlib.sha256(b"oaw:test-card").hexdigest()
        output = self.resource.storage_path / ".aidb-sessions" / session_hash / "finetune-data"
        output.touch()
        checkpoint.write_bytes(b"")
        self.assertEqual(self.missing(self.status(), "finetune"), {
            "checkpoint_unavailable", "finetune_output_unavailable",
        })
        config.write_text("{}")
        stale = self.status()
        self.assertEqual(stale["binding"]["status"], "stale")
        self.assertEqual(self.missing(stale, "read"), {"binding_stale"})

    def test_unavailable_workspace_and_checkpoint_report_structured_reasons(self):
        config = self.database()
        self.configure(
            **self.scientific_runtime(finetune=True),
            default_config_path=str(config),
            workspace_root=str(config / "workspace"),
            finetune_checkpoint=str(self.root / "missing-model.pt"),
            finetune_branch="Materials",
        )
        status = self.status()
        self.assertEqual(self.missing(status, "read"), {"workspace_unavailable"})
        self.assertIn("workspace_unavailable", self.missing(status, "archive"))
        self.assertIn("checkpoint_unavailable", self.missing(status, "finetune"))
        self.assertIn(
            {"code": "workspace_unavailable", "field": "workspace_root",
             "message": "The card workspace cannot store session data."},
            status["readiness"]["read"]["missing"],
        )
        failure = self.tool("aidb_query", {"conditions": {"formula": "Si"}})
        self.assertEqual(failure["status"], "needs_configuration")
        self.assertNotIn(str(self.root), json.dumps(failure))

    def test_existing_tool_arguments_and_response_fields_are_preserved(self):
        calls = {
            "aidb_bind": ("bind", {"config_path": "/operator/db.yaml"}),
            "aidb_query": ("query", {"conditions": {"formula": "Si"}}),
            "aidb_result": ("result", {"result_id": "result-1"}),
            "aidb_detail": ("detail", {"record_id": "record-1"}),
            "aidb_export": ("export", {"record_id": "record-1", "formats": ["extxyz"]}),
            "aidb_archive_vasp": ("archive", {"directory": "run-1"}),
            "aidb_archive_batch": ("archive_batch", {"directories": ["run-1"]}),
            "aidb_archive_batch_receipt": ("archive_batch_receipt", {}),
            "aidb_archive_batch_retry": ("archive_batch_retry", {"batch_id": "batch-1"}),
            "aidb_record_vasp_task": ("record_vasp_task", {"task_snapshot": {"status": "pending"}}),
            "aidb_prepare_finetune": ("prepare_finetune", {"domain": "Si", "model": "/operator/model.pt"}),
            "aidb_confirm_finetune": ("confirm_finetune", {"plan_id": "plan-1"}),
        }
        self.assertEqual(set(self.registration.tools), set(calls))
        core_response = {"status": "complete", "kind": "core-result", "data": {"id": "opaque", "value": 1}}
        with patch.object(runner, "_run_operation", return_value=core_response) as execute:
            for tool, (operation, arguments) in calls.items():
                with self.subTest(tool=tool):
                    response = self.tool(tool, arguments)
                    _, actual_op, passed, *_ = execute.call_args.args
                    self.assertEqual(actual_op, operation)
                    self.assertTrue(arguments.items() <= passed.items())
                    if operation == "result":
                        self.assertTrue(passed["summary"])
                    self.assertEqual({key: response[key] for key in core_response}, core_response)
                    self.assertEqual(set(response["readiness"]), {"read", "archive", "finetune"})

    def test_nested_results_and_diagnostics_hide_paths_and_keep_relative_references(self):
        workspace = self.resource.storage_path
        private = self.root / "private source"
        original = {
            "status": "complete",
            "items": [{"record_id": "one", "directory": str(workspace / "runs" / "one")}],
            "message": f'Unable to read "{private / "db.yaml"}" at /other/host/location.',
            "diagnostic": f"文件路径{private / 'db.yaml'} changed",
            "artifacts": [{"path": str(private / "db.yaml"), "size": 42}],
            "uri": "https://example.org/record/one",
            "uri_with_path": "https://example.org/view?file=/operator/private/db.yaml",
            "path_keys": {"/operator/private/a": 1, "/operator/private/b": 2},
            "unit": "eV/Angstrom",
            "command": "dp --pt train input.json --finetune ../../model.pt",
            "data": "x" * 32_768,
        }
        script = self.root / "scripts" / "operate.py"
        script.parent.mkdir()
        script.write_text(f"import sys\nsys.stdin.read()\nprint({json.dumps(original)!r})")
        self.configure(python=sys.executable)

        with patch.object(runner, "OPERATE_SCRIPT", script):
            result = self.tool("aidb_archive_batch", {"directories": ["runs/one"]})

        self.assertEqual(result["status"], "complete")
        self.assertEqual(result["items"], [{"record_id": "one", "directory": "runs/one"}])
        self.assertEqual(result["artifacts"], [{"path": "[redacted path]", "size": 42}])
        self.assertNotIn(str(self.root), json.dumps(result))
        self.assertNotIn("/other/host", result["message"])
        self.assertNotIn("db.yaml", result["diagnostic"])
        self.assertNotIn("/operator", result["uri_with_path"])
        self.assertEqual(sorted(result["path_keys"].values()), [1, 2])
        for key in ("uri", "unit", "command", "data"):
            self.assertEqual(result[key], original[key])

    def test_argument_errors_do_not_echo_host_paths(self):
        path = str(self.root / "private.yaml")
        with self.assertRaises(ResourceValidationError) as raised:
            self.tool("aidb_bind", {"config_path": [path], path: "unknown field"})
        self.assertNotIn(str(self.root), str(raised.exception))
        self.assertIn("config_path", str(raised.exception))

    def test_finetune_launch_preserves_references_under_an_external_output_root(self):
        output = self.root / "private-output"
        plan = output / "plan-id"
        self.configure(finetune_output_root=str(output))
        result = {
            "status": "prepared", "plan_id": "plan-id", "working_directory": str(plan),
            "input_json": {"path": str(plan / "input.json")},
            "command": "dp --pt train input.json --finetune ../../model.pt",
        }
        with patch.object(runner, "_run_operation", return_value=result):
            for name, arguments in (
                ("aidb_prepare_finetune", {"domain": "Si"}),
                ("aidb_confirm_finetune", {"plan_id": "plan-id"}),
            ):
                with self.subTest(tool=name):
                    response = self.tool(name, arguments)
                    self.assertEqual(response["working_directory"], "finetune_output_root:plan-id")
                    self.assertEqual(response["input_json"]["path"], "finetune_output_root:plan-id/input.json")
                    self.assertEqual(response["command"], result["command"])
                    self.assertNotIn(str(output), json.dumps(response))

    def test_interrupted_write_skips_runtime_probe_and_is_unverified(self):
        self.configure(**self.scientific_runtime(), batch_timeout=0.05)
        script = self.root / "scripts" / "operate.py"
        script.parent.mkdir()
        script.write_text("import time\ntime.sleep(30)")
        with (
            patch.object(runner, "OPERATE_SCRIPT", script),
            patch("oaw_aidb.readiness._dependency_health") as probe,
        ):
            result = self.tool("aidb_archive_batch", {"directories": ["runs/one"]})
        self.assertEqual(result["status"], "write_unverified")
        probe.assert_not_called()
