"""**文档口径 ↔ 代码事实**的守门（审计 **BM3 / BM4 / BM6** · P3）。

⚠️ **这一组守的是什么**：三条**「说法类」**整改 ——

* **BM3**：worker 的注释与事实不符（导出端点**已实现**，注释却说「尚未实现」）；
* **BM4**：共享层依赖集合在**红线 / 方案 / 门禁**三处**写法分叉**；
* **BM6**：文档头部**写死版本号 / 日期**（审计 **G4 / H9** 已复发四次）。

⚠️ **它们都不是行为缺陷** → 行为守门（单测）**够不着** → 只能**守住「说法」**。
⚠️ **但守的不是某一句话**：每条都锚在**可判定的形式**上 —— 措辞可以打磨，**形式**不许退让
（这与 `test_plan_contract.py` 里「说过头不许被当结论断言」那条守门**同款**）。

⚠️ **为什么不放在 `test_plan_contract.py`**：那一条守的是「**计划 ↔ 代码**的字段与取值域」；
本文件守的是「**跨三份文档 + 门禁脚本**的口径一致性」→ **另一类** → 单独成文件。
⚠️ **为什么落在 `tool-api` 的测试目录**：仓内的**跨文档守卫**（计划 ↔ 代码）本来就住这儿
（见 `test_plan_contract.py`）→ 本文件是它的**同类** → 放一处，**不另起炉灶**。
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from helpers import REPO_ROOT

#: **头部指针**所在的三份文档。
DOCS: tuple[Path, ...] = (
    REPO_ROOT / "实施方案.md",
    REPO_ROOT / "后台工具实施计划.md",
    REPO_ROOT / "README.md",
)

#: **头部不许写死**的三种形式（审计 **G4 / H9** 的第四次复发 → 审计 **BM6**）。
FORBIDDEN_HEADER_FORMS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("版本号", re.compile(r"版本[:：]\s*v\d")),
    ("同步日期", re.compile(r"同步状态[（(]\s*\d{4}-\d{2}-\d{2}\s*[)）]")),
    ("阶段号", re.compile(r"阶段\s*[①②③④⑤⑥⑦⑧⑨⑩]\s*施工中")),
)

#: 头部的**行数**（只扫开头这一段 —— 正文里的**历史记录**允许写具体版本 / 日期）。
HEADER_LINES: int = 8


def _section(text: str, heading: str) -> str:
    """取某个标题**之后**、下一个同级标题**之前**的那一段。

    :param text: 全文
    :param heading: 标题（**必须逐字一致**）
    :returns: 那一段的文本
    """
    start = text.find(heading)
    assert start >= 0, f"找不到标题 {heading!r}"
    rest = text[start + len(heading) :]
    indexes = [rest.find(marker) for marker in ("\n## ", "\n### ") if rest.find(marker) >= 0]
    if indexes:
        rest = rest[: min(indexes)]
    return rest


def _declared_dependency_set(text: str, marker: str) -> frozenset[str]:
    """从一段文本里抽出**依赖集合**（包名集合）。

    :param text: 文本
    :param marker: 那一行的**标记**（用它定位「口径句」）
    :returns: 包名集合
    """
    for line in text.splitlines():
        if marker not in line:
            continue
        braces = re.search(r"\{([^}]*)\}", line)
        if braces is not None:
            return frozenset(
                item.strip().strip("`") for item in braces.group(1).split(",") if item.strip()
            )
        brackets = re.search(r"\[([^\]]*)\]", line)
        if brackets is not None:
            return frozenset(re.findall(r"'([^']+)'", brackets.group(1)))
    raise AssertionError(f"找不到依赖集合那一行（marker = {marker!r}）")


def test_the_document_headers_never_hardcode_a_version_or_a_date() -> None:
    """**文档头部不许写死版本 / 日期**（审计 **BM6** · P3）。

    ⚠️ **为什么承重**：审计 **G4 / H9** 的**第四次**复发 —— 同一处漂移已发生过三次
    → 头部指针必须指向**不漂移的真相源**（如**附录 B 的勾选**）→ **不许**写死版本 / 日期。

    ⚠️ **反例**：把某一版的头部改回「版本：v1.6」→ 本用例**红**。
    """
    for doc in DOCS:
        header = "\n".join(doc.read_text(encoding="utf-8").splitlines()[:HEADER_LINES])
        for label, pattern in FORBIDDEN_HEADER_FORMS:
            match = pattern.search(header)
            assert match is None, (
                f"{doc.name} 的头部写死了{label}：{match.group(0)!r}"
                "—— 审计 BM6：头部指针必须指向**不漂移的真相源**（如附录 B 的勾选）"
            )


def test_the_shared_layer_dependency_set_is_written_the_same_way_everywhere() -> None:
    """**依赖集合的口径三处一致**（审计 **BM4** · P3）。

    ⚠️ **为什么只钉这三处**：它们是**当前口径**的三个落点 ——
    **红线**（`AGENTS.md` §4）· **方案**（`实施方案.md` §4.8）·
    **门禁的登记集合**（`scripts/check.mjs`）→ 「红线写两个 / 门禁执行三个」= **口径分叉**。
    ⚠️ **历史记录**（变更记录 / 实施记录里的「原内容」）**不改写** → 不在扫描范围内。

    ⚠️ **反例**：把红线那处改回 `{three, ajv}` → 本用例**红**。
    """
    agents = _declared_dependency_set(
        _section(
            (REPO_ROOT / "AGENTS.md").read_text(encoding="utf-8"),
            "## 4. 共享层禁止事项",
        ),
        "共享层的运行期依赖集合 = ",
    )
    scheme = _declared_dependency_set(
        _section(
            (REPO_ROOT / "实施方案.md").read_text(encoding="utf-8"),
            "### 4.8 共享层禁止事项（红线）",
        ),
        "共享层的运行期依赖集合 = ",
    )
    gate = _declared_dependency_set(
        (REPO_ROOT / "scripts" / "check.mjs").read_text(encoding="utf-8"),
        "const SHARED_LAYER_REGISTERED_DEPENDENCIES = [",
    )
    assert agents == scheme, (
        f"红线与方案的依赖集合口径不一致：{sorted(agents)} vs {sorted(scheme)}（审计 BM4）"
    )
    assert agents == gate, (
        f"红线与门禁登记集合的依赖口径不一致：{sorted(agents)} vs {sorted(gate)}（审计 BM4）"
    )
    assert gate == frozenset({"three", "ajv", "ajv-formats"}), (
        f"共享层依赖集合 = {sorted(gate)}，与红线写死的三个包不符（审计 BM4）"
    )


def test_the_worker_never_claims_the_export_endpoint_is_unimplemented() -> None:
    """**worker 的注释不许说「导出端点尚未实现」**（审计 **BM3** · P3）。

    ⚠️ **端点已实现**（`POST /api/materials/{id}/export` · T21）→ 注释再这么说
    → 下一棒会**重新造一个端点**（重复实现 / 口径分叉）。
    ⚠️ **判据只锚在「同一行」**：端点与「尚未实现」**不许出现在同一行** ——
    「**处理器**尚未实现」（T27）是**另一件事**，不许被这条误伤。

    ⚠️ **反例**：把那段注释改回旧说法 → 本用例**红**。
    """
    source = (
        REPO_ROOT / "services" / "tool-worker" / "src" / "tool_worker" / "stages.py"
    ).read_text(encoding="utf-8")
    for number, line in enumerate(source.splitlines(), start=1):
        if "POST /api/materials/{id}/export" not in line:
            continue
        assert "尚未实现" not in line, (
            f"worker/stages.py 第 {number} 行说导出端点「尚未实现」—— "
            "审计 BM3：端点**已实现**（T21），未实现的是**处理器**（T27）"
        )


def _stages_source() -> str:
    """读 `worker/stages.py` 的源码。

    :returns: 源码文本
    """
    return (REPO_ROOT / "services" / "tool-worker" / "src" / "tool_worker" / "stages.py").read_text(
        encoding="utf-8"
    )


def _export_table_row(source: str) -> tuple[int, str] | None:
    """**阶段表里 `export` 那一行**（`reviewed` → `exported`）。

    ⚠️ **判据锚在这一行**（审计 **CF4 · P3**）：原来的判据是「**任意**含 `T27` 的行
      都不许出现『未实现』」→ 将来正当写「**T28** 的处理器**未实现**」会**假红**。

    :param source: `stages.py` 的源码
    :returns: `(行号, 那一行)`（`None` = 表里**没有**这一行 → 守门**失效**）
    """
    for number, line in enumerate(source.splitlines(), start=1):
        if not line.startswith("|"):
            continue
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if not cells or cells[0] != "`export`":
            continue
        if "`reviewed`" in line and "`exported`" in line:
            return number, line
    return None


def _export_row_unimplemented_claim(source: str) -> int | None:
    """**导轨那一行**里「未实现」的所在行号（`None` = 没有）。

    :param source: `stages.py` 的源码
    :returns: 行号（那一行没说「未实现」则 `None`）
    """
    row = _export_table_row(source)
    if row is None:
        return None
    number, line = row
    return number if "未实现" in line else None


def test_the_worker_never_claims_the_export_handler_is_unimplemented() -> None:
    """**worker 的阶段表不许说「导出处理器未实现」**（审计 **CC4 / CF4 · P3**）。

    ⚠️ **病灶**：`stages.py` 的模块 docstring **表格**里那行写着
    「T27 · 本棒**未实现**」，而**同一文件下方**的正文已经写着「已实现」
    → **同一文件自相矛盾** → 下一棒读这份表会得到「导出处理器还没做」的错误印象
    → 正是 **CA4** 要清的那类**旧口径**。

    ⚠️ **判据锚在「那张表的 `export` 那一行」**（审计 **CF4 · P3** 的缝）：
      「**任意**含 `T27` 的行都不许出现『未实现』」**过宽** → 将来正当写
      「**T28** 的处理器**未实现**」会**假红** → 判据必须**收窄到那一行**。

    ⚠️ **反例**：把那一行改回「T27 · 本棒未实现」→ 本用例**红**（见下面的自证用例）。
    """
    source = _stages_source()
    row = _export_table_row(source)
    assert row is not None, (
        "worker/stages.py 的阶段表里**必须还有** `export` 那一行 —— "
        "守门判据锚在那一行上（审计 CF4），行没了 = 守门**失效**"
    )
    number, line = row
    assert "未实现" not in line, (
        f"worker/stages.py 第 {number} 行说导出处理器「未实现」—— "
        "审计 CC4：处理器**已实现**（T27）→ "
        "同一文件里「表格说未实现 / 正文说已实现」= **自相矛盾**"
    )


def test_the_export_handler_guard_would_fail_on_the_old_wording() -> None:
    """**自证 ①**：把那一行改回旧口径 → 守门**必须**判红（审计 **CF4 · P3**）。

    ⚠️ **为什么要有这一条**：守门「有牙」不是靠**相信**，而是靠**变异实测**
      （审计 **B4** 的做法）→ 这里把**真实文件内容**在**内存里**改回旧口径
      → 断言判据**抓得到** → 守门**有牙**。

    ⚠️ **不许**改真树（审计纪律：**变异只在副本 / 内存里**做）。
    """
    source = _stages_source()
    marker = "✅ **已实现**"
    assert source.count(marker) == 1, (
        f"阶段表那一行的措辞变了（`{marker}` 出现 {source.count(marker)} 次）—— 自证失效"
    )
    mutated = source.replace(marker, "本棒**未实现**")
    assert _export_row_unimplemented_claim(mutated) is not None, (
        "把导轨那一行改回「未实现」→ 守门**必须**判红（审计 CF4）—— 现在它**没**判红 = 守门**没牙**"
    )


def test_the_export_handler_guard_does_not_flag_other_lines() -> None:
    """**自证 ②**：别处正当写「处理器未实现」→ 守门**不许**红（审计 **CF4 · P3**）。

    ⚠️ **这就是审计方指的那条缝**：原来的判据扫「**任意**含 `T27` 的行」
      → 将来在正文里正当写「**T28** 的处理器**未实现**」→ **假红**
      → 守门必须**只**看阶段表里 `export` 那一行。
    """
    source = _stages_source()
    original = "⚠️ **导出的「处理器」已实现**（**T27** · 实施计划 §11）"
    assert original in source, "正文那一段措辞变了 —— 自证失效"
    mutated = source.replace(
        original,
        "⚠️ **导出的「处理器」未实现**（**T28** · 下一棒才做）",
    )
    assert _export_row_unimplemented_claim(mutated) is None, (
        "正文里正当写「未实现」→ 守门**不许**红（审计 CF4）—— 现在它**红**了 = 判据**过宽**"
    )


def test_the_scheme_section_5_4_matches_the_wired_assembly_facts() -> None:
    """**方案 §5.4 不许再说「组包尚未接线」**（审计 **BV2** · **P2**）。

    ⚠️ **为什么承重**：那句写的是**接线前**的事实 → 与**代码事实**（`T21-B1` 已落地）
    **相反** → 照散文判断会以为「没有任何素材有 package」→ **状态标签与事实不符**且**不报错**。

    ⚠️ **反例 ①**：把 §5.4 那两句改回旧措辞 → 本用例**红**。
    ⚠️ **反例 ②**：把产物落点改回 `jobs/<job_id>/package.json`（当成事实）→ 本用例**红**。
    """
    scheme = _section(
        (REPO_ROOT / "实施方案.md").read_text(encoding="utf-8"),
        "### 5.4 SQLite 表",
    )
    assert "尚未接线" not in scheme, "方案 §5.4 不许再说「组包尚未接线」（审计 BV2）"
    assert "[ ] T21-B1" not in scheme, "方案 §5.4 不许再指向 `[ ] T21-B1`（那条已关闭）"
    assert "已接线" in scheme, "方案 §5.4 必须写明组包**已接线**（审计 BV2）"
    assert "materials/<material_id>/package.json" in scheme, (
        "方案 §5.4 的产物落点必须是 `materials/<material_id>/package.json`"
        "（与代码事实、计划附录 B **三方一致** · 审计 BV2）"
    )
    if "jobs/<job_id>/package.json" in scheme:
        assert "是错的" in scheme, (
            "旧落点只许作为**订正说明**出现（不许当成事实）—— 审计 BV2："
            "写成 `jobs/` 就是「两份包」= 两处各说各话 = 素材永远读不出来且不报错"
        )


def test_the_scheme_facing_override_interval_is_half_open() -> None:
    """**方案 §3.2 的 `facing_overrides` 区间口径 = 半开**（审计 **BY1 · P3**）。

    ⚠️ **为什么承重**：那一行原先写「闭区间」→ 照它理解会**多跳一帧**
    → 不变式 ⑧ 的覆盖率悄悄变低、**且不报错**（本项目反复出现的那一类）。

    ⚠️ **唯一真相源 = schema**（它的 `facing_override.end` 描述明写「`end` 是开区间」）
    → 方案必须与它**一致**，并**交叉引用**它（读者不必翻 schema 才知道是半开）。

    ⚠️ **反例**：把方案那一行改回「闭区间」→ 本用例**红**。
    """
    scheme = (REPO_ROOT / "实施方案.md").read_text(encoding="utf-8")
    lines = scheme.splitlines()
    index = next(
        position
        for position, line in enumerate(lines)
        if "start / end = 覆盖区间的**绝对时间**" in line
    )
    window = "\n".join(lines[index : index + 10])
    assert "闭区间" not in window, (
        "方案 §3.2 的 `facing_overrides` 区间口径不许写「闭区间」"
        "（审计 BY1：真相源 = schema 的 `end` 描述 = **开区间** → 照方案理解会多跳一帧）"
    )
    assert "半开" in window, "方案 §3.2 必须写明区间是**半开**（`start` 闭 / `end` 开）"
    assert "schema/material.schema.json" in window, (
        "方案 §3.2 必须**交叉引用**唯一真相源（schema 的 `facing_override.end` 描述）"
    )
    assert "[start × fps, end × fps)" in window, "方案 §3.2 必须写明**覆盖帧区间**的公式（半开）"

    schema = json.loads((REPO_ROOT / "schema" / "material.schema.json").read_text(encoding="utf-8"))
    end_description = schema["$defs"]["facing_override"]["properties"]["end"]["description"]
    assert "开区间" in end_description, (
        "唯一真相源（schema 的 `facing_override.end` 描述）必须写明是**开区间**"
    )
