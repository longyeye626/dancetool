"""**源码级 / 行为级守卫**的共用小工具（阶段 ② · T13 / T14 / T15 的单测用）。

为什么要有它（第四十四轮审计 **AQ5**）：「`stage_rotation` 是 T17 的活」这条守卫原先是
**大小写敏感的子串匹配** → 写 `STAGE_ROTATION` 就**绕过**它 → 「登记了 ≠ 会被验」。

这里的做法是**语法级 + 行为级**两路：

* **语法级**：用 `ast` 取出模块里出现的**标识符**（变量 / 函数 / 类 / 参数 / 属性名）——
  **不含**字符串与注释 → 文档里提到「stage_rotation」**不会**误报，
  而 `STAGE_ROTATION = 0.0` 这种**真的写进代码里**的会被抓住（**大小写不敏感**）；
* **行为级**：检查模块的**公开 API**（公开名字 + 公开函数的参数名）里没有
  「旋转 / 角度」类的入口 → 换个名字（`rot_y` / `stage rotation`）也**做不掉**。

⚠️ 两个守卫**互补**：语法级抓「常量 / 变量写在模块里」，行为级抓「对外开了入口」。

**覆盖面（第四十五轮 **AR5** 的整改结论 —— 这里写的是**实测**覆盖面，不是期望）**：

* `ROTATION_PATTERN` **已经**覆盖 `rot_y` / `rot-y` / `angle` / `theta` / `spin` / `turn`
  这类**改名绕过**（原先只有 `rotation|yaw|heading|azimuth|quaternion|euler`
  → `rot_y` **存活** → docstring 里那句「`rot_y` 也做不掉」**实测为假**）。
  ⚠️ 覆盖面**只到「标识符 / 公开 API 的名字」这一层**：
  **动态取属性**（`getattr(mod, "rot_y")`）与**字符串拼出来的名字**仍然绕得过
  —— 那不是「换个名字」，而是**运行时反射**，本守卫**不声称**能挡住。
* **导入级**：`module_imported_names` / `assert_no_imported_module` 用 **AST** 取出模块
  **真正导入的名字**（`ast.Import` 的 `alias.name` 与 `ast.ImportFrom` 的
  `module` / `names`）→ **多行** `from pipeline import (beats,)` 这种写法
  **也抓得住**（第四十七轮 **AT2**：原先是**行前缀匹配** → 多行写法**整条绕过**）。
* `module_string_constants` 用来挡**字符串常量**级别的绕过
  （如 `RunningMode['IMAGE']`）—— 它做的是**精确匹配**，
  所以 docstring 里的「IMAGE 模式」**不会**误报。
* `module_string_constants_normalized` 是**忽略大小写**的那一档
  （第四十六轮 **AS9** 的加固）—— 精确匹配对**大小写敏感** →
  `RunningMode['Image']` 这类**大小写变体**能绕过；归一之后仍**不误报**
  docstring 里的「IMAGE 模式」。
* `module_definitions` / `assert_only_expected_definitions` 是**全量白名单**
  （第四十八轮 **AU4 / AU5** 的整改）—— 词表类守卫是**封闭枚举** →
  **词表外**的改名（`orient_root` / `mark_bad`）**整条绕过**；
  白名单与「叫什么」**无关** → 多一个模块层定义就红。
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
    "assert_no_imported_module",
    "assert_no_rotation_entry",
    "assert_only_expected_definitions",
    "module_definitions",
    "module_identifiers",
    "module_imported_names",
    "module_string_constants",
    "module_string_constants_normalized",
    "public_api_names",
    "public_function_parameters",
]

#: 源码目录（**单一真相源**的守卫用）。
SRC_DIR: Path = Path(__file__).resolve().parents[1] / "src" / "pipeline"

#: 「旋转 / 角度」类的标识符（**大小写不敏感**）—— 审计 **AQ5** 的教训。
#:
#: ⚠️ **覆盖面按实测写死**（第四十五轮 **AR5** + 第四十七轮 **AT3**）：
#:
#: * 原先只有 `rotation|yaw|heading|azimuth|quaternion|euler` → **`rot_y` 存活**
#:   （docstring 里那句「`rot_y` 也做不掉」**实测为假**）→ 已把
#:   `rot_y` / `rot-y` / `angle` / `theta` / `spin` / `turn` **一并纳入**；
#: * 第四十七轮 **AT3** 实测：`rotation` **不是** `rotate` 的子串**（`rotat-` vs `rotat-e`）→
#:   `rotate_root` 这类**改名**曾**整条绕过**两道守卫 → 现在把
#:   **`rotat`（`rotate` / `rotation` / `rotated` …）** 与
#:   **`rot_`（`rot_x` / `rot_z` …）** 一并纳入。
#:
#: ⚠️ `angle` / `turn` 是**通用词** → 扩之前**先跑一遍全仓**
#: （本仓库已跑过：受守卫的 `pose.py` / `transform.py` / `formation.py` /
#: `facing.py` **命中 0 处**）。
#: ⚠️ `rot_` **不会**误伤 `root_` 一类（`root_x` 里没有连续的 `rot`）。
ROTATION_PATTERN: str = (
    r"rotat|rot[_-]?y|rot_|yaw|heading|azimuth|quaternion|euler|angle|theta|spin|turn"
)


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


def module_imported_names(path: Path) -> set[str]:
    """模块里**真正导入**的名字（**AST 级**）。

    ⚠️ **为什么要 AST 级**（第四十七轮 **AT2**）：原先的守卫是**行前缀匹配**
    （「取以 import / from 开头的行 → 看里面有没有 'beats'」）→ 下面这种**很普通**的
    重构写法**整条绕过**：

    ```python
    from pipeline import (
        beats,
    )
    ```

    → 第一行不含 `beats`、第二行不以 import 开头 → **两行都不被检查** → 守卫失明。

    本函数取的是**语法节点**：

    * `ast.Import` → 每个 `alias.name`（含点号的全名，如 `pipeline.beats`）；
    * `ast.ImportFrom` → `module`（如 `pipeline.beats`）与每个 `alias.name`（如 `beats`）。

    ⚠️ **不声称**能挡住**运行时反射 / 动态导入**（如 `importlib.import_module("beats")`、
    `__import__("beats")`）—— 那不是「换个写法」，是**运行时构造**。

    :param path: 源码文件路径
    :returns: 导入的名字集合（点号全名 + 末段名）
    """
    tree = ast.parse(path.read_text(encoding="utf-8"))
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                names.add(alias.name)
        elif isinstance(node, ast.ImportFrom):
            module = node.module or ""
            if module:
                names.add(module)
            for alias in node.names:
                names.add(alias.name)
                if module:
                    names.add(f"{module}.{alias.name}")
    return names


def assert_no_imported_module(path: Path, forbidden: str, reason: str) -> None:
    """断言模块**没有**导入「名字里带 `forbidden` 段」的模块（**AST 级**）。

    判据 = 导入名的**点号分段**里存在一段**恰好等于** `forbidden`（忽略大小写）
    → `from pipeline import beats` / `import pipeline.beats` /
    `from pipeline.beats import BeatGrid` / **多行写法** `from pipeline import (
    beats,
    )` **全都抓得住**。

    ⚠️ **按分段精确比较**（不是子串）→ `beats_helper` / `mybeats` **不误报**。

    :param path: 源码文件路径
    :param forbidden: 禁止导入的模块名（如 `beats`）
    :param reason: 断言失败时的说明
    """
    hits = sorted(
        name
        for name in module_imported_names(path)
        if any(part.lower() == forbidden.lower() for part in name.split("."))
    )
    assert hits == [], f"{reason}：{path.name} 里导入了这些模块 {hits}"


def module_string_constants(path: Path) -> set[str]:
    """模块里出现的**字符串常量**（**含 docstring**）。

    ⚠️ **用来挡「字符串级别的绕过」**：第四十五轮 **AR4** 实测 —— VIDEO 模式守卫原先是
    「全文小写子串」→ `RunningMode['IMAGE']`（枚举上**合法**）**绕过**了它。
    → 守卫改成「**不得**出现字符串常量 `"IMAGE"`」就能挡住下标 / `getattr` 写法。

    ⚠️ **精确匹配**：docstring 里写「IMAGE 模式」是**更长的字符串** → **不会**被误判；
    只有**恰好等于** `"IMAGE"` 的常量才命中。

    :param path: 源码文件路径
    :returns: 字符串常量集合
    """
    tree = ast.parse(path.read_text(encoding="utf-8"))
    return {
        node.value
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant) and isinstance(node.value, str)
    }


def module_string_constants_normalized(path: Path) -> set[str]:
    """模块里出现的字符串常量（**去空白 + 大写归一**）—— 用于**忽略大小写**的精确比较。

    ⚠️ **为什么要归一**（第四十六轮 **AS9**）：`module_string_constants` 是**精确匹配**
    → **大小写敏感** → `RunningMode['Image']` / `getattr(RunningMode, 'image')` 这类
    **大小写变体**绕过了守卫（审计实测：`RunningMode['IMAGE']` 四种写法都红，
    `['Image']` / `['image']` **不红**）。
    → 归一（`strip().upper()`）之后**仍不误报** docstring 里的「IMAGE 模式」
    （那是**更长**的字符串 → 归一后**不等于** `"IMAGE"`）。

    ⚠️ **仍然不声称能挡住**：**运行时反射**（`getattr(mod, "ro" + "t_y")`）与
    **字符串拼出来的名字**绕得过 —— 那不是「换个名字」，是运行时构造，
    本守卫**不声称**能挡住。

    :param path: 源码文件路径
    :returns: 归一后的字符串常量集合
    """
    tree = ast.parse(path.read_text(encoding="utf-8"))
    return {
        node.value.strip().upper()
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant) and isinstance(node.value, str)
    }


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


def module_definitions(path: Path) -> set[str]:
    """模块里**定义**的函数 / 类名（**AST 级** · **模块层**）。

    ⚠️ **为什么要它**（第四十八轮 **AU4 / AU5**）：词表类守卫（「名字里含 `rotat`」
    「名字里含 `reprocess`」）**是封闭枚举** → **词表外**的改名（`orient_root` /
    `mark_bad`）**整条绕过** → 「不许旋」「不许越界」这两条边界**只挡公开面**。
    → 本函数给出**与叫什么无关**的判据：**模块层**多出一个函数 / 类 → 就红。

    ⚠️ **只看模块层**（`tree.body` 的直接子节点）→ 类里的方法**不算**「模块的定义」
    （方法名不是模块的对外入口）。

    :param path: 源码文件路径
    :returns: 模块层定义的名字集合（函数名 + 类名，**含私有**）
    """
    tree = ast.parse(path.read_text(encoding="utf-8"))
    names: set[str] = set()
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names.add(node.name)
    return names


def assert_only_expected_definitions(path: Path, allowed: frozenset[str], reason: str) -> None:
    """断言模块里定义的函数 / 类名**恰好**是允许名单里的那些（**多一个就红**）。

    ⚠️ **这是「全量白名单」**（第四十八轮 **AU5** 给的两条路里更贴的那条）：
    与「叫什么名字」**无关** → 词表外的改名（`mark_bad` / `orient_root`）**也躲不掉**。
    ⚠️ **两个方向都查**：多出来的（越界入口）→ 红；少掉的（名单过期）→ 也红
    （防止有人把守卫改成「只查子集」而无人察觉）。

    :param path: 源码文件路径
    :param allowed: 允许出现的定义名集合（**恰好**，不多不少）
    :param reason: 断言失败时的说明
    """
    found = module_definitions(path)
    extra = sorted(found - set(allowed))
    missing = sorted(set(allowed) - found)
    assert extra == [], f"{reason}：{path.name} 里出现了不在允许名单里的定义 {extra}"
    assert missing == [], f"{reason}：{path.name} 里允许名单里的定义不见了 {missing}"
