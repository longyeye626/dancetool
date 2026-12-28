"""**前端源码里的硬编码状态字面量**（审计 **BK4** · P3）。

⚠️ **病灶**：`BI5` 那条源码级用例**只扫一个文件**（`MaterialLibrary.tsx`）
· **不覆盖反引号**（模板字符串）· **会被注释里的字面量误伤**
→ 守门**太窄**（绕过）**又太脆**（误伤）。

⚠️ **本文件守三件事**：

① **扫描范围 = 全部前端源码**（`tool-web/src/**` 的 `*.ts` / `*.tsx`）；
② **能区分注释与代码**：注释里的字面量**不算**（否则守门会**误伤**自己）；
③ **能覆盖反引号**（模板字符串）—— 审计方实测「把状态写成模板字符串 → 绕过」。

⚠️ **为什么状态字面量不许留在前端**：作业的「可重试 / 可取消」是**后端状态机**的事
→ 前端自带一份 = **界面比后端宽 / 窄**（审计 **BI5** 的同一族病灶）→ **从后端取**。
"""

from __future__ import annotations

from pathlib import Path

from helpers import REPO_ROOT
from tool_api.stages import JOB_STATUSES, MATERIAL_STATUSES

#: **前端源码目录**（扫描范围 = **全部**前端源码）。
FRONTEND_SRC: Path = REPO_ROOT / "tool-web" / "src"

#: **不许硬编码的状态字面量**（作业状态 + 素材状态）。
FORBIDDEN_LITERALS: tuple[str, ...] = (*JOB_STATUSES, *MATERIAL_STATUSES)

#: 引号字符（单引号 / 双引号 / 反引号）。
_QUOTES = ("'", '"', "`")


def _take_expression(text: str, index: int, line: int) -> tuple[str, int, int]:
    """取模板字符串里 `${…}` 的**插值表达式**（到配对的 `}` 为止）。

    :param text: 源码
    :param index: `${` 之后的位置
    :param line: 当前行号
    :returns: （表达式文本 · 结束位置 · 结束行号）
    """
    depth = 1
    start = index
    length = len(text)
    while index < length and depth > 0:
        char = text[index]
        if char == "\n":
            line += 1
        elif char in _QUOTES:
            quote = char
            index += 1
            while index < length and text[index] != quote:
                if text[index] == "\\":
                    index += 1
                index += 1
        elif char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                break
        index += 1
    return text[start:index], index + 1, line


def _scan_literals(text: str, base_line: int = 1) -> list[tuple[str, int]]:
    """抽出源码里的**字符串字面量**与**模板字符串**（**跳过注释**）。

    ⚠️ **为什么自己写扫描器**：正则分不清「注释里的字面量」与「代码里的字面量」
    → 必须**按词法**走一遍。

    :param text: 源码
    :param base_line: 起始行号（递归扫插值时用）
    :returns: （字面量内容 · 行号）列表
    """
    literals: list[tuple[str, int]] = []
    index = 0
    length = len(text)
    line = base_line
    while index < length:
        char = text[index]
        if char == "\n":
            line += 1
            index += 1
            continue
        # 行注释
        if char == "/" and index + 1 < length and text[index + 1] == "/":
            while index < length and text[index] != "\n":
                index += 1
            continue
        # 块注释
        if char == "/" and index + 1 < length and text[index + 1] == "*":
            index += 2
            while index + 1 < length and not (text[index] == "*" and text[index + 1] == "/"):
                if text[index] == "\n":
                    line += 1
                index += 1
            index += 2
            continue
        # 单引号 / 双引号
        if char in ("'", '"'):
            quote = char
            index += 1
            start_line = line
            buffer: list[str] = []
            while index < length and text[index] != quote:
                if text[index] == "\\":
                    index += 1
                    if index < length:
                        buffer.append(text[index])
                        index += 1
                    continue
                if text[index] == "\n":
                    line += 1
                buffer.append(text[index])
                index += 1
            index += 1
            literals.append(("".join(buffer), start_line))
            continue
        # 反引号（模板字符串）
        if char == "`":
            index += 1
            quasi_line = line
            buffer: list[str] = []
            while index < length:
                current = text[index]
                if current == "\\":
                    index += 2
                    continue
                if current == "$" and index + 1 < length and text[index + 1] == "{":
                    # ⚠️ **每一段「准文字」单独记**（不把插值两侧拼起来）
                    # → 拼接会**掩盖**「哪一段是状态字面量」。
                    if buffer:
                        literals.append(("".join(buffer), quasi_line))
                        buffer = []
                    expression, index, line = _take_expression(text, index + 2, line)
                    literals.extend(_scan_literals(expression, line))
                    quasi_line = line
                    continue
                if current == "`":
                    index += 1
                    break
                if current == "\n":
                    line += 1
                    quasi_line = line
                buffer.append(current)
                index += 1
            if buffer:
                literals.append(("".join(buffer), quasi_line))
            continue
        index += 1
    return literals


