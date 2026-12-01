# AIDB plugin for DeepSeek Harness

This prebuilt package supplies 12 tools, the bundled `ai-ready-db` skill, authorized `aidb/read` Remote reads and Web structure cards. It supports DSH **0.2.3-alpha.2**, Linux x86-64 and WSL x86-64, with CPython **3.12 ABI**. It includes a pinned patched AIDB revision under `runtime/aidb/`, without `site-packages`, databases or model checkpoints. Installation runs no build scripts. `PROVENANCE.json` identifies the source revision and patch; `PAYLOAD.sha256.json` covers every other payload file.

## Install and configure

```bash
dsh plugin --profile my-profile add /absolute/path/aidb-dsh-plugin-0.1.3.tgz
```

Create a custom profile from the official `headless` or `web` template first. The plugin manager owns dependency installation and bundle selection. `dsh plugin --profile my-profile remove @aidb/dsh-plugin` removes the package. Bundle disable, uninstall and configuration reload remove its registered tools, skill and Remote, stop admission, terminate in-flight process groups with SIGTERM then SIGKILL after a bounded wait, and await accepted calls. Cleanup failures are reported. Existing user skills are preserved; the plugin does not inspect or delete them.

Put this **complete** entry in the profile's `cordis.patch.yml` (paths are examples; supply your existing interpreter, database YAML and checkpoint):

```yaml
- id: aidb
  config:
    python: /opt/aidb-science/bin/python
    default_config_path: /data/materials/database.yaml
    query_timeout: 60
    batch_timeout: 600
    finetune_checkpoint: /data/models/DPA-3.1-3M.pt
    finetune_branch: Omat24
    finetune_output_root: /data/workspace/finetune-data
```

`config` is replaced as a whole, so repeat every setting you need. `$DSH_HOME/cordis.patch.yml` (home) has priority over the profile patch. A watched patch change triggers HMR and disposes the previous instance, including active work; wait for cleanup before invoking tools again. Restart the running profile after installation/removal, changing its dependency graph, Python environment or package files. Use a restart if your launcher does not watch patch files. No source-tree links or manual bundle entries are needed.

`python` is mandatory at invocation time, with an absolute executable path (or `~/...`). With it unset, the plugin still mounts and tools/Remote return structured `needs_configuration`. No interpreter fallback or `AIDB_PYTHON` override exists. Public `aidb_root` is removed: operations use only the package's fixed source. Explicit `default_config_path` takes priority over `AI_READY_DB_CONFIG`; the environment fallback applies only when the Config field is absent. An explicit `aidb_bind(config_path)` selects the session library. Paths must exist; no database is guessed or silently created by environment preflight. A default library can be selected read-only by query; saving requires an explicit writable binding.

The three `finetune_*` settings are optional for basic operations. Without checkpoint/branch, preparation returns structured `needs_configuration`; callers may instead explicitly pass `model` and `branch`. Omit `finetune_output_root` to retain the default workspace `.aidb-sessions/<session-hash>/finetune-data` directory. Finetune prerequisites are checked before session writes; basic operations do not require PyTorch/DeePMD.

## Reproduce the scientific environment

Use CPython 3.12 on Linux x86-64 (the PyTorch wheel requires glibc 2.28 or newer). `requirements-science.lock` pins the full tested scientific dependency closure. Create a fresh environment outside the installed plugin:

```bash
python3.12 -m venv "$HOME/aidb-science"
"$HOME/aidb-science/bin/python" -m pip install --upgrade pip
"$HOME/aidb-science/bin/python" -m pip install mpich==5.0.2
"$HOME/aidb-science/bin/python" -m pip install --index-url https://mirrors.aliyun.com/pypi/simple -r requirements-science.lock
"$HOME/aidb-science/bin/python" -m pip check
```

`mpich` supplies the MPI shared library required by the DeePMD scientific runtime; install it before importing DeePMD. Sites using an administrator-installed MPI must ensure a compatible library is visible to the interpreter. The tested PyTorch CPU wheel is `torch-2.11.0+cpu-cp312-cp312-manylinux_2_28_x86_64.whl` from [PyTorch CPU](https://download.pytorch.org/whl/cpu/torch-2.11.0%2Bcpu-cp312-cp312-manylinux_2_28_x86_64.whl); [Aliyun mirror](https://mirrors.aliyun.com/pytorch-wheels/cpu/torch-2.11.0%2Bcpu-cp312-cp312-manylinux_2_28_x86_64.whl) is an alternative. Both must match SHA-256 `f82e2ae20c1545bb03997d1cc3143d94e14b800038669ee1aca45808a9acc338`. The lock uses the official URL with that hash. Other distributions are version-pinned; their wheel hashes are not asserted by this lock.

```bash
export TORCH_WHEEL=/absolute/path/torch-2.11.0+cpu-cp312-cp312-manylinux_2_28_x86_64.whl
printf '%s  %s\n' f82e2ae20c1545bb03997d1cc3143d94e14b800038669ee1aca45808a9acc338 "$TORCH_WHEEL" | sha256sum --check -
```

Provision an existing checkpoint explicitly and obtain its expected SHA-256 from your trusted model provider. The plugin does not host or download models:

```bash
export AIDB_CHECKPOINT=/absolute/path/DPA-3.1-3M.pt
export AIDB_CHECKPOINT_SHA256=REPLACE_WITH_TRUSTED_64_HEX_DIGEST
printf '%s  %s\n' "$AIDB_CHECKPOINT_SHA256" "$AIDB_CHECKPOINT" | sha256sum --check -
```

Only after successful verification set `finetune_checkpoint` to that explicit path and `finetune_branch` to an existing branch. Plans persist the checkpoint SHA-256 and recheck it at confirmation. The plugin prepares `e_fr_energy`, eV/Å forces and `+sigma_VASP * V` virials; it never starts VASP or a training loop.

## Interrupted operations

Cancellation, timeout and disposal settle after process-group exit. A write without verified durable evidence returns `write_unverified`, never success. After restarting, call `aidb_archive_batch_receipt` without a batch ID to list owned recovery candidates, select the original ID, inspect per-item durable receipts, then explicitly call `aidb_archive_batch_retry` for unresolved items. Single-directory writes are verified by explicitly retrying the same directory. Successful items are preserved; unverified writes must not be described as saved.

See [the bundled skill](skills/ai-ready-db/SKILL.md) for query, archive, export and preparation workflows.
