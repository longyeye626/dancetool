"""**跨层探针的源码级守卫**（阶段 ② · T18-B1 · 第五十一轮 **AX3**）。

第五十轮 **AW3** 的断言**只覆盖了 core-read 探针** → 审计 **AX3** 实测：
把 `--experimental-strip-types` 加回**相机探针** → **全套仍全绿**（变异存活）。

→ 这里补三条**自动覆盖**的守卫：

1. **源码级**：全仓（`services/` · `scripts/` · `packages/`）**任何**源码文件里
   **不许**出现实验性 node 标志（**注释与文档不算** —— 它们是**说明**，不是**执行**）
   → **新增第三条探针**也**自动**被守；
2. **入口级**：测试树里**所有** node 调用点**必须**走共享入口 `run_probe`
   → 绕开共享入口 = 绕开「不许用实验性标志」那条断言；
3. **运行时级**：共享入口**自己**拒绝带实验性标志的参数。

⚠️ 本文件**不联网**（除第 3 条的**拒绝**分支外，它在断言抛出前就结束）。
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest
from probes.probe_args import (
    CAMERA_POSE_PROBE_ARGS,
    CORE_READ_PROBE_ARGS,
    EXPERIMENTAL_PREFIX,
    experimental_node_flags,
    run_probe,
)

#: 仓库根。
REPO_ROOT: Path = Path(__file__).resolve().parents[3]

#: **扫描范围**（AX3：新增探针**自动**被守 → 范围必须覆盖全部源码目录）。
SCAN_ROOTS: tuple[str, ...] = ("services", "scripts", "packages")

#: **跳过**的目录（依赖 / 产物 / 运行时数据 —— 都不是源码）。
SKIP_DIRS: frozenset[str] = frozenset(
    {"node_modules", ".venv", "dist", "build", "__pycache__", "coverage", "workspace"}
)

#: Python 源码后缀。
PY_SUFFIXES: frozenset[str] = frozenset({".py"})

#: JS / TS 源码后缀。
JS_SUFFIXES: frozenset[str] = frozenset({".mjs", ".js", ".ts", ".mts", ".cts"})

#: JS / TS 的三种引号（用码点写，避免源码里出现裸引号）。
QUOTE_CHARS: tuple[str, ...] = (chr(34), chr(39), chr(96))

#: 反斜杠（转义符）。
BACKSLASH: str = chr(92)

#: **共享入口**的文件（唯一允许自己起 node 的地方）。
SHARED_RUNNER_PATH: Path = (
    REPO_ROOT / "services" / "pipeline" / "tests" / "probes" / "probe_args.py"
)


def _source_files(suffixes: frozenset[str]) -> list[Path]:
    """列出**扫描范围**内的源码文件。

    :param suffixes: 文件后缀集合
    :returns: 源码文件列表（**稳定排序**）
    """
    files: list[Path] = []
    for root in SCAN_ROOTS:
        base = REPO_ROOT / root
        if not base.exists():
            continue
        for path in base.rglob("*"):
            if path.suffix not in suffixes:
                continue
            if any(part in SKIP_DIRS for part in path.parts):
                continue
            files.append(path)
    return sorted(files)


def _python_code_strings(path: Path) -> list[str]:
    """取一个 .py 文件里**非文档字符串**的字符串字面量。

    ⚠️ **为什么排除文档字符串**：docstring 是**说明**，它**不参与执行**
    → 文档里提到实验性标志是**必要的**（解释为什么不用它）
    → 把文档也算进去 = 守卫**天天假红** → 守卫会被关掉 → 白做。

    :param path: 文件路径
    :returns: 字符串字面量列表
    """
    tree = ast.parse(path.read_text(encoding="utf-8"))
    docstring_ids: set[int] = set()
    for node in ast.walk(tree):
        if not isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            continue
        body = node.body
        if (
            body
            and isinstance(body[0], ast.Expr)
            and isinstance(body[0].value, ast.Constant)
            and isinstance(body[0].value.value, str)
        ):
            docstring_ids.add(id(body[0].value))
    return [
        node.value
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant)
        and isinstance(node.value, str)
        and id(node) not in docstring_ids
    ]


def _js_string_literals(text: str) -> list[str]:
    """取一段 JS / TS 文本里的**字符串字面量**（**跳过注释**）。

    :param text: 源码文本
    :returns: 字符串字面量列表
    """
    literals: list[str] = []
    index = 0
    length = len(text)
    while index < length:
        char = text[index]
        if char == "/" and index + 1 < length and text[index + 1] == "/":
            end = text.find("\n", index)
            index = length if end == -1 else end
            continue
        if char == "/" and index + 1 < length and text[index + 1] == "*":
            end = text.find("*/", index + 2)
            index = length if end == -1 else end + 2
            continue
        if char in QUOTE_CHARS:
            quote = char
            cursor = index + 1
            buffer: list[str] = []
            while cursor < length:
                current = text[cursor]
                if current == BACKSLASH:
                    cursor += 2
                    continue
                if current == quote:
                    break
                buffer.append(current)
                cursor += 1
            literals.append("".join(buffer))
            index = cursor + 1
            continue
        index += 1
    return literals


def test_no_source_file_carries_an_experimental_node_flag() -> None:
    """**源码级守卫**：全仓源码**不许**出现实验性 node 标志。

    ⚠️ **为什么这条最要紧**：第五十轮 **AW3** 的断言只覆盖了**一条**探针
    → 审计 **AX3** 实测「把标志加回**相机探针** → 全套仍全绿」（变异存活）
    → 这条按**文件**扫 → **新增第三条探针**也**自动**被守。

    ⚠️ **判据分型**：**拒绝型**（不许出现某字面量）。

    **若在任何源码里写死实验性标志**，这条立刻变红。
    """
    offenders: list[str] = []
    for path in _source_files(PY_SUFFIXES):
        for value in _python_code_strings(path):
            if value.startswith(EXPERIMENTAL_PREFIX) and value != EXPERIMENTAL_PREFIX:
                offenders.append(f"{path.relative_to(REPO_ROOT)}: {value!r}")
    for path in _source_files(JS_SUFFIXES):
        for value in _js_string_literals(path.read_text(encoding="utf-8")):
            if value.startswith(EXPERIMENTAL_PREFIX) and value != EXPERIMENTAL_PREFIX:
                offenders.append(f"{path.relative_to(REPO_ROOT)}: {value!r}")

    assert offenders == [], f"源码里不许出现实验性 node 标志：{offenders}"


def _subprocess_module_bindings(tree: ast.AST) -> set[str]:
    """列出**绑定到 subprocess 模块**的名字（`import subprocess` / `import subprocess as x`）。

    ⚠️ **为什么要连别名一起收**：`import subprocess as sp` 之后写 `sp.run([...])`
    → 只认字面量 `subprocess` 的判据**会漏掉它**（审计实测的「变异存活」同族）。

    :param tree: 已解析的语法树
    :returns: 绑定名字集合
    """
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name == "subprocess":
                    names.add(alias.asname or "subprocess")
    return names


def _subprocess_function_bindings(tree: ast.AST) -> set[str]:
    """列出**直接从 subprocess 导入的函数名**（`from subprocess import run`）。

    :param tree: 已解析的语法树
    :returns: 函数名集合
    """
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module == "subprocess":
            for alias in node.names:
                names.add(alias.asname or alias.name)
    return names


def test_every_node_invocation_goes_through_the_shared_runner() -> None:
    """**入口级守卫**：测试树里**所有** node 调用点**必须**走共享入口 `run_probe`。

    ⚠️ **为什么这条最要紧**：共享入口**才是**断言「不许用实验性标志」的地方
    → 谁绕开它（自己起一份 node 参数），谁就**不受那条断言保护**。

    ⚠️ **覆盖面（第五十一轮 AX3 实测后的加固）**：判据**连别名一起收**
    （`import subprocess as sp` → `sp.run([...])` / `from subprocess import run`）
    → **绕过共享入口**的各种写法都被抓住。

    **若有人自己起一份 node 参数**，这条立刻变红。
    """
    offenders: list[str] = []
    for path in _source_files(PY_SUFFIXES):
        if path == SHARED_RUNNER_PATH:
            # 📌 **共享入口自己**是**唯一**允许起 node 的地方（它就是那条断言的所在地）。
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        modules = _subprocess_module_bindings(tree)
        functions = _subprocess_function_bindings(tree)
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            is_subprocess_call = (
                isinstance(func, ast.Attribute)
                and func.attr in {"run", "Popen", "check_output", "call"}
                and isinstance(func.value, ast.Name)
                and func.value.id in modules
            ) or (isinstance(func, ast.Name) and func.id in functions)
            if not is_subprocess_call:
                continue
            if not node.args or not isinstance(node.args[0], ast.List):
                continue
            elements = node.args[0].elts
            if not elements:
                continue
            head = elements[0]
            is_node = (isinstance(head, ast.Constant) and head.value == "node") or (
                isinstance(head, ast.Name) and head.id == "node"
            )
            if is_node:
                offenders.append(f"{path.relative_to(REPO_ROOT)}:{node.lineno}")

    assert offenders == [], f"node 调用点必须走共享入口 run_probe：{offenders}"


def test_the_shared_runner_refuses_an_experimental_node_flag() -> None:
    """**运行时守卫**：共享入口**自己**拒绝带实验性标志的参数。

    ⚠️ **为什么这条要紧**：上面两条是**静态**的（扫源码）→ 它们管的是「别把标志写进来」；
    这条管的是「**就算有人硬塞进来**，跑之前就**拒绝**」→ 失败发生在**跑 node 之前**
    → 不会因为 node 版本变化而**因与业务无关的原因**硬失败。

    **若把 `run_probe` 的断言去掉**，这条立刻变红。
    """
    # 📌 **不写死那个标志**（用前缀标记拼出来）→ 本文件自己**不**含实验性标志字面量
    # → 否则**源码级**守卫会先把自己判成违规。
    with pytest.raises(AssertionError):
        run_probe((f"{EXPERIMENTAL_PREFIX}-strip-types", "some-probe.mjs"))


def test_both_probe_argument_sets_are_experimental_free() -> None:
    """**两条既有探针**的参数都**不许**有实验性标志（AX3 的覆盖面）。

    **若把标志加回**其中**任何一条**，这条立刻变红。
    """
    for args in (CORE_READ_PROBE_ARGS, CAMERA_POSE_PROBE_ARGS):
        assert experimental_node_flags(args) == (), "探针参数不许有实验性 node 标志"


__all__ = [
    "test_both_probe_argument_sets_are_experimental_free",
    "test_every_node_invocation_goes_through_the_shared_runner",
    "test_no_source_file_carries_an_experimental_node_flag",
    "test_the_shared_runner_refuses_an_experimental_node_flag",
]
