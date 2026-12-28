"""**前端源码里的硬编码状态**（审计 **BK4** · **P3** · **BL4** · **P3**）。

⚠️ **病灶**：`BI5` 那条源码级用例**只扫一个文件**（`MaterialLibrary.tsx`）
· **不覆盖反引号**（模板字符串）· **会被注释里的字面量误伤**
→ 守门**太窄**（绕过）**又太脆**（误伤）。

⚠️ **本文件守四件事**：

① **扫描范围 = 全部前端源码**（`tool-web/src/**` 的 `*.ts` / `*.tsx`）；
② **能区分注释与代码**：注释里的字面量**不算**（否则守门会**误伤**自己）；
③ **能覆盖反引号**（模板字符串）—— 审计方实测「把状态写成模板字符串 → 绕过」；
④ **能覆盖「标识符位置」与「拼接」**（审计 **BL4**）—— 审计方实测**三种形态全部绕过**：
   标识符键的对象字面量（`{ failed: '失败' }`）· 字符串拼接（`'fail' + 'ed'`）·
   模板拼接（`` `fail${'ed'}` ``）。

⚠️ **为什么状态不许留在前端**：作业的「可重试 / 可取消」是**后端状态机**的事
→ 前端自带一份 = **界面比后端宽 / 窄**（审计 **BI5** 的同一族病灶）→ **从后端取**。
"""

from __future__ import annotations

from pathlib import Path
from typing import NamedTuple

from helpers import REPO_ROOT
from tool_api.stages import JOB_STATUSES, MATERIAL_STATUSES

#: **前端源码目录**（扫描范围 = **全部**前端源码）。
FRONTEND_SRC: Path = REPO_ROOT / "tool-web" / "src"

#: **不许硬编码的状态**（作业状态 + 素材状态）。
FORBIDDEN_LITERALS: tuple[str, ...] = (*JOB_STATUSES, *MATERIAL_STATUSES)

#: 引号字符（单引号 / 双引号 / 反引号）。
_QUOTES = ("'", '"', "`")

#: 标识符的**首字符**（含 `$` —— TS 允许 `$` 开头的标识符）。
_IDENT_START = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ_$"
#: 标识符的**续字符**。
_IDENT_BODY = _IDENT_START + "0123456789"


class _Token(NamedTuple):
    """源码里的一个**记号**。

    :param kind: `string`（字符串字面量）/ `ident`（标识符）/ `punct`（标点）
    :param value: 记号的值（字符串 = **去掉转义反斜杠**后的内容）
    :param line: 行号（**从 1 起**）
    """

    kind: str
    value: str
    line: int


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


def _take_string(text: str, index: int, line: int) -> tuple[str, int, int]:
    """取一个**字符串字面量**的内容（**单引号 / 双引号**）。

    ⚠️ **为什么不解码转义**：这里只判「这段文字**是不是**某个状态名」
    → 逐字符去反斜杠就够（与旧扫描器的口径一致 → 不改变既有判据）。

    :param text: 源码
    :param index: 起始引号的位置
    :param line: 当前行号
    :returns: （内容 · 结束位置 · 结束行号）
    """
    quote = text[index]
    index += 1
    buffer: list[str] = []
    length = len(text)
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
    return "".join(buffer), index + 1, line


def _template_tokens(text: str, index: int, line: int) -> tuple[list[_Token], int, int]:
    """取一个**模板字符串**（反引号）里的记号。

    ⚠️ **为什么模板要单独处理**：模板里既有「准文字」又有「插值」
    → 插值里**可能藏着状态字面量**（`` `${'failed'}` ``）→ 两者**都要扫**。

    ⚠️ **为什么插值里的纯字符串要与相邻准文字拼起来**：那是**常量折叠**
    → `` `fail${'ed'}` `` 的值就是 `failed`（审计 **BL4** 的实测形态之一）。

    :param text: 源码
    :param index: 起始反引号的位置
    :param line: 当前行号
    :returns: （记号列表 · 结束位置 · 结束行号）
    """
    tokens: list[_Token] = []
    # ⚠️ **两段缓冲**：`chunk` = 当前这一段准文字（**单独记** → 「`状态：${'failed'}`」
    # 看得见）；`parts` = **折叠**用的全部片段（准文字 + 纯字符串插值）
    # → 「`fail${'ed'}`」折叠成 `failed` 也看得见（审计 **BL4**）。
    chunk: list[str] = []
    parts: list[str] = []
    index += 1
    quasi_line = line
    length = len(text)
    while index < length:
        char = text[index]
        if char == "\\":
            index += 2
            continue
        if char == "$" and index + 1 < length and text[index + 1] == "{":
            if chunk:
                tokens.append(_Token("string", "".join(chunk), quasi_line))
                chunk = []
            expression, index, line = _take_expression(text, index + 2, line)
            inner = _tokenize(expression, line)
            if len(inner) == 1 and inner[0].kind == "string":
                tokens.append(inner[0])
                parts.append(inner[0].value)
            else:
                tokens.extend(inner)
                # ⚠️ **插值里不是纯字符串** → 折叠**到此为止**（不猜它的值）。
                if parts:
                    tokens.append(_Token("string", "".join(parts), quasi_line))
                    parts = []
            quasi_line = line
            continue
        if char == "`":
            index += 1
            break
        if char == "\n":
            line += 1
            quasi_line = line
        chunk.append(char)
        parts.append(char)
        index += 1
    if chunk:
        tokens.append(_Token("string", "".join(chunk), quasi_line))
    if parts:
        tokens.append(_Token("string", "".join(parts), quasi_line))
    return tokens, index, line


