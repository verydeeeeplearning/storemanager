"""Keep P0 tests independent from Store OS application and database fixtures."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