def _frontend_sources() -> list[Path]:
    """**全部**前端源码文件（`*.ts` / `*.tsx`）。

    :returns: 文件列表
    """
    return sorted(
        path
        for path in FRONTEND_SRC.rglob("*")
        if path.suffix in {".ts", ".tsx"} and path.is_file()
    )


def test_the_scanner_sees_code_but_ignores_comments() -> None:
    """**扫描器自证**（审计 **BK4** · P3 · 「反例用例自带」）。

    ⚠️ **为什么这条承重**：扫描器**自己**判错 → 守门**全是假绿 / 假红**
    → 所以它的判据**必须自带反例**。

    ⚠️ **反例 ①**：注释里写状态字面量 → **不许**被算进去（否则守门误伤）；
    ⚠️ **反例 ②**：代码里写状态字面量 → **必须**被算进去；
    ⚠️ **反例 ③**：**反引号**（模板字符串）里写 → **必须**被算进去
    （审计方实测「写成模板字符串 → 绕过」）。
    """
    in_comment = "// 这行注释提到 'failed' 与 \"canceled\"\nconst a = 1;\n"
    found = [literal for literal, _ in _scan_literals(in_comment)]
    assert "failed" not in found, "注释里的字面量**不许**被算进去（审计 BK4：守门不许误伤）"
    assert "canceled" not in found

    in_code = "const a = 'failed';\n"
    found = [literal for literal, _ in _scan_literals(in_code)]
    assert "failed" in found, "代码里的字面量**必须**被算进去"

    in_block_comment = "/* 'draft' */\nconst b = 2;\n"
    found = [literal for literal, _ in _scan_literals(in_block_comment)]
    assert "draft" not in found, "块注释里的字面量**不许**被算进去"

    in_template = "const c = `failed`;\n"
    found = [literal for literal, _ in _scan_literals(in_template)]
    assert "failed" in found, "反引号里的字面量**必须**被算进去（审计 BK4：模板字符串不许绕过）"

    in_interpolation = "const d = `${'failed'}`;\n"
    found = [literal for literal, _ in _scan_literals(in_interpolation)]
    assert "failed" in found, "插值里的字面量**必须**被算进去"

    in_quasi = "const e = `${x}failed`;\n"
    found = [literal for literal, _ in _scan_literals(in_quasi)]
    assert "failed" in found, "插值**旁边**的准文字里的字面量**必须**被算进去"
    found = [literal for literal, _ in _scan_literals(in_interpolation)]
    assert "failed" in found, "插值里的字面量**必须**被算进去"


def test_no_frontend_source_hardcodes_a_status_literal() -> None:
    """**前端源码里不许出现硬编码的状态字面量**（审计 **BK4** · P3）。

    ⚠️ **为什么**：作业的「可重试 / 可取消」与素材的「可导出」都是**后端**说了算
    → 前端自带一份 = **界面比后端宽 / 窄** = **各说各话**（审计 BI5 的同一族）。

    ⚠️ **反例 ①**：在**新增**的文件里写 `job.status === 'failed'` → 本用例**红**；
    ⚠️ **反例 ②**：把状态写成**模板字符串** → 本用例**红**；
    ⚠️ **反例 ③**：把状态写进**注释** → 本用例**绿**（**不许**误伤）。
    """
    offenders: list[str] = []
    for path in _frontend_sources():
        text = path.read_text(encoding="utf-8")
        for literal, line in _scan_literals(text):
            if literal in FORBIDDEN_LITERALS:
                relative = path.relative_to(REPO_ROOT)
                offenders.append(f"{relative}:{line} → {literal!r}")
    assert not offenders, (
        "前端源码里不许硬编码状态字面量："
        + "、".join(offenders)
        + "（审计 BK4：状态集合只有后端那一份 → 前端从端点取）"
    )


def test_the_scan_covers_every_frontend_source_file() -> None:
    """**扫描范围不许被悄悄缩小**（审计 **BK4** · P3）。

    ⚠️ **反例**：把扫描范围改回**一个文件** → 新增的组件**不受守** → 本用例**红**。
    """
    sources = _frontend_sources()
    assert len(sources) >= 6, f"前端源码文件数异常（扫描范围可能被缩小）：{len(sources)}"
    names = {path.name for path in sources}
    for expected in ("JobQueue.tsx", "App.tsx", "MaterialLibrary.tsx", "client.ts"):
        assert expected in names, f"前端源码 {expected} 不在扫描范围里（审计 BK4）"
