"""Streamlit entry script (run by path).

`streamlit run` only accepts a file path, not ``python -m wattclaw.dashboard``.
Running ``dashboard.py`` directly breaks relative imports; this module inserts the
package parent on ``sys.path`` then calls the real app.
"""
from __future__ import annotations

import sys
from pathlib import Path


def _ensure_import_root() -> None:
    pkg_dir = Path(__file__).resolve().parent
    root = pkg_dir.parent
    rs = str(root)
    if rs not in sys.path:
        sys.path.insert(0, rs)


_ensure_import_root()

from wattclaw.dashboard import main  # noqa: E402

if __name__ == "__main__":
    main()
