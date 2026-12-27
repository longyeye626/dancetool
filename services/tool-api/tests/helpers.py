"""**测试用的共享常量**（仓库根 / 工具端源码目录）。

⚠️ 放成**独立模块**（不是从 `conftest` 里 import）→ 避免 pytest 的 conftest
双份导入问题。
"""

from __future__ import annotations

from pathlib import Path

#: 仓库根。
REPO_ROOT: Path = Path(__file__).resolve().parents[3]

#: 工具端 API 的**源码目录**（源码级守卫的扫描范围）。
SOURCE_DIR: Path = REPO_ROOT / "services" / "tool-api" / "src" / "tool_api"
