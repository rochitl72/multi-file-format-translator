import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "backend")]

# Must be set before backend modules are imported (STORAGE_ROOT is read at import).
_TMP = tempfile.mkdtemp(prefix="translator-tests-")
os.environ["BHASHINI_DBCONFIG"] = os.path.join(_TMP, "no-dbconfig.env")  # never read a developer's real file
os.environ["BHASHINI_STORAGE_ROOT"] = _TMP
for _k in ("STORAGE_ROOT", "INPUT_ROOT", "OUTPUT_ROOT", "LOG_ROOT", "DB_HOST", "DB_USER", "DB_PASSWORD", "DB_NAME", "DB_PORT"):
    os.environ.pop(_k, None)
os.environ["BHASHINI_SQLITE_PATH"] = os.path.join(_TMP, "app.sqlite3")
# Run the suite against another engine with TEST_DATABASE_URL (e.g. a real PostgreSQL).
if os.environ.get("TEST_DATABASE_URL"):
    os.environ["DATABASE_URL"] = os.environ["TEST_DATABASE_URL"]
else:
    os.environ.pop("DATABASE_URL", None)
os.environ["BHASHINI_ALLOW_REGISTRATION"] = "1"