def _tokenize(text: str, base_line: int = 1) -> list[_Token]:
    """把源码切成**记号**（**跳过注释**）。

    ⚠️ **为什么自己写扫描器**：正则分不清「注释里的字面量」与「代码里的字面量」
    → 必须**按词法**走一遍。

    :param text: 源码
    :param base_line: 起始行号（递归扫插值时用）
    :returns: 记号列表
    """
    tokens: list[_Token] = []
    index = 0
    length = len(text)
    line = base_line
    while index < length:
        char = text[index]
        if char == "\n":
            line += 1
            index += 1
            continue
        # ⚠️ **空白不算记号**：否则「`字符串 + 字符串`」会被空格**劈开**
        # → 常量折叠**折不起来**（审计 BL4 的拼接形态就折不出来）。
        if char in " \t\r":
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
            start_line = line
            value, index, line = _take_string(text, index, line)
            tokens.append(_Token("string", value, start_line))
            continue
        # 反引号（模板字符串）
        if char == "`":
            template_tokens, index, line = _template_tokens(text, index, line)
            tokens.extend(template_tokens)
            continue
        # 标识符
        if char in _IDENT_START:
            start = index
            while index < length and text[index] in _IDENT_BODY:
                index += 1
            tokens.append(_Token("ident", text[start:index], line))
            continue
        # 其它（标点 / 数字 …）
        tokens.append(_Token("punct", char, line))
        index += 1
    return tokens


def _fold_concatenations(tokens: list[_Token]) -> list[_Token]:
    """把「字符串 `+` 字符串」**常量折叠**（审计 **BL4** · **P3**）。

    ⚠️ **为什么折叠**：把状态**拼**出来是最自然的绕过形态（`'fail' + 'ed'`）
    → 折叠后就是 `failed` → 守门**看得见**。

    ⚠️ **只折「字符串 + 字符串」**：中间夹着别的表达式（`'fail' + x`）
    → **折不出常量** → 不折（不猜）。

    :param tokens: 记号列表
    :returns: 折叠后的记号列表
    """
    folded: list[_Token] = []
    index = 0
    while index < len(tokens):
        token = tokens[index]
        if token.kind != "string":
            folded.append(token)
            index += 1
            continue
        parts = [token.value]
        cursor = index + 1
        while (
            cursor + 1 < len(tokens)
            and tokens[cursor].kind == "punct"
            and tokens[cursor].value == "+"
            and tokens[cursor + 1].kind == "string"
        ):
            parts.append(tokens[cursor + 1].value)
            cursor += 2
        folded.append(_Token("string", "".join(parts), token.line))
        index = cursor
    return folded


def _scan_literals(text: str, base_line: int = 1) -> list[tuple[str, int]]:
    """抽出源码里的**字符串字面量**与**模板字符串**（**跳过注释** · **含折叠**）。

    :param text: 源码
    :param base_line: 起始行号（递归扫插值时用）
    :returns: （字面量内容 · 行号）列表
    """
    tokens = _fold_concatenations(_tokenize(text, base_line))
    return [(token.value, token.line) for token in tokens if token.kind == "string"]


