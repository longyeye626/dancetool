"""**`python -m tool_worker` 的入口**。

⚠️ **两个独立进程**（方案 §5.2）：`--queue inference` 与 `--queue export` **各起一个**。
"""

from __future__ import annotations

import sys

from .cli import main

if __name__ == "__main__":
    sys.exit(main())
