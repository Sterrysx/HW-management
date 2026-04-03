"""Compatibility entrypoint to run HWM with 'python -m hwm'."""

import sys
from pathlib import Path

# The 'hwm' module is currently loaded from HW-management/hwm
# Tell Python to look in src/hwm for the submodules
src_hwm_path = Path(__file__).resolve().parent.parent / "src" / "hwm"
if 'hwm' in sys.modules:
    sys.modules['hwm'].__path__ = [str(src_hwm_path)]

# Also add src to sys.path
src_path = Path(__file__).resolve().parent.parent / "src"
if str(src_path) not in sys.path:
    sys.path.insert(0, str(src_path))

from hwm.cli import main

if __name__ == "__main__":
    main()
