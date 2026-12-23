"""由 `schema/material.schema.json` 生成 Pydantic 模型（`material_models.py`）。

- **唯一真相源 = schema**（`AGENTS.md` §3.4 规则 4 / §7.2）：改字段要改 schema，
  然后重新生成；**生成物禁止手改**（手改会被门禁 ④「生成物与仓库一致」当场抓住）。
- 重新生成：`uv run --no-sync python scripts/generate-models.py`（门禁 ③ 会自动跑它）。

⚠️ **产物里必须带 schema 的约束**（否则「生成物与 schema 不一致」这件事没人能看出来）：
  `--field-constraints` 让 `minItems` / `pattern` / `enum` 落成 `Field(...)` ——
  例如 S4 给 `beats.beats[]` 收的 `minItems: 1` 会变成 `min_length=1` ✓。
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCHEMA_PATH = ROOT / "schema" / "material.schema.json"
OUT_PATH = ROOT / "services" / "pipeline" / "src" / "pipeline" / "generated" / "material_models.py"

# datamodel-codegen 的参数：**每一项都会改变产物**，不要随手删（改了要重新生成并提交）。
ARGS = [
    "--input",
    str(SCHEMA_PATH),
    "--input-file-type",
    "jsonschema",
    "--output",
    str(OUT_PATH),
    "--output-model-type",
    "pydantic_v2.BaseModel",
    "--target-python-version",
    "3.11",
    "--class-name",
    "Material",
    # ⚠️ **时间戳会让门禁 ④ 永远变红**（每次生成都不一样 → 与 HEAD 的 diff 永远非空）。
    "--disable-timestamp",
    # 用 ruff 格式化产物 → 门禁的「ruff format --check / ruff check」才过得去
    # （datamodel-codegen 默认用 black，两者的行宽不一致 → 格式检查会红）。
    "--formatters",
    "ruff-check",
    "ruff-format",
    # 枚举用 `Literal[...]` 而不是 Enum 类 → 与 TS 侧生成的字面量联合**保持一致**。
    "--enum-field-as-literal",
    "all",
    # 约束落成 `Field(...)`（`minItems` → `min_length`），别丢。
    "--field-constraints",
    "--use-annotated",
]


def main() -> int:
    """跑 datamodel-codegen 并确认产物已落盘。

    返回值：0 = 成功；非 0 = 失败（门禁 ③ 会据此判红）。
    """
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    # 用 `python -m` 而不是 PATH 里的可执行文件 → 不依赖调用方的 PATH（Windows 上尤其稳）。
    result = subprocess.run(
        [sys.executable, "-m", "datamodel_code_generator", *ARGS],
        check=False,
    )
    if result.returncode != 0:
        # ⚠️ 控制台消息用 ASCII：Windows 控制台默认编码不一定是 UTF-8，中文会变成乱码。
        print(f"datamodel-codegen failed (exit {result.returncode})", file=sys.stderr)
        return result.returncode
    if not OUT_PATH.exists():
        print(f"datamodel-codegen produced no output: {OUT_PATH}", file=sys.stderr)
        return 1
    print(f"generated: {OUT_PATH}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
