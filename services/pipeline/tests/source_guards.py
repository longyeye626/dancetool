"""**源码级 / 行为级守卫**的共用小工具（阶段 ② · T13 / T14 的单测用）。

为什么要有它（第四十四轮审计 **AQ5**）：「`stage_rotation` 是 T17 的活」这条守卫原先是
**大小写敏感的子串匹配** → 写 `STAGE_ROTATION` 就**绕过**它 → 「登记了 ≠ 会被验」。

这里的做法是**语法级 + 行为级**两路：

* **语法级**：用 `ast` 取出模块里出现的**标识符**（变量 / 函数 / 类 / 参数 / 属性名）——
  **不含**字符串与注释 → 文档里提到「stage_rotation」**不会**误报，
  而 `STAGE_ROTATION = 0.0` 这种**真的写进代码里**的会被抓住（**大小写不敏感**）；
* **行为级**：检查模块的**公开 API**（公开名字 + 公开函数的参数名）里没有
  「旋转 / 角度」类的入口 → 换个名字（`rot_y` / `stage rotation`）也**做不掉**。

⚠️ 两个守卫**互补**：语法级抓「常量 / 变量写在模块里」，行为级抓「对外开了入口」。
"""

from __future__ import annotations

import ast
import inspect
import re
from pathlib import Path
from types import ModuleType

__all__ = [
    "ROTATION_PATTERN",
    "SRC_DIR",
    "assert_no_identifier_matching",
    "assert_no_rotation_entry",
    "module_identifiers",
    "public_api_names",
    "public_function_parameters",
]

#: 源码目录（**单一真相源**的守卫用）。
SRC_DIR: Path = Path(__file__).resolve().parents[1] / "src" / "pipeline"

#: 「旋转 / 角度」类的标识符（**大小写不敏感**）—— 审计 **AQ5** 的教训。
ROTATION_PATTERN: str = r"rotation|yaw|heading|azimuth|quaternion|euler"


def module_identifiers(path: Path) -> set[str]:
    """模块里出现的**标识符**（变量 / 函数 / 类 / 参数 / 属性名）。

    ⚠️ **只取语法节点** → 文档字符串与注释**不在内** → 文档里提到某个词**不会**误报。

    :param path: 源码文件路径
    :returns: 标识符集合
    """
    tree = ast.parse(path.read_text(encoding="utf-8"))
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Name):
            names.add(node.id)
        elif isinstance(node, ast.Attribute):
            names.add(node.attr)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names.add(node.name)
        elif isinstance(node, ast.arg):
            names.add(node.arg)
        elif isinstance(node, ast.keyword):
            names.update((node.arg,) if node.arg else ())
    return names


def assert_no_identifier_matching(path: Path, pattern: str, reason: str) -> None:
    """断言模块里**没有**匹配 `pattern` 的标识符（**大小写不敏感**）。

    :param path: 源码文件路径
    :param pattern: 正则（标识符名）
    :param reason: 断言失败时的说明
    """
    hits = sorted(
        name for name in module_identifiers(path) if re.search(pattern, name, re.IGNORECASE)
    )
    assert hits == [], f"{reason}：{path.name} 里出现了这些标识符 {hits}"


def public_api_names(module: ModuleType) -> set[str]:
    """模块的**公开**名字（不以下划线开头）。

    :param module: 已导入的模块
    :returns: 公开名字集合
    """
    return {name for name in dir(module) if not name.startswith("_")}


def public_function_parameters(module: ModuleType) -> set[str]:
    """模块里**公开可调用对象**的参数名。

    :param module: 已导入的模块
    :returns: 参数名集合
    """
    names: set[str] = set()
    for name in public_api_names(module):
        obj = getattr(module, name)
        if not callable(obj) or inspect.isclass(obj):
            continue
        try:
            signature = inspect.signature(obj)
        except (TypeError, ValueError):
            continue
        names.update(signature.parameters.keys())
    return names


def assert_no_rotation_entry(module: ModuleType, reason: str) -> None:
    """断言模块的**公开 API**里没有「旋转 / 角度」类的入口。

    :param module: 已导入的模块
    :param reason: 断言失败时的说明
    """
    hits = sorted(
        name
        for name in public_api_names(module) | public_function_parameters(module)
        if re.search(ROTATION_PATTERN, name, re.IGNORECASE)
    )
    assert hits == [], f"{reason}：{module.__name__} 的公开 API 里出现了 {hits}"
