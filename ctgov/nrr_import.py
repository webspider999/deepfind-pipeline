"""Find nrr.py (the format's validator) from the negative-result-record repo.

Looks in $NRR_PATH, then ./negative-result-record, then a sibling folder of this repo.
"""
import os
import sys
from pathlib import Path

_HERE = Path(__file__).resolve().parent.parent
for _p in filter(None, (os.environ.get("NRR_PATH"), _HERE / "negative-result-record", _HERE.parent / "negative-result-record")):
    if (Path(_p) / "nrr.py").exists():
        sys.path.insert(0, str(_p))
        break
else:
    raise ImportError("nrr.py not found: set NRR_PATH to a checkout of webspider999/negative-result-record")

import nrr  # noqa: E402,F401
