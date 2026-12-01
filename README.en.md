# @aidb/dsh-plugin

[中文](README.md) | English | [Release Runtime Guide](release/README.md) | [Test & Dev Setup](tests/README.md)

Standard [DeepSeek Harness (DSH)](https://github.com/deepseek-ai/deepseek-harness) plugin bundle for materials calculation databases (AIDB). It integrates paired VASP archiving, structured database queries, scientific format exports, interactive Web 3D structure cards, and immutable DPA fine-tuning data preparation into DSH without ever launching VASP calculations or training loops.

## Highlights

- **12 native tools** covering database binding, bounded queries and paging, single/batch/task-snapshot VASP archiving with crash recovery, fresh record details, scientific exports (`extxyz`, `poscar`, `html`, `temperature`), and immutable DPA fine-tuning preparation/confirmation.
- **Bundled `ai-ready-db` skill** registered for the lifetime of the enabled bundle; disabling or uninstalling removes only this plugin's contribution and never inspects or deletes user skills.
- **Web 3D structure cards & authorized `aidb/read` Remote** backed by DSH Session resource authorization and Host-owned session identity.
- **Prebuilt portable `.tgz` release** containing `lib/index.js`, `lib/client.js` (official `window.__ModuleLoader__.load` factory), `python/`, `scripts/operate.py`, `skills/`, `locale/`, pinned patched `runtime/aidb/` (with the `has_hubbard_u` normalization patch and `config_extractor.py`), and `requirements-science.lock` — no `site-packages` bundled and no build scripts executed at install time.
- **Instance-owned process lifecycle**: tools and Remote share `AidbGateway`; disabling, uninstalling, or reloading stops admission, terminates in-flight process groups (`SIGTERM` -> bounded wait -> `SIGKILL`), and awaits confirmed group exit.

## Supported Platforms

- **DSH**: `0.2.3-alpha.2` (`engines.dsh`)
- **Host OS / Arch**: Linux x86-64 and WSL x86-64 (macOS and native Windows are out of scope)
- **Scientific Python**: CPython `3.12` (glibc `>= 2.28`) with `mpich` and `release/requirements-science.lock`

## Quick Install (GitHub Release `.tgz`)

1. Download `aidb-dsh-plugin-0.1.3-linux-x64.tgz` and `aidb-dsh-plugin-0.1.3-linux-x64.tgz.sha256` from GitHub Releases and verify:

```bash
sha256sum --check aidb-dsh-plugin-0.1.3-linux-x64.tgz.sha256
```

2. Initialize a profile from the official `web` or `headless` template and install the tarball:

```bash
dsh --profile my-aidb --from-default-profile web --dump-config
dsh plugin --profile my-aidb add /absolute/path/aidb-dsh-plugin-0.1.3-linux-x64.tgz
```

3. Provision an isolated CPython 3.12 scientific environment and add a complete `id: aidb` entry to your profile or `$DSH_HOME/cordis.patch.yml`. See [release/README.md](release/README.md) for full environment setup, PyTorch CPU wheel SHA-256 verification, checkpoint verification, complete YAML configuration, and interrupted-write recovery instructions.

## Build & Package from Source

Building from source requires a matching DSH `0.2.3-alpha.2` checkout (for the official client bundler) and an `Ai-ready_Database` Git checkout containing commit `a4876461835d127a29a7e5dd712d28402cc91164`:

```bash
node --import tsx/esm scripts/build.mjs "$DSH_ROOT"
node "$DSH_ROOT/node_modules/typescript/bin/tsc" -p tsconfig.json
python3 -B scripts/package-tgz.py ./dist/aidb-dsh-plugin-0.1.3-linux-x64.tgz \
  --aidb-source "$AIDB_CHECKOUT"
```

See [tests/README.md](tests/README.md) for TypeScript and Python test instructions.
