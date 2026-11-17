import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "backend")]

# Must be set before backend modules are imported (STORAGE_ROOT is read at import).
_TMP = tempfile.mkdtemp(prefix="translator-tests-")
os.environ["BHASHINI_STORAGE_ROOT"] = _TMP
os.environ.pop("DATABASE_URL", None)
os.environ["BHASHINI_ALLOW_REGISTRATION"] = "1"
