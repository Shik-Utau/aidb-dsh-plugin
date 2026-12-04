# Open Agent World (OAW) Adapter for AIDB (`science.aidb`)

This directory provides a thin, zero-intrusion **Open Agent World (OAW) Schema 3 Pack** adapter on top of the repository's untouched, host-neutral AIDB core (`python/aidb_plugin/`, `scripts/operate.py`, `skills/ai-ready-db/`).

- **No changes to DSH**: All existing DSH host/client files (`src/`, `package.json`, `plugin.yaml`, `cordis.patch.yml`) and core Python modules remain untouched.
- **Same 12 tools & safety invariants**: Exposes all 12 AIDB operations via `open_agent_world.plugin_api`, delegates execution to `scripts/operate.py` over stdin/stdout JSON, injects trusted host `session_id` / `workspace`, refuses silent Python fallback, and returns `write_unverified` on interrupted write operations.
- **3-tier OAW capability authorization**:
  - `science.aidb.read`: `aidb_bind`, `aidb_query`, `aidb_result`, `aidb_detail`, `aidb_export`
  - `science.aidb.write`: read + `aidb_archive_vasp`, `aidb_archive_batch`, `aidb_archive_batch_receipt`, `aidb_archive_batch_retry`, `aidb_record_vasp_task`
  - `science.aidb.manage` (requires confirmation): write + `aidb_prepare_finetune`, `aidb_confirm_finetune`

## Staging a Standalone OAW Pack

Assemble `adapters/oaw/` + repo core + patched `runtime/aidb/` into a self-contained OAW Pack directory (ready for `oaw-pack.py check` / `oaw-pack.py build` or Marketplace publishing):

```bash
# Using an Ai-ready_Database checkout (same pinned commit & patch as scripts/package-tgz.py):
python3 adapters/oaw/scripts/stage-oaw-pack.py /tmp/oaw-aidb-pack --aidb-source "$AIDB_CHECKOUT"

# Or extracting runtime/aidb from a verified release tarball:
python3 adapters/oaw/scripts/stage-oaw-pack.py /tmp/oaw-aidb-pack --release-tgz ./aidb-dsh-plugin-0.1.3-linux-x64.tgz
```

## Runtime Configuration in OAW

Configure either per-card (`AidbConfig` / Workspace **Runtime** tab) or platform-wide via OAW worker environment variables (`worker-common.env`):

| Card field | Environment fallback | Purpose |
| --- | --- | --- |
| `python` | `OAW_AIDB_PYTHON` | Absolute path to a CPython 3.12 scientific interpreter (required; no silent fallback) |
| `default_config_path` | `OAW_AIDB_DEFAULT_CONFIG_PATH` / `AI_READY_DB_CONFIG` | Optional platform-shared read-only AIDB YAML config |
| `workspace_root` | `OAW_AIDB_WORKSPACE_ROOT` | Optional workspace override (defaults to the card's managed storage directory) |
| `finetune_checkpoint` | `OAW_AIDB_FINETUNE_CHECKPOINT` | Optional DPA checkpoint path |
| `finetune_branch` | `OAW_AIDB_FINETUNE_BRANCH` | Optional DPA branch name |
| `finetune_output_root` | `OAW_AIDB_FINETUNE_OUTPUT_ROOT` | Optional output directory for prepared finetune datasets |

## Binding and readiness

The card status and tool responses include a `binding` summary with its state, opaque ID, default-binding flag, writability, and current database record count when available. The `readiness` object gives each of `read`, `archive`, and `finetune` a `ready` flag and a `missing` list with stable codes, configuration fields, and messages.

Call `aidb_bind` with no arguments to inspect the card before acting. The first `aidb_query` can select the configured default automatically as a read-only binding. An explicit `aidb_bind` with `config_path` still selects an archive destination. Readiness describes the card defaults and checks that the checkpoint file is present, nonempty, and readable. Finetune preparation validates checkpoint contents and the selected branch, and still accepts explicit `model` and `branch` overrides.

Returned paths beneath the effective card workspace are workspace-relative. Finetune paths under a separately configured output root use `finetune_output_root:<relative path>`. An authorized caller can resolve the plan directory against that setting to run the returned command. Other external absolute paths are redacted in tool responses.
