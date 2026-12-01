"""Create the same isolated known records used by public-operation tests."""
import shutil
import sys
from pathlib import Path
from test_query import QueryTests
QueryTests.setUpClass()
try:
    target=Path(sys.argv[1]); target.mkdir(parents=True,exist_ok=True)
    for name in ("db.db","sidecar.json","db.yaml"):
        shutil.copyfile(QueryTests.root/name,target/name)
finally:
    QueryTests.tearDownClass()
