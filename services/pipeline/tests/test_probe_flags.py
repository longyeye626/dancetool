"""**跨层探针的源码级守卫**（阶段 ② · T18-B1 · 第五十一轮 **AX3**）。

第五十轮 **AW3** 的断言**只覆盖了 core-read 探针** → 审计 **AX3** 实测：
把 `--experimental-strip-types` 加回**相机探针** → **全套仍全绿**（变异存活）。

→ 这里补三条**自动覆盖**的守卫：

1. **源码级**：全仓（`services/` · `scripts/` · `packages/`）里**后缀在扫描集合内**的
   源码文件（`py` / `mjs` / `js` / `cjs` / `ts` / `mts` / `cts` / `jsx` / `mjsx`）
   **不许**出现实验性 node 标志的**字面量**（**注释与文档不算** —— 它们是**说明**，
   不是**执行**）→ **新增第三条探针**也**自动**被守；
   ⚠️ **承诺范围 = 实情**（第五十二轮 **AY5**）：这条**只认字面量**形式 ——
   把标志**拆成两段拼接**写出来，**静态扫不出来**（那一路由**入口级**判据兜底）；
2. **入口级**：测试树里**所有** node 调用点**必须**走共享入口 `run_probe`
   → 绕开共享入口 = 绕开「不许用实验性标志」那条断言；
   ⚠️ **判据覆盖面**（第五十二轮 **AY5**）：argv 首元素是 node 的**任何**形式 ——
   **字面量 / 变量名 / `which` 调用 / 拼接串**（原先只认字面量 → 两种写法同时可绕）；
3. **运行时级**：共享入口**自己**拒绝带实验性标志的参数。

⚠️ 本文件**不联网**（除第 3 条的**拒绝**分支外，它在断言抛出前就结束）。
"""

from __future__ import annotations

import ast
from collections.abc import Iterable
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
JS_SUFFIXES: frozenset[str] = frozenset(
    {".mjs", ".js", ".cjs", ".ts", ".mts", ".cts", ".jsx", ".mjsx"}
)

#: JS / TS 的三种引号（用码点写，避免源码里出现裸引号）。
QUOTE_CHARS: tuple[str, ...] = (chr(34), chr(39), chr(96))

#: 源码里的一行换行（**合成源码**用例拼多行时用）。
NEWLINE: str = "\n"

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


def _display_path(path: Path) -> str:
    """把路径显示成**仓内相对路径**（仓外的临时文件显示绝对路径）。

    :param path: 路径
    :returns: 显示用文本
    """
    try:
        return str(path.relative_to(REPO_ROOT))
    except ValueError:
        return str(path)


def _experimental_flag_offenders(paths: Iterable[Path]) -> list[str]:
    """**源码级守卫的判据本体** —— 列出带实验性 node 标志**字面量**的文件。

    ⚠️ **判据必须能「被喂源码 / 喂文件」**（第五十二轮 **AY5**）：原先这条判据
    **内联**在文件级用例里 → **扫描范围**（后缀集合）**没人守** → 有人把 `.cjs`
    从集合里删掉**不会红**（审计实测：`.cjs` 里的实验性标志**不被扫描**）
    → 「守卫的承诺」比实现**宽**。

    :param paths: 待扫描的源码文件
    :returns: 违规描述列表（空 = 干净）
    """
    offenders: list[str] = []
    for path in paths:
        if path.suffix in PY_SUFFIXES:
            for value in _python_code_strings(path):
                if value.startswith(EXPERIMENTAL_PREFIX) and value != EXPERIMENTAL_PREFIX:
                    offenders.append(f"{_display_path(path)}: {value!r}")
        elif path.suffix in JS_SUFFIXES:
            for value in _js_string_literals(path.read_text(encoding="utf-8")):
                if value.startswith(EXPERIMENTAL_PREFIX) and value != EXPERIMENTAL_PREFIX:
                    offenders.append(f"{_display_path(path)}: {value!r}")
    return offenders


