"""**数据面文案不许带 markdown 强调标记**（审计 **CE2 · P3**）。

⚠️ **病灶**：后端给界面的文案里带着 `**`（markdown 的强调标记）
   → 界面是**纯文本渲染**（React 默认 · 没有 markdown 渲染器）
   → 星号**裸露**给用户看（审计方实测：**21 处** · 后端 **20** + 前端 **1**）。

⚠️ **口径**：**后端数据面文案不带 markdown**（留痕是 JSON · 不是文档）
   → 本守卫锁住那两个模块（`candidates.py` / `handlers.py`）
   → **别的**路径（管线报错 / 历史留痕）由**前端那处纯文本兜底**接着
   （`tool-web/src/editor/plainText.ts` · 审计 **CE2 · P3** 的修法是「双管齐下」）。

⚠️ **判据分型**：**拒绝型**（数据面文案里出现 `**` → 红）。
"""

from __future__ import annotations

import ast
from pathlib import Path

from helpers import REPO_ROOT

#: **不许带 markdown 强调标记的两个模块**（数据面文案都在这两个文件里）。
DATA_PLANE_MODULES: tuple[Path, ...] = (
    REPO_ROOT / "services" / "tool-api" / "src" / "tool_api" / "candidates.py",
    REPO_ROOT / "services" / "tool-worker" / "src" / "tool_worker" / "handlers.py",
)


def _data_plane_strings(source: str) -> list[tuple[int, str]]:
    """捞出源码里「**不是 docstring**」的字符串常量（注释不是字符串常量 · 天然被排除）。

    :param source: 源码文本
    :returns: `(行号, 文本)` 的列表
    """
    tree = ast.parse(source)
    docstrings: set[tuple[int, int]] = set()
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Module | ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef)
            and ast.get_docstring(node, clean=False) is not None
        ):
            statement = node.body[0]
            docstrings.add((statement.lineno, statement.end_lineno or statement.lineno))
    found: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Constant) or not isinstance(node.value, str):
            continue
        if any(start <= node.lineno <= end for start, end in docstrings):
            continue
        found.append((node.lineno, node.value))
    return found


def _markdown_offenders(source: str) -> list[tuple[int, str]]:
    """扫源码里带 `**` 的**数据面**文案。

    :param source: 源码文本
    :returns: `(行号, 文本)` 的列表（空 = 干净）
    """
    return [(lineno, value) for lineno, value in _data_plane_strings(source) if "**" in value]


def test_the_data_plane_text_has_no_markdown_emphasis() -> None:
    """**数据面文案不许带 `**`**（审计 **CE2 · P3**）。

    ⚠️ **反例**：把某条文案改回「写进 **choreo.formation_events[]**」→ 本用例**红**。
    """
    offenders: list[str] = []
    for path in DATA_PLANE_MODULES:
        source = path.read_text(encoding="utf-8")
        offenders.extend(
            f"{path.name}:{lineno} {value!r}" for lineno, value in _markdown_offenders(source)
        )
    assert offenders == [], (
        "数据面文案里出现 markdown 强调标记 `**` → 界面是**纯文本渲染** → "
        f"星号**裸露**给用户看（审计 CE2）：{offenders}"
    )


def test_the_data_plane_guard_actually_catches_markdown() -> None:
    """**自证**：守卫**抓得到**带 `**` 的文案（不许「守门没牙」）。

    ⚠️ **怎么自证**：把真源码里的一条文案**在内存里**改回带 `**` 的旧写法
      → 断言同一个判据**抓得到** → 守门**有牙**（审计 **B4** 的同款做法）。
    ⚠️ **不许**改真树（审计纪律：**变异只在副本 / 内存里**做）。
    """
    source = DATA_PLANE_MODULES[0].read_text(encoding="utf-8")
    old = "写进 choreo.formation_events[]（包内唯一合法位置）"
    assert old in source, "真源码里的那条文案措辞变了 —— 自证失效"
    mutated = source.replace(old, "写进 **choreo.formation_events[]**（包内唯一合法位置）")
    assert _markdown_offenders(mutated), (
        "把一条数据面文案改回带 `**` 的旧写法 → 守卫**必须**抓得到 —— "
        "现在它**没**抓到 = 守门**没牙**"
    )


def test_the_data_plane_guard_ignores_docstrings_and_comments() -> None:
    """**许可型**：docstring / 注释里的 `**` **不许**被抓（那不是数据面文案）。

    ⚠️ **为什么**：模块说明与注释**本来就**是 markdown 风格（`**加粗**`）
      → 判据若扫进去 → 满屏红 → 守卫**不可用** → 必然被人关掉。
    """
    source = '"""模块说明里的 **加粗**。"""\n\n# 注释里的 **加粗**。\nX = "数据面 **加粗**"\n'
    assert _markdown_offenders(source) == [(4, "数据面 **加粗**")], (
        "判据必须**只**看数据面文案（docstring / 注释不算）"
    )
