import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
_scripts = str(ROOT / "scripts")
if _scripts not in sys.path:
    sys.path.insert(0, _scripts)
