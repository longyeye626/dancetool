"""**源码注释里的口径 ↔ 代码事实**（审计 **CA4 · P3**）。

⚠️ **病灶**：三处**旧口径**与代码**分叉** ——

1. `tool_api/candidates.py` 的**模块 docstring** 写「先查
   `annotation_write.ALLOWED_PATCH_FIELDS` 是否含 `beats`」
   → 代码查的是 **`eight_counts`**（审计 **BZ6** 改的）→ **同一模块里两处各说各话**；
2. `tool_api/app.py` 的**端点 docstring** 写「先查写回允许集里有没有 `beats`」
   → 同一处旧口径；
3. `tool_api/db.py` 写「**五张表**」→ 下面列了**六张**（`job_files` 是 T20-B1 新增）。

⚠️ **①②的病灶就是 BZ6 的原病灶**：查 `beats` → 那个键**恒在**允许集里
→ 兜底分支**永远不触发**（死代码）→ **文档等于在劝人把 BZ6 改回去**。

⚠️ **本文件守的不是「某一句话」**：每条都锚在**可判定的形式**上 ——

* 守卫键**从代码里抽出来**（不许写死）→ 注释里声称的键**必须等于**它；
* 表的张数**从建表语句数出来** → docstring 声称的张数**必须等于**它。

→ **措辞可以打磨，形式不许退让**（与 `test_plan_contract.py` 里那条守门同款）。
"""

from __future__ import annotations

import re
from pathlib import Path

from helpers import SOURCE_DIR

#: **候选模块**（存在性守卫查的键 = 真正写回用的键 · 审计 **BZ6**）。
CANDIDATES_PY: Path = SOURCE_DIR / "candidates.py"

#: **API 端点模块**（端点 docstring 的旧口径）。
APP_PY: Path = SOURCE_DIR / "app.py"

#: **库结构模块**（表数口径）。
DB_PY: Path = SOURCE_DIR / "db.py"

#: **代码里那个存在性守卫**（`if "<键>" not in annotation_write.ALLOWED_PATCH_FIELDS:`）。
_GUARD_KEY_RE = re.compile(
    r"if\s+[\"'](?P<key>[A-Za-z_][A-Za-z0-9_]*)[\"']\s+not\s+in\s+"
    r"annotation_write\.ALLOWED_PATCH_FIELDS"
)

#: **注释里声称「查的是哪个键」**（两种措辞都算）。
_CLAIMED_KEY_RE = re.compile(r"(?:是否含|有没有|是否包含)[^\w]{0,8}(?P<key>[A-Za-z_][A-Za-z0-9_]*)")

#: **建表语句**（数表数用）。
_CREATE_TABLE_RE = re.compile(r"CREATE TABLE IF NOT EXISTS\s+(?P<name>[A-Za-z_][A-Za-z0-9_]*)")

#: **docstring 里声称的张数**（`**N 张表**`）。
_CLAIMED_TABLE_COUNT_RE = re.compile(r"\*\*(?P<count>[一二三四五六七八九十]+|\d+)\s*张表\*\*")


def _read(path: Path) -> str:
    """读一个源码文件（**UTF-8**）。

    :param path: 文件路径
    :returns: 文本
    """
    return path.read_text(encoding="utf-8")


def _module_docstring(path: Path) -> str:
    """取一个模块的**顶层 docstring**。

    :param path: 文件路径
    :returns: docstring 文本（没有则为空串）
    """
    text = _read(path)
    match = re.search(r'^\s*"""(?P<body>.*?)"""', text, re.DOTALL)
    if match is None:
        return ""
    return match.group("body")


def _guard_key_in_code() -> str:
    """**代码里那个存在性守卫查的键**（**从源码抽出来** · 不许写死）。

    :returns: 键名
    """
    matches = _GUARD_KEY_RE.findall(_read(CANDIDATES_PY))
    assert len(matches) == 1, (
        f"存在性守卫**必须恰好一处**（锚点唯一）· 实测 {len(matches)} 处：{matches}"
    )
    return matches[0]


def _claimed_keys(text: str) -> list[str]:
    """取注释里**声称要查的键**。

    :param text: 文本
    :returns: 键名列表
    """
    return [match.group("key") for match in _CLAIMED_KEY_RE.finditer(text)]


def test_the_guard_key_in_code_is_unique() -> None:
    """**守卫键在代码里恰好一处**（锚点唯一 → 口径可判）。

    ⚠️ **反例**：把守卫复制成两处（改一处、另一处还在）→ 本用例**红**。
    """
    key = _guard_key_in_code()
    assert key, "存在性守卫的键名**不许**为空"


def test_candidates_module_docstring_names_the_real_guard_key() -> None:
    """**模块 docstring 声称的守卫键 = 代码里那个**（审计 **CA4**）。

    ⚠️ **正例**：docstring 声称的键 == 代码里的键；
    ⚠️ **反例**：docstring 写「是否含 `beats`」而代码查 `eight_counts` → 本用例**红**。
    """
    guard_key = _guard_key_in_code()
    docstring = _module_docstring(CANDIDATES_PY)
    claimed = _claimed_keys(docstring)
    assert claimed, "模块 docstring **必须**说清楚存在性守卫查的是哪个键（CA4）"
    wrong = [key for key in claimed if key != guard_key]
    assert not wrong, (
        f"模块 docstring 声称的守卫键 {wrong} 与代码事实 {guard_key!r} **不一致**"
        "（CA4：旧口径 = BZ6 病灶的说明书 → 照着它改代码会把守卫改回死代码）"
    )


def test_app_endpoint_docstring_names_the_real_guard_key() -> None:
    """**端点 docstring 声称的守卫键 = 代码里那个**（审计 **CA4**）。

    ⚠️ **正例**：端点 docstring 与代码一致；
    ⚠️ **反例**：端点 docstring 写「有没有 `beats`」→ 本用例**红**。
    """
    guard_key = _guard_key_in_code()
    text = _read(APP_PY)
    claimed = _claimed_keys(text)
    assert claimed, "端点 docstring **必须**说清楚存在性守卫查的是哪个键（CA4）"
    wrong = [key for key in claimed if key != guard_key]
    assert not wrong, (
        f"端点 docstring 声称的守卫键 {wrong} 与代码事实 {guard_key!r} **不一致**（CA4）"
    )


def test_db_docstring_table_count_matches_the_code() -> None:
    """**db.py 声称的张数 = 实际建表语句数**（审计 **CA4**）。

    ⚠️ **正例**：docstring 说「六张表」→ 源码里恰好六条 `CREATE TABLE`；
    ⚠️ **反例**：加一张表却不改 docstring → 本用例**红**；
    ⚠️ **反例**：docstring 写回「五张表」→ 本用例**红**。
    """
    text = _read(DB_PY)
    names = _CREATE_TABLE_RE.findall(text)
    assert names, "源码里**必须**有建表语句（否则这条守门没有意义）"
    match = _CLAIMED_TABLE_COUNT_RE.search(_module_docstring(DB_PY))
    assert match is not None, "db.py 的模块 docstring **必须**写明表数（CA4）"
    claimed = match.group("count")
    digits = {
        "一": 1,
        "二": 2,
        "三": 3,
        "四": 4,
        "五": 5,
        "六": 6,
        "七": 7,
        "八": 8,
        "九": 9,
        "十": 10,
    }
    claimed_count = int(claimed) if claimed.isdigit() else digits[claimed]
    assert claimed_count == len(names), (
        f"db.py 声称 {claimed_count} 张表，源码里实际 {len(names)} 张（{names}）"
        "（CA4：旧口径与代码分叉）"
    )