def _scan_identifiers(text: str, base_line: int = 1) -> list[tuple[str, int]]:
    """抽出源码里的**标识符**（**跳过注释与字符串**）。

    ⚠️ **为什么标识符也要扫**（审计 **BL4**）：前端写「**状态 → 文案**」映射表
    最自然的形式就是**标识符键**（`{ failed: '失败' }`）→ 状态名**根本不是字符串**
    → 只扫字符串字面量**看不见**它（审计方的实测：这一形态**绿**）。

    :param text: 源码
    :param base_line: 起始行号（递归扫插值时用）
    :returns: （标识符 · 行号）列表
    """
    tokens = _tokenize(text, base_line)
    return [(token.value, token.line) for token in tokens if token.kind == "ident"]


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
    """**扫描器自证**（审计 **BK4 / BL4** · **P3** · 「反例用例自带」）。

    ⚠️ **为什么这条承重**：扫描器**自己**判错 → 守门**全是假绿 / 假红**
    → 所以它的判据**必须自带反例**。

    ⚠️ **反例 ①**：注释里写状态字面量 → **不许**被算进去（否则守门误伤）；
    ⚠️ **反例 ②**：代码里写状态字面量 → **必须**被算进去；
    ⚠️ **反例 ③**：**反引号**（模板字符串）里写 → **必须**被算进去
    （审计方实测「写成模板字符串 → 绕过」）；
    ⚠️ **反例 ④**：**标识符键**的对象字面量 → **必须**被算进去（审计 **BL4**）；
    ⚠️ **反例 ⑤**：**字符串拼接**（`'fail' + 'ed'`）→ **必须**被算进去（审计 **BL4**）；
    ⚠️ **反例 ⑥**：**模板拼接**（`` `fail${'ed'}` ``）→ **必须**被算进去（审计 **BL4**）。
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

    # —— 审计 **BL4** 的三种绕过形态 ——
    identifier_key = "const labels = { failed: '失败', done: '完成' };\n"
    found = [name for name, _ in _scan_identifiers(identifier_key)]
    assert "failed" in found, (
        "**标识符键**的对象字面量**必须**被算进去（审计 BL4：最自然的绕过形态）"
    )
    assert "done" in found

    concatenation = "const s = 'fail' + 'ed';\n"
    found = [literal for literal, _ in _scan_literals(concatenation)]
    assert "failed" in found, "**字符串拼接**折叠后**必须**被算进去（审计 BL4）"

    template_concatenation = "const t = `fail${'ed'}`;\n"
    found = [literal for literal, _ in _scan_literals(template_concatenation)]
    assert "failed" in found, "**模板拼接**折叠后**必须**被算进去（审计 BL4）"


def test_no_frontend_source_hardcodes_a_status_literal() -> None:
    """**前端源码里不许出现硬编码的状态字面量**（审计 **BK4 / BL4** · **P3**）。

    ⚠️ **为什么**：作业的「可重试 / 可取消」与素材的「可导出」都是**后端**说了算
    → 前端自带一份 = **界面比后端宽 / 窄** = **各说各话**（审计 BI5 的同一族）。

    ⚠️ **反例 ①**：在**新增**的文件里写 `job.status === 'failed'` → 本用例**红**；
    ⚠️ **反例 ②**：把状态写成**模板字符串** → 本用例**红**；
    ⚠️ **反例 ③**：把状态**拼**出来（`'fail' + 'ed'`）→ 本用例**红**（审计 **BL4**）；
    ⚠️ **反例 ④**：把状态写进**注释** → 本用例**绿**（**不许**误伤）。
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
        + "（审计 BK4 / BL4：状态集合只有后端那一份 → 前端从端点取）"
    )


def test_no_frontend_source_uses_a_status_name_as_an_identifier() -> None:
    """**前端源码里不许把状态名当标识符用**（审计 **BL4** · **P3**）。

    ⚠️ **为什么这条承重**：前端写「**状态 → 文案**」映射表最自然的形式是
    **标识符键**（`{ failed: '失败', done: '完成' }`）→ 状态名**根本不是字符串**
    → 只扫字符串字面量的守门**看不见**它（审计方的实测：这一形态**绿**）。

    ⚠️ **反例**：在**新增**的前端文件里写 `const labels = { failed: '失败' };`
    → 本用例**红**。
    """
    offenders: list[str] = []
    for path in _frontend_sources():
        text = path.read_text(encoding="utf-8")
        for name, line in _scan_identifiers(text):
            if name in FORBIDDEN_LITERALS:
                relative = path.relative_to(REPO_ROOT)
                offenders.append(f"{relative}:{line} → {name!r}")
    assert not offenders, (
        "前端源码里不许把状态名当标识符用："
        + "、".join(offenders)
        + "（审计 BL4：标识符键的对象字面量 = 前端自带一份状态清单）"
    )


def test_the_scan_covers_every_frontend_source_file() -> None:
    """**扫描范围不许被悄悄缩小**（审计 **BK4** · **P3**）。

    ⚠️ **反例**：把扫描范围改回**一个文件** → 新增的组件**不受守** → 本用例**红**。
    """
    sources = _frontend_sources()
    assert len(sources) >= 6, f"前端源码文件数异常（扫描范围可能被缩小）：{len(sources)}"
    names = {path.name for path in sources}
    for expected in ("JobQueue.tsx", "App.tsx", "MaterialLibrary.tsx", "client.ts"):
        assert expected in names, f"前端源码 {expected} 不在扫描范围里（审计 BK4）"
