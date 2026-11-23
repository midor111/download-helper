"""统一入口，等价于 uv run dl-helper。"""

from __future__ import annotations

import sys

from dlhelper.cli import main

if __name__ == "__main__":
    sys.exit(main())
