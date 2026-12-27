"""`tests/source_guards.py` **自身的反例**（阶段 ② · 第四十五轮 **AR4 / AR5**）。

守卫本身也要有**真能触发它的反例** —— 否则「登记了 ≠ 会被验」
（第四十四轮 **AQ9** 点名过同款毛病）。

⚠️ 本文件**不依赖 MediaPipe、不联网**（全部是**临时文件 + AST**）。
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import ModuleType

import pytest
from source_guards import (
    ROTATION_PATTERN,
    assert_legal_python,
    assert_no_identifier_matching,
    assert_no_imported_module,
    assert_no_module_reads_beats,
    assert_no_rotation_entry,
    beats_import_offenders,
    import_module_from_path,
    module_identifiers,
    module_imported_names,
    module_string_constants,
)

#: 「改名绕过」的候选词（第四十五轮 **AR5**：原先 `rot_y` **存活**；
#: 第四十七轮 **AT3**：`rotation` **不是** `rotate` 的子串 → `rotate_root` **曾存活**）。
RENAMED_ROTATION_NAMES: tuple[str, ...] = (
    "rot_y",
    "rotY",
    "rot_yaw",
    "angle",
    "theta",
    "spin",
    "turn",
    "stage_rotation",
    # ↓ 第四十七轮 **AT3** 补的「rotate* / rot_*」一族（曾**整条绕过**两道守卫）
    "rotate",
    "rotate_root",
    "rotated",
    "rotation",
    "rot_x",
    "rot_z",
    "rot_",
)


def test_the_rotation_guard_catches_a_renamed_rotation_identifier(tmp_path: Path) -> None:
    """**AR5 反例 ①**：`rot_y` 这类**改名**必须被抓住（原先**存活** → 覆盖面被高估）。"""
    offender = tmp_path / "offender.py"
    offender.write_text("rot_y: float = 0.0\n", encoding="utf-8")

    with pytest.raises(AssertionError):
        assert_no_identifier_matching(offender, ROTATION_PATTERN, "stage_rotation 属 T17")


@pytest.mark.parametrize("name", RENAMED_ROTATION_NAMES)
def test_the_rotation_guard_catches_every_renamed_rotation_word(tmp_path: Path, name: str) -> None:
    """**AR5 反例 ②**：每一个**改名**候选都必须被抓住（逐个实测，不靠「大概覆盖」）。"""
    offender = tmp_path / "offender.py"
    offender.write_text(f"{name}: float = 0.0\n", encoding="utf-8")

    with pytest.raises(AssertionError):
        assert_no_identifier_matching(offender, ROTATION_PATTERN, "stage_rotation 属 T17")


def test_the_rotation_guard_does_not_flag_prose(tmp_path: Path) -> None:
    """docstring 里提到 `stage_rotation` **不该**误报（守卫只抓**语法节点**）。"""
    clean = tmp_path / "clean.py"
    clean.write_text('"""本模块不实现 stage_rotation（属 T17）。"""\n', encoding="utf-8")

    assert_no_identifier_matching(clean, ROTATION_PATTERN, "stage_rotation 属 T17")


def test_the_string_constant_guard_catches_the_subscript_form(tmp_path: Path) -> None:
    """**AR4 反例 ①**：`RunningMode['IMAGE']` 必须被抓住（原先「全文子串」**存活**）。"""
    offender = tmp_path / "offender.py"
    offender.write_text("mode = RunningMode['IMAGE']\n", encoding="utf-8")

    assert "IMAGE" in module_string_constants(offender)


def test_the_string_constant_guard_catches_the_getattr_form(tmp_path: Path) -> None:
    """**AR4 反例 ②**：`getattr(RunningMode, 'IMAGE')` 同样必须被抓住。"""
    offender = tmp_path / "offender.py"
    offender.write_text("mode = getattr(RunningMode, 'IMAGE')\n", encoding="utf-8")

    assert "IMAGE" in module_string_constants(offender)


def test_the_string_constant_guard_does_not_flag_a_longer_string(tmp_path: Path) -> None:
    """docstring 里的「IMAGE 模式」**不该**被当成常量 `"IMAGE"`（**精确匹配**）。"""
    clean = tmp_path / "clean.py"
    clean.write_text('"""VIDEO 模式，不是 IMAGE 模式。"""\n', encoding="utf-8")

    assert "IMAGE" not in module_string_constants(clean)


def test_the_identifier_guard_is_case_sensitive_for_image(tmp_path: Path) -> None:
    """**大小写敏感**：`mediapipe.Image` **不该**被当成 `IMAGE`（否则误伤真代码）。"""
    clean = tmp_path / "clean.py"
    clean.write_text("img = mediapipe.Image()\n", encoding="utf-8")

    identifiers = module_identifiers(clean)
    assert "Image" in identifiers
    assert "IMAGE" not in identifiers


# ------------------------------------------------- 第四十七轮 **AT3**：`rotate*` 这一族改名


def _load_module(path: Path, name: str) -> ModuleType:
    """把一个**临时**源码文件当模块导入（给「行为级」守卫当样本）。

    :param path: 源码文件路径
    :param name: 模块名
    :returns: 已导入的模块
    """
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def test_the_public_api_guard_catches_a_renamed_rotation_entry(tmp_path: Path) -> None:
    """**AT3 反例 ③**：**行为级**守卫（公开 API）也必须抓住 `rotate_root` 这类改名。

    ⚠️ 原先两道守卫（标识符级 + 公开 API 级）**用的是同一条正则** → `rotation`
    **不是** `rotate` 的子串** → 两道**同时失明** → T16 可以私藏旋转入口。

    **若把 `ROTATION_PATTERN` 退回旧版**，这条立刻变红。
    """
    offender = tmp_path / "offender_module.py"
    offender.write_text(
        "def rotate_root(x: float, z: float) -> tuple[float, float]:\n    return (x, z)\n",
        encoding="utf-8",
    )
    module = _load_module(offender, "offender_module_at3")

    with pytest.raises(AssertionError):
        assert_no_rotation_entry(module, "stage_rotation 属 T17")


# ------------------------------------------------- 第四十七轮 **AT2**：导入守卫改 **AST 级**


#: 各种**能读到节拍产物**的导入写法（**多行写法曾整条绕过**行前缀守卫）。
BEATS_IMPORT_FORMS: tuple[str, ...] = (
    "from pipeline import beats\n",
    "from pipeline import (\n    beats,\n)\n",
    "import pipeline.beats\n",
    "from pipeline.beats import BeatGrid\n",
    "from . import beats\n",
)


@pytest.mark.parametrize("source", BEATS_IMPORT_FORMS)
def test_the_import_guard_catches_every_beats_import_form(tmp_path: Path, source: str) -> None:
    """**AT2 反例**：**每一种**导入节拍产物的写法都必须被抓住（含**多行**写法）。

    ⚠️ 原先是**行前缀匹配** → 只有**单行**写法抓得住 → 多行写法**整条绕过**。

    **若把守卫退回「逐行前缀匹配」**，第 2 条（多行）立刻变红。
    """
    offender = tmp_path / "offender.py"
    offender.write_text(source, encoding="utf-8")

    with pytest.raises(AssertionError):
        assert_no_imported_module(offender, "beats", "不读节拍产物")


def test_the_import_guard_does_not_flag_a_clean_import(tmp_path: Path) -> None:
    """**不误伤**：导入**别的**模块（含多行写法）→ 守卫**必须**放行。"""
    clean = tmp_path / "clean.py"
    clean.write_text(
        "from pipeline import (\n    joints,\n    transform,\n)\n",
        encoding="utf-8",
    )

    assert_no_imported_module(clean, "beats", "不读节拍产物")
    assert "pipeline.joints" in module_imported_names(clean)


def test_the_import_guard_matches_by_segment_not_by_substring(tmp_path: Path) -> None:
    """**不误伤**：名字里**含** `beats` 但**不是** `beats` 段的导入（如 `beats_helper`）→ 放行。"""
    clean = tmp_path / "clean.py"
    clean.write_text("from pipeline import beats_helper\n", encoding="utf-8")

    assert_no_imported_module(clean, "beats", "不读节拍产物")


# ------------------------------------------------- 第四十九轮 **AV5 / AV6**：全量覆盖 + 反例真能跑


def test_no_pipeline_module_reads_the_beat_products_except_the_allowlist() -> None:
    """**AV5（许可型）**：全量扫 `pipeline` 包 → 除允许名单外**没有**模块导入节拍产物。

    ⚠️ **为什么不是「逐模块挂」**（第四十九轮 **AV5**）：逐个点名 → **新增模块无人守**
    （审计实测：`audio.py` / `ingest.py` / `store.py` **从未被挂上**）。

    **若把守卫退回「逐模块挂」**，这条立刻变红。
    """
    assert_no_module_reads_beats(reason="除允许名单外，任何模块都不许导入节拍产物")


def test_the_beat_import_guard_catches_a_brand_new_module(tmp_path: Path) -> None:
    """**AV5（拒绝型 · 负控制）**：**新建**一个导入节拍的模块 → 守卫**必须**报。

    ⚠️ 这就是「逐模块挂」的盲区：**新模块**从来没人挂过。
    ⚠️ **反例模块放在【子目录】里**（第五十轮 **AW2** 整改）：放在顶层时
    「只扫顶层」（`glob`）也能抓住它 → **收窄扫描范围不会变红** → 递归覆盖面
    **无人守**（审计实测：收窄后**全套 572 条照样全绿**）。
    → 放进**子目录** → 守卫的**递归覆盖面本身**有反例在守。

    **若把守卫退回「逐模块挂」**，这条立刻变红（它根本没被调用）。
    **若把守卫的 `rglob` 收窄成 `glob`**，这条立刻变红（子目录里的模块扫不到）。
    """
    package = tmp_path / "pipeline_pkg"
    sub = package / "generated"
    sub.mkdir(parents=True)
    (sub / "brand_new_module.py").write_text("from pipeline import beats\n", encoding="utf-8")

    with pytest.raises(AssertionError):
        assert_no_module_reads_beats(package, reason="新模块导入节拍产物")


def test_the_beat_import_guard_scans_subdirectories_recursively(tmp_path: Path) -> None:
    """**AW2（递归覆盖断言）**：守卫的扫描范围**必须包含子目录**。

    ⚠️ **为什么要单独断言「递归」**：守卫**能报**与守卫**扫得全**是**两件事**
    → 只断言「报出来了」的话，把扫描范围收窄成「只扫顶层」也能过
    → 「递归覆盖面」这条性质**必须自己有一条断言**。

    **若把守卫的 `rglob` 收窄成 `glob`**，这条立刻变红。
    """
    package = tmp_path / "pipeline_pkg"
    sub = package / "generated"
    sub.mkdir(parents=True)
    (sub / "brand_new_module.py").write_text("from pipeline import beats\n", encoding="utf-8")

    hits = beats_import_offenders(package)

    assert hits, "子目录里的违规模块没有被扫到 → 守卫的扫描范围被收窄了（只扫顶层？）"
    assert any("brand_new_module.py" in item for item in hits), hits


def test_the_multi_line_beats_import_counter_example_is_legal_and_importable(
    tmp_path: Path,
) -> None:
    """**AV6**：反例文件**必须真能跑**（合法 Python **且**能被 import）。

    ⚠️ 审计实测：原先的反例把多行 import 放在 `from __future__` **之前**
    → `compile()` 直接 SyntaxError → 测的是「一个**不可能存在**的文件」。

    **若把反例改回「future 之前的多行 import」**，这条立刻变红。
    """
    source = (
        "from __future__ import annotations\n\nfrom pipeline import (\n    beats,\n)\n\nVALUE = 1\n"
    )
    path = tmp_path / "counter_example.py"
    path.write_text(source, encoding="utf-8")

    assert_legal_python(path)
    module = import_module_from_path(path, name="counter_example_probe_av6")
    assert module.VALUE == 1
    assert module.beats is not None

    # 负控制：这条反例**确实**会被导入守卫抓住（否则它就是「测了个寂寞」）
    with pytest.raises(AssertionError):
        assert_no_imported_module(path, "beats", "反例自检")