def _mentions_node(node: ast.AST) -> bool:
    """这个表达式**提到** node 吗（字面量 / 标识符 / 属性名 / 拼接串里的任何一处）。

    ⚠️ **为什么要放宽**（第五十二轮 **AY5**）：原先只认「首元素是**字面量** node」
    → `shutil.which("node")` · `"node" + suffix` · `node_exe` 这些写法**全部绕过**
    → 源码级与入口级**两条守卫同时**可被绕（审计实测）。

    :param node: 表达式节点
    :returns: 提到 node 则为真
    """
    for child in ast.walk(node):
        if isinstance(child, ast.Constant) and isinstance(child.value, str):
            if "node" in child.value.lower():
                return True
        elif isinstance(child, ast.Name):
            if "node" in child.id.lower():
                return True
        elif isinstance(child, ast.Attribute) and "node" in child.attr.lower():
            return True
    return False


def _node_invocation_offenders(source: str) -> list[int]:
    """**入口级守卫的判据本体** —— 列出「自己起 node 参数」的调用点行号。

    ⚠️ **判据必须能「被喂源码」**（第五十二轮 **AY3**）：原先这条判据**内联**在
    文件级用例里 → 它的三条分支（**别名** / **from-import** / **名字判定**）
    **从未被执行过**（仓内**没有**那种写法）→ 有人把任一分支删掉**不会红**
    （审计实测：三条变异**全部存活**）→ AX3 的加固会**静默退化**
    → 「探针不许用实验性标志」又漏掉某条探针。

    :param source: 源码文本
    :returns: 违规调用点的行号列表
    """
    tree = ast.parse(source)
    modules = _subprocess_module_bindings(tree)
    functions = _subprocess_function_bindings(tree)
    offenders: list[int] = []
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
        if not node.args:
            continue
        head = node.args[0]
        if isinstance(head, ast.List):
            elements = head.elts
            if not elements:
                continue
            head = elements[0]
        elif not isinstance(head, ast.Constant):
            continue
        if _mentions_node(head):
            offenders.append(node.lineno)
    return offenders


def test_no_source_file_carries_an_experimental_node_flag() -> None:
    """**源码级守卫**：全仓源码**不许**出现实验性 node 标志。

    ⚠️ **为什么这条最要紧**：第五十轮 **AW3** 的断言只覆盖了**一条**探针
    → 审计 **AX3** 实测「把标志加回**相机探针** → 全套仍全绿」（变异存活）
    → 这条按**文件**扫 → **新增第三条探针**也**自动**被守。

    ⚠️ **判据分型**：**拒绝型**（不许出现某字面量）。

    **若在任何源码里写死实验性标志**，这条立刻变红。
    """
    offenders = _experimental_flag_offenders(
        _source_files(PY_SUFFIXES) + _source_files(JS_SUFFIXES)
    )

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
        for lineno in _node_invocation_offenders(path.read_text(encoding="utf-8")):
            offenders.append(f"{_display_path(path)}:{lineno}")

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


def test_the_entry_guard_catches_alias_from_import_and_name_forms() -> None:
    """**入口级守卫的三条分支**必须各自**真的被守**（第五十二轮 **AY3**）。

    ⚠️ **为什么这条要紧**：AX3 的加固（**别名** / **from-import** / **名字判定**）
    **只补进了实现**、**没补成反例** → 仓内**没有任何**文件用那些写法
    → 那三条分支**从未被执行过** → 有人把任一分支删掉**不会红**
    （审计实测：三条变异**全部存活**）→ 「探针不许用实验性标志」这条约束
    会**静默退化** → 哪天 node 删掉那个实验性标志 → 跨层用例会**因与业务无关的
    原因硬失败**（假警报）。

    ⚠️ **判据分型**：**拒绝型**（这些写法必须被判成 offender）。

    **若把别名支持 / from-import 分支 / 名字判定分支删掉**，这条立刻变红。
    """
    cases = {
        "import subprocess as sp" + NEWLINE + 'sp.run(["node", "probe.mjs"])' + NEWLINE: "别名",
        "from subprocess import run"
        + NEWLINE
        + 'run(["node", "probe.mjs"])'
        + NEWLINE: "from-import",
        "import subprocess" + NEWLINE + 'subprocess.run([node, "probe.mjs"])' + NEWLINE: "名字判定",
    }
    for source, label in cases.items():
        offenders = _node_invocation_offenders(source)
        assert offenders, f"入口级判据没拦住「{label}」这种写法"

    # 负控制：**不是** node 的调用**不许**被误伤（否则守卫会被「宁可错杀」地关掉）。
    for source in (
        "import subprocess" + NEWLINE + 'subprocess.run(["python", "-c", "pass"])' + NEWLINE,
        "import subprocess as sp" + NEWLINE + 'sp.run(["git", "status"])' + NEWLINE,
    ):
        assert _node_invocation_offenders(source) == [], f"判据误伤了非 node 调用：{source!r}"


