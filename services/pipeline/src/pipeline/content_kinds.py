"""`source.kind` 的**取值机**（素材内容类型）—— **唯一真相源**（**由 schema 生成物推导**）。

⚠️ **为什么必须由生成物推导**（审计 **BV1** · **P2**）：取值域写在 **schema** 里
（`editorial` / `ugc`）→ 抄一份字面量 = **两处各说各话**
→ schema 改了一个取值、这边还在 → **组包时写出一个 schema 不认的值**（当场被拒）。

⚠️ **为什么不许推导**（BV1 的原病灶）：`source.kind` 是**权属记录字段**
（`AGENTS.md` §5 规则 4「每条素材必须记录来源」）→ 旧写法按 `version_type`
**推导**（`fancam` → `ugc`，其余 → `editorial`）→ **编造的权属记录**
→ **登记真值**：由人选 → 落进 `materials.content_kind` → 组包时**原样使用**
→ 拿不到真值 → **明确报错**（不许推导 / 不许默认值 / 不许静默写 `editorial`）。

⚠️ **为什么落在 `pipeline`**（与 `source_kinds` 同款）：`tool-api` **依赖** `pipeline`
→ 真相源放在**下游** → `tool_api.stages` **re-export** 它 → **方向成立**
（反向不成立：`pipeline` 不许 import `tool_api`）。
"""

from __future__ import annotations

from typing import Final, get_args

from pipeline.generated.material_models import Source

__all__ = ["CONTENT_KINDS", "CONTENT_KIND_LABELS"]

#: `source.kind` 的取值域（**素材内容类型**）：`editorial`（官方剪辑）/ `ugc`（用户自录）。
#:
#: ⚠️ **唯一真相源 = schema**：取值**逐字取自**由 schema 生成的 Pydantic 模型
#: （`Source.model_fields["kind"].annotation` 的 `Literal`）
#: → 模型层的 `Literal` · 库层的 CHECK · 组包时的取值 **全部从它派生**。
CONTENT_KINDS: Final[tuple[str, ...]] = tuple(get_args(Source.model_fields["kind"].annotation))

#: **素材内容类型的中文标签**（显示用）。
#:
#: ⚠️ **标签不是取值机**：取值机 = `CONTENT_KINDS`（**逐字取自 schema 生成物**）
#: → 标签只管**显示**（改措辞不会改口径）。
#: 📌 **与取值机放在同一处**：这样「内容类型的那几个字」在生产代码里**只出现于本文件**
#: → 守门断言（`services/tool-api/tests/test_content_kind.py`）盯着这件事。
CONTENT_KIND_LABELS: Final[dict[str, str]] = {
    "editorial": "官方剪辑",
    "ugc": "用户自录",
}
