"""`source_kind` 的**取值机**（来源类型）—— **唯一真相源**。

⚠️ **为什么落在 `pipeline`**（审计 **BL1** · **P3**）：
取值域曾经**各写一份** —— `tool_api.stages.SOURCE_KINDS` 与
`pipeline.ingest.SourceSpec.__post_init__` 里的 `{"url", "local"}`
→ 改**一处**、**另一处还在** → `tool-api` 三层**全放行**、导入层**仍只认两个取值**
→ **两层各说各话**（**不报错** → 表现是「导入到一半被拒」· **看起来像**别的错）。

⚠️ **依赖方向**（为什么真相源在**下游**）：`tool-api` **依赖** `pipeline`
（`services/tool-api/pyproject.toml` 的 `dependencies = ["pipeline", …]`）
→ 真相源放在 `pipeline` → `tool_api.stages` **re-export** 它 → **方向成立**；
**反向不成立**（`pipeline` 不许 import `tool_api` → 那会把下游绑到上游）。

📌 **全仓只许剩这一处字面量**（守门断言见
`services/tool-api/tests/test_source_kind.py` 的
`test_the_source_kind_domain_literal_lives_in_exactly_one_place`）。
"""

from __future__ import annotations

from typing import Final

__all__ = ["SOURCE_KINDS"]

#: `source_kind` 的取值域（**来源类型**）：`url`（链接）/ `local`（本地文件）。
#:
#: ⚠️ **唯一真相源**：模型层的 `Literal` · 库层的 CHECK · 导入层的校验
#: **全部从它派生**（`tool_api.stages.SOURCE_KINDS` 是**本模块的 re-export**
#: → **同一个对象** → 改口径只改**这一处**）。
SOURCE_KINDS: Final[tuple[str, ...]] = ("url", "local")
