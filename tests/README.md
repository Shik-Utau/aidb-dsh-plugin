# Test setup

Use Node 26.13.1 or a supported DSH Node version and an existing DSH checkout matching the package engine. Install the package peer dependencies plus TypeScript, tsx, Node and React types, react-dom and jsdom for development. The build imports the official client bundler from the checkout; no bundler copy is included.

```sh
node --import tsx/esm scripts/build.mjs "$DSH_ROOT"
node "$DSH_ROOT/node_modules/typescript/bin/tsc" -p tsconfig.json
node --import tsx/esm tests/gateway-configuration.ts
node --import tsx/esm tests/gateway-lifecycle.ts
node --import tsx/esm tests/gateway-cleanup-failure.ts
node --import tsx/esm tests/gateway-cleanup-failure.ts --inspection-denied
```

Gateway tests use isolated system temporary directories. Python tests require `PYTHONDONTWRITEBYTECODE=1`, a scientific Python 3.12 environment matching `release/requirements-science.lock`, and `PYTHONPATH` containing `python`, `tests` and the patched AIDB source. Set `AIDB_TEST_PYTHON` to that interpreter, `AIDB_TEST_ROOT` to the patched AIDB runtime and `AIDB_TEST_SOURCE` to the Git checkout used by the packager. The packaged runtime contains the normalization patch; the packager exports the pinned commit without changing the checkout.

```sh
"$AIDB_TEST_PYTHON" -B -m unittest discover -s tests -p test_tgz.py -v
"$AIDB_TEST_PYTHON" -B -m unittest discover -s tests -p test_portability.py -v
"$AIDB_TEST_PYTHON" -B -m unittest discover -s tests -p test_operations.py -v
```

Legacy comparison and VASP integration tests require external resources: `AIDB_LEGACY_ROOT` selects the original application checkout, `AIDB_TEST_LEGACY_SKILL` its installed skill, `AIDB_VASP_FIXTURES` the VASP fixture directory, and `AIDB_TASK_FIXTURES` the task fixture directory. Fine-tuning tests also require `AIDB_TEST_CHECKPOINT`. These resources are not distributed here. The historical mount runners require `DSH_ROOT`, `DSH_HOME` and `AIDB_TEST_OVERLAY`; put compatible Node and pnpm executables on PATH. `AIDB_VERIFICATION_DIR` optionally selects their log directory, otherwise they allocate a system temporary directory.

`test_release.py` validates the optional managed ZIP and needs a complete scientific environment with wheel metadata. The portable TGZ intentionally excludes those dependencies.
