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
import importlib.util
import inspect
import re
from collections.abc import Sequence
from pathlib import Path
from types import ModuleType
from typing import Final

__all__ = [
    "BEATS_IMPORT_ALLOWLIST",
    "ROTATION_PATTERN",
    "SRC_DIR",
    "assert_legal_python",
    "assert_no_identifier_matching",
    "assert_no_imported_module",
    "assert_no_module_reads_beats",
    "assert_no_rotation_entry",
    "assert_only_expected_definitions",
    "beats_import_offenders",
    "import_module_from_path",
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
    """模块里**绑定**的名字（**AST 级** · **全部作用域**）。

    ⚠️ **为什么要它**（第四十八轮 **AU4 / AU5**）：词表类守卫（「名字里含 `rotat`
    「名字里含 `reprocess`」）**是封闭枚举** → **词表外**的改名（`orient_root` /
    `mark_bad`）**整条绕过** → 「不许旋」「不许越界」这两条边界**只挡公开面**。
    → 本函数给出**与叫什么无关**的判据：**多出一个绑定** → 就红。

    ⚠️ **覆盖面（第四十九轮 **AV2** 整改 —— 这里写的是**实测**覆盖面，不是期望）**：
    * **模块层**：`def` / `class` / **赋值**（`Assign` / `AnnAssign`）/
      **导入别名**（`import X as Y` / `from M import X as Y`）/ `for` 目标 /
      `with ... as` / `except ... as`
      → **模块层赋值也算「定义」**（审计实测：模块层 `mark_bad = lambda ...` 与
      `tilt_world = lambda ...` 两条**变异存活** → 原判据漏了）；
    * **嵌套作用域**：定义在函数 / 类里的 `def` / `class` → **限定名**
      （`outer.inner`）→ 审计实测的「函数内嵌套 `def mark_bad()`」**存活**
      → 原判据漏了；
    * **类里的方法** → 限定名（`Class.method`）→ 审计实测**存活** → 原判据漏了。

    ⚠️ **仍不声称**能挡住：**运行期反射**（`getattr(mod, "x")`）与**动态导入**
    （`importlib.import_module("x")`）—— 那不是「换个写法」，是**运行时构造**。

    :param path: 源码文件路径
    :returns: 绑定名集合（**含私有**；嵌套的用限定名）
    """
    tree = ast.parse(path.read_text(encoding="utf-8"))
    names: set[str] = set()
    _collect_bindings(tree.body, (), names)
    return names


def _collect_bindings(
    body: Sequence[ast.stmt],
    prefix: tuple[str, ...],
    names: set[str],
    *,
    module_scope: bool = True,
) -> None:
    """递归收集**作用域**里的绑定名（限定名 = `prefix + 名字`）。

    ⚠️ **模块作用域 vs 函数作用域**：**模块层**的赋值 / 别名 / 循环目标都算
    「定义」（审计实测：模块层 `mark_bad = lambda ...` 存活）；
    **函数里的局部变量不算**（那不是「入口」）→ 只收 `def` / `class`
    （**嵌套定义**要抓 → 限定名）。

    :param body: 语句列表
    :param prefix: 外层作用域的名字（限定名的前缀）
    :param names: 收集结果（**就地**写入）
    :param module_scope: 当前是不是**模块作用域**
    """
    for node in body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names.add(".".join((*prefix, node.name)))
            _collect_bindings(node.body, (*prefix, node.name), names, module_scope=False)
        elif module_scope and isinstance(node, ast.Assign):
            for target in node.targets:
                for name in _target_names(target):
                    names.add(".".join((*prefix, name)))
        elif module_scope and isinstance(node, ast.AnnAssign):
            for name in _target_names(node.target):
                names.add(".".join((*prefix, name)))
        elif module_scope and isinstance(node, (ast.Import, ast.ImportFrom)):
            for alias in node.names:
                bound = alias.asname or alias.name.split(".")[0]
                names.add(".".join((*prefix, bound)))
        elif module_scope and isinstance(node, (ast.For, ast.AsyncFor)):
            for name in _target_names(node.target):
                names.add(".".join((*prefix, name)))
            _collect_bindings(node.body, prefix, names, module_scope=module_scope)
            _collect_bindings(node.orelse, prefix, names, module_scope=module_scope)
        elif module_scope and isinstance(node, (ast.With, ast.AsyncWith)):
            for item in node.items:
                if item.optional_vars is not None:
                    for name in _target_names(item.optional_vars):
                        names.add(".".join((*prefix, name)))
            _collect_bindings(node.body, prefix, names, module_scope=module_scope)
        elif module_scope and isinstance(node, ast.Try):
            _collect_bindings(node.body, prefix, names, module_scope=module_scope)
            for handler in node.handlers:
                if handler.name is not None:
                    names.add(".".join((*prefix, handler.name)))
                _collect_bindings(handler.body, prefix, names, module_scope=module_scope)
            _collect_bindings(node.orelse, prefix, names, module_scope=module_scope)
            _collect_bindings(node.finalbody, prefix, names, module_scope=module_scope)
        elif module_scope and isinstance(node, (ast.If, ast.While)):
            _collect_bindings(node.body, prefix, names, module_scope=module_scope)
            _collect_bindings(node.orelse, prefix, names, module_scope=module_scope)


def _target_names(target: ast.expr) -> list[str]:
    """赋值目标里的**名字**（**解包**也算）。

    :param target: 赋值目标
    :returns: 名字列表
    """
    if isinstance(target, ast.Name):
        return [target.id]
    if isinstance(target, (ast.Tuple, ast.List)):
        names: list[str] = []
        for element in target.elts:
            names.extend(_target_names(element))
        return names
    return []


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


#: 「不读节拍产物」守卫的**允许名单**（**逐条写明理由** —— 第四十九轮 **AV5** 整改）。
#:
#: ⚠️ **为什么要有允许名单**：`pipeline.beats` **自己**当然要读节拍；
#: **组包器**（`assemble.py`）也**必须**读它（`beats` 块 +
#: `annotations.cues` 的半拍提示点）→ 其余**任何**模块导入节拍产物 = **违规**。
BEATS_IMPORT_ALLOWLIST: Final[dict[str, str]] = {
    "beats.py": "节拍网格自身",
    "assemble.py": "组包器必须把节拍网格写进包（beats 块 + annotations.cues 的半拍提示点）",
    "candidates.py": (
        "候选标注（管线第 ⑪ 步）**只**读节拍产物的**时间点**"
        "（8 拍边界候选）—— 走位数据**不**来自节拍（来自像素代理 / 人工标注）"
    ),
}


def beats_import_offenders(package_dir: Path | None = None) -> list[str]:
    """列出**导入了节拍产物**的模块（**除允许名单外**）—— 守卫的**判据本体**。

    ⚠️ **为什么要把它单独拆出来**（第五十轮 **AW2** 整改）：守卫**本身**也必须有
    **能证伪它的反例** → 「扫描范围是不是**递归**的」这条性质**必须能被断言**
    → 判据从「断言」里拆出来 → 调用方可以对**具体的目录**跑它、核对它到底扫到了谁。

    ⚠️ **扫描范围 = 递归**（`rglob`）：子包（如 `pipeline/generated/`）里的违规
    **同样要抓住** → 「只扫顶层」（`glob`）是**真实的守门洞**（审计 AW2 实测：
    收窄后**全套用例照样全绿**）→ 递归覆盖面**由反例守着**（见
    `tests/test_source_guards.py` 的子目录反例）。

    :param package_dir: 包目录（缺省 = `SRC_DIR`）
    :returns: 违规描述列表（**空列表** = 没有违规）
    """
    root = SRC_DIR if package_dir is None else package_dir
    hits: list[str] = []
    for path in sorted(root.rglob("*.py")):
        if path.name in BEATS_IMPORT_ALLOWLIST:
            continue
        offenders = sorted(
            name
            for name in module_imported_names(path)
            if any(part.lower() == "beats" for part in name.split("."))
        )
        if offenders:
            hits.append(f"{path.name} 导入了 {offenders}")
    return hits


def assert_no_module_reads_beats(package_dir: Path | None = None, *, reason: str) -> None:
    """断言 `pipeline` 包下**除允许名单外**的所有模块都**没有**导入节拍产物。

    ⚠️ **为什么不是「逐模块挂」**（第四十九轮 **AV5**）：逐个点名 → **新增模块无人守**
    （审计实测：`audio.py` / `ingest.py` / `store.py` **从未被挂上**）
    → 改成**全量扫**（`rglob("*.py")`）+ **允许名单**（逐条写明理由）。

    ⚠️ **递归覆盖面有反例守着**（第五十轮 **AW2**）：反例模块放在**子目录**里
    → 守卫若被收窄成「只扫顶层」（`glob`），那条反例**立刻变红**。

    :param package_dir: 包目录（缺省 = `SRC_DIR`）
    :param reason: 断言失败时的说明
    """
    hits = beats_import_offenders(package_dir)
    assert hits == [], f"{reason}：{hits}"


def assert_legal_python(path: Path) -> None:
    """断言一个源码文件**真的能被编译**（= 合法 Python）。

    ⚠️ **为什么要有它**（第四十九轮 **AV6**）：反例文件**本身**非法
    （如 `from __future__` **之前**的多行 import → SyntaxError）→
    测的是「一个**不可能存在**的文件」→ 结论虽然不变，但反例**必须真的能跑**。

    :param path: 源码文件路径
    :raises SyntaxError: 文件不是合法 Python 时
    """
    source = path.read_text(encoding="utf-8")
    compile(source, str(path), "exec")


def import_module_from_path(path: Path, *, name: str) -> ModuleType:
    """从**文件路径**导入一个模块（反例用 —— 证明它**真的能跑**）。

    ⚠️ **为什么**（第四十九轮 **AV6**）：反例必须**真的能被 import** → 只写「编译通过」
    还不够（导入期才会暴露的错也要挡住）。

    :param path: 源码文件路径
    :param name: 导入时使用的模块名
    :returns: 已导入的模块
    """
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise ImportError(f"无法从 {path} 导入模块（spec 解析失败）")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module