def test_the_entry_guard_catches_which_and_concatenated_node_references() -> None:
    """**入口级判据**必须覆盖 `which` 与**拼接**出来的 node 引用（第五十二轮 **AY5**）。

    ⚠️ **为什么这条要紧**：原先判据只认「首元素是**字面量** node」
    → `shutil.which("node")`（间接取可执行文件）与**拼接**出来的写法
    **全部绕过** → 源码级与入口级**两条守卫同时**可被绕（审计实测：假树里
    两条守卫都不报警）。

    ⚠️ **判据分型**：**拒绝型**。

    **若把判据收窄回「只认字面量 node」**，这条立刻变红。
    """
    cases = {
        "import shutil, subprocess"
        + NEWLINE
        + 'subprocess.run([shutil.which("node"), "probe.mjs"])'
        + NEWLINE: "which 调用",
        "import subprocess"
        + NEWLINE
        + 'subprocess.run(["node" + suffix, "probe.mjs"])'
        + NEWLINE: "拼接串",
        "import subprocess"
        + NEWLINE
        + 'subprocess.run([node_exe, "probe.mjs"])'
        + NEWLINE: "变量名",
    }
    for source, label in cases.items():
        offenders = _node_invocation_offenders(source)
        assert offenders, f"入口级判据没拦住「{label}」这种写法"


def test_the_source_guard_scans_commonjs_and_jsx_sources(tmp_path: Path) -> None:
    """**源码级守卫的扫描范围**必须真的覆盖 `.cjs` / `.jsx` / `.mjsx`（第五十二轮 **AY5**）。

    ⚠️ **为什么这条要紧**：原先后缀集合 = `py / mjs / js / ts / mts / cts`
    → **CommonJS 探针（`.cjs`）不被扫** → 在 `.cjs` 里写实验性标志**不报警**
    （审计实测）→ 「守卫的承诺」比实现**宽** → 「登记了 ≠ 会被验」。

    ⚠️ **判据分型**：**拒绝型**。

    **若把 `.cjs` 从后缀集合里删掉**，这条立刻变红。
    """
    assert {".cjs", ".jsx", ".mjsx"} <= JS_SUFFIXES, (
        f"源码级守卫必须扫 CommonJS / JSX 后缀：{sorted(JS_SUFFIXES)}"
    )

    # 用**临时目录**里的真文件验一遍（**不进仓** → 不污染仓内扫描）。
    flag = EXPERIMENTAL_PREFIX + "-strip-types"
    for suffix in (".cjs", ".jsx", ".mjsx"):
        sample = tmp_path / ("probe" + suffix)
        sample.write_text("const flag = '" + flag + "';" + NEWLINE, encoding="utf-8")
        offenders = _experimental_flag_offenders([sample])
        assert offenders, f"源码级守卫没扫 {suffix} 文件"


__all__ = [
    "test_both_probe_argument_sets_are_experimental_free",
    "test_every_node_invocation_goes_through_the_shared_runner",
    "test_no_source_file_carries_an_experimental_node_flag",
    "test_the_entry_guard_catches_alias_from_import_and_name_forms",
    "test_the_entry_guard_catches_which_and_concatenated_node_references",
    "test_the_shared_runner_refuses_an_experimental_node_flag",
    "test_the_source_guard_scans_commonjs_and_jsx_sources",
]
