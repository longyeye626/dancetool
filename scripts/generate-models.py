"""由 `schema/material.schema.json` 生成 Pydantic 模型（`material_models.py`）。

- **唯一真相源 = schema**（`AGENTS.md` §3.4 规则 4 / §7.2）：改字段要改 schema，
  然后重新生成；**生成物禁止手改**（手改会被门禁 ④「生成物与仓库一致」当场抓住）。
- 重新生成：`uv run --no-sync python scripts/generate-models.py`（门禁 ③ 会自动跑它）。

⚠️ **产物里必须带 schema 的约束**（否则「生成物与 schema 不一致」这件事没人能看出来）：
  `--field-constraints` 让 `minItems` / `pattern` / `enum` 落成 `Field(...)` ——
  例如 S4 给 `beats.beats[]` 收的 `minItems: 1` 会变成 `min_length=1` ✓。

⚠️ **产物必须写 LF 行尾**（审计 AD3 · P2）：
  `datamodel-codegen` 走 Python 的**文本模式**写文件 → Windows 上默认换行翻译 → **CRLF**；
  而 `.gitattributes` 把本产物钉成 `text eol=lf` → **检出态 = LF** →
  两者一撞，git 判定「工作树文件不是它要求的形态」→ 报**假 M**（内容逐字节一致，只是行尾不同）
  → 「跑完门禁后 `git status --porcelain` 为空」这条判据**在全新检出上不成立**。
  → 本脚本在生成后**统一规范成 LF**（与 `scripts/generate-types.ts` 同口径）→
    生成物产出、属性要求、检出态**三处一致** → 假 M 消失。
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


def normalize_to_lf(path: Path) -> bool:
    """把文本文件规范成 **LF** 行尾（审计 AD3 · P2）。

    ⚠️ **为什么必须做**：`datamodel-codegen` 用 Python 的文本模式写文件 →
      Windows 上默认把 `\n` 翻译成 `\r\n` → 产物是 CRLF；
      而 `.gitattributes` 的 `text eol=lf` 要求检出态是 LF →
      两者冲突 → git 报**假 M**（内容一致、行尾不同）→
      「跑完门禁后工作树干净」这条判据**在全新 clone 上不成立**。

    ⚠️ **按字节处理**（不是文本模式）：文本模式的换行翻译正是要避开的那个行为。

    :param path: 要规范的文件
    :returns: 文件是否被改写过（`False` = 本来就是 LF）
    """
    data = path.read_bytes()
    normalized = data.replace(b"\r\n", b"\n").replace(b"\r", b"\n")
    if normalized == data:
        return False
    path.write_bytes(normalized)
    return True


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
    # ⚠️ **规范成 LF**（审计 AD3 · P2）：与 `scripts/generate-types.ts` 同口径，
    #   也与 `.gitattributes` 的 `text eol=lf` 一致 → 跑完门禁后工作树仍然干净。
    rewritten = normalize_to_lf(OUT_PATH)
    ending_note = "normalized to LF" if rewritten else "already LF"
    print(f"generated: {OUT_PATH} (line endings: {ending_note})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
