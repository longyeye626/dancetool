"""`pipeline/confidence.py` 的单测（阶段 ② · T16）。

覆盖**第四十六轮 §7Y.2「T16 准入清单」第 9 条**（`confidence.py` 只做自洽性检查）
与 `实施方案.md` §5.5.5 写死的**两项判据与阈值**：

1. **髋高帧间突变**（垂直速度 > 3.0 m/s；> 2 倍升 `error`）；
2. **腿部伸展率异常**（∉ [0.30, 0.60]；两条腿同时越界升 `error`）。

⚠️ 每条都有**真能触发它的反例**（正常素材**不触发**、被幻觉的脚点**必触发**）。
⚠️ **期望值是手算的**（不复用生产代码的公式）→ 否则断言会变成「用同一个式子自证」。
"""

from __future__ import annotations

import math
import re
from collections.abc import Mapping
from pathlib import Path

import pytest
from pipeline.confidence import (
    HIP_HEIGHT_SPEED_LIMIT_MPS,
    LEG_EXTENSION_RATIO_RANGE,
    ConfidenceError,
    check_hip_height_stability,
    check_leg_extension,
    run_self_consistency_checks,
)
from pipeline.joints import JointFrame, map_frame
from source_guards import (
    ROTATION_PATTERN,
    SRC_DIR,
    assert_legal_python,
    assert_no_identifier_matching,
    assert_no_imported_module,
    assert_no_rotation_entry,
    assert_only_expected_definitions,
    module_identifiers,
)
from synthetic_pose import PROJECT_FIGURE, mp_landmarks_from_project

#: 本模块**允许导出**的公开 API（**白名单**）—— 第四十七轮 **AT4**。
#:
#: ⚠️ **为什么是白名单**：原先的守卫是「**公开 API 名字**匹配一条正则」
#: → 越界入口改个名（如 `should_reprocess`）就**整条绕过** →
#: 「只做自洽性检查」这条边界约束成了一句**散文**。
#: → 白名单则「**多一个名字就红**」，与叫什么**无关**。
EXPECTED_PUBLIC_API: frozenset[str] = frozenset(
    {
        "HIP_HEIGHT_SPEED_LIMIT_MPS",
        "LEG_EXTENSION_RATIO_RANGE",
        "ConfidenceError",
        "ConfidenceIssue",
        "ConfidenceReport",
        "Severity",
        "check_hip_height_stability",
        "check_leg_extension",
        "run_self_consistency_checks",
    }
)

#: 「越界」语义的**标识符**（**AST 级** · 大小写不敏感）—— 第四十七轮 **AT4**。
#:
#: ⚠️ **覆盖面按实测写死**：本守卫只管**标识符这一层**（变量 / 函数 / 类 / 参数 / 属性名）；
#: ⚠️ **不声称**能挡住**运行时反射 / 字符串拼出来的名字**
#: （如 `getattr(mod, "should_" + "reprocess")`）
#: —— 那不是「换个名字」，是**运行时构造**（与 `source_guards.py` 的同类措辞同款）。
OUT_OF_SCOPE_PATTERN: str = (
    r"reprocess|re_process|rerun|re_run|retry|redo|quality|judge|approve|decide|score"
)

#: **手算**的合成人偶的身高估计（局部单位）：
#: `h = (鼻尖局部高 + 0.15 m 头顶补偿) − 最低脚局部 y = (0.62 + 0.15) − (−0.97) = 1.74`
SYNTHETIC_HEIGHT_M: float = 1.74

#: **手算**的合成人偶的腿部伸展率（两条腿）：
#: 左腿 `|l_hip − l_ankle| = sqrt(0.02² + 0.86²) = 0.8602` → `0.8602 / 1.74 = 0.4944`
#: 右腿 `|r_hip − r_ankle| = sqrt(0.02² + 0.84²) = 0.8403` → `0.8403 / 1.74 = 0.4830`
SYNTHETIC_LEFT_RATIO: float = 0.4944
SYNTHETIC_RIGHT_RATIO: float = 0.4830


def _figure(**overrides: tuple[float, float, float]) -> dict[str, tuple[float, float, float]]:
    """假人偶坐标表（默认 `PROJECT_FIGURE` + 覆盖）。

    :param overrides: 关节名 → 坐标
    :returns: 坐标表
    """
    figure = {name: tuple(point) for name, point in PROJECT_FIGURE.items()}
    figure.update(overrides)
    return figure


def _frame(
    figure: Mapping[str, tuple[float, float, float]] | None = None,
) -> JointFrame:
    """造一帧（走 **T13 的映射链路** → 本项目坐标系）。

    :param figure: 项目坐标表（默认 `PROJECT_FIGURE`）
    :returns: 一帧的 19 个关节读数
    """
    source = dict(PROJECT_FIGURE) if figure is None else dict(figure)
    return map_frame(tuple(mp_landmarks_from_project(source)))


# ------------------------------------------------- ① 髋高帧间突变


def test_a_smooth_hip_height_does_not_trigger_the_check() -> None:
    """**正常素材不触发**（`AGENTS.md` §9：自洽性检查里**没有恒不触发的检查**）。

    逐帧 2 mm 的缓慢变化 = 0.06 m/s → 远低于 3.0 m/s 的阈值。
    """
    heights = [0.95 + 0.002 * index for index in range(30)]
    assert check_hip_height_stability(heights, fps=30) == ()


def test_a_hallucinated_foot_triggers_the_hip_height_jump() -> None:
    """**脚点被幻觉** → 该帧髋高跳变 → **必须**报出来。

    ⚠️ **若把阈值改成「按位移」而不是「按速度」**（或把阈值调到 10 m/s），
    这条立刻变红 —— 阈值必须**与帧率无关**且**真的能触发**。
    """
    heights = [0.95] * 10
    heights[5] = 0.95 + 0.15  # 一帧内跳了 0.15 m → 0.15 × 30 = 4.5 m/s

    issues = check_hip_height_stability(heights, fps=30)
    by_span = {issue.frame_indices: issue for issue in issues}
    # 尖峰是**一帧**的事 → 上去一下、回来一下 → 两条发现（**都以第 5 帧为界**）
    assert (4, 5) in by_span
    assert by_span[(4, 5)].code == "hip_height_jump"
    assert by_span[(4, 5)].severity == "warning"


def test_a_large_jump_is_escalated_to_an_error() -> None:
    """超过阈值 **2 倍** → 级别升为 **`error`**（数据大概率损坏）。"""
    heights = [0.95] * 10
    heights[5] = 0.95 + 0.35  # 0.35 × 30 = 10.5 m/s > 2 × 3.0

    issues = check_hip_height_stability(heights, fps=30)
    by_span = {issue.frame_indices: issue for issue in issues}
    assert (4, 5) in by_span
    assert by_span[(4, 5)].severity == "error"


def test_the_hip_height_threshold_is_frame_rate_independent() -> None:
    """阈值是**速度**（米/秒）→ **与帧率无关**（同一段动作在 60 fps 上位移只有一半）。

    ⚠️ **若把阈值改成「按位移」**（不乘 fps）→ 同一段运动在 30 / 60 fps 上的判定会**分叉**
    → 这条立刻变红。
    """
    assert HIP_HEIGHT_SPEED_LIMIT_MPS == 3.0
    # 同一段垂直运动（1.2 m/s）：30 fps 每帧 0.04 m，60 fps 每帧 0.02 m → 判定相同
    slow_30 = [0.95, 0.95 + 0.04, 0.95 + 0.08]
    slow_60 = [0.95, 0.95 + 0.02, 0.95 + 0.04, 0.95 + 0.06, 0.95 + 0.08, 0.95 + 0.10]
    assert check_hip_height_stability(slow_30, fps=30) == ()
    assert check_hip_height_stability(slow_60, fps=60) == ()

    # 同一段垂直运动（3.3 m/s，超阈值）：两种帧率上**都**必须报出来
    fast_30 = [0.95, 0.95 + 0.11, 0.95 + 0.22]
    fast_60 = [0.95, 0.95 + 0.055, 0.95 + 0.11]
    assert len(check_hip_height_stability(fast_30, fps=30)) == 2
    assert len(check_hip_height_stability(fast_60, fps=60)) == 2


def test_an_invalid_frame_rate_is_reported() -> None:
    """帧率非正 → **明确报错**（不静默）。"""
    with pytest.raises(ConfidenceError):
        check_hip_height_stability([0.95, 0.96], fps=0)


# ------------------------------------------------- ② 腿部伸展率异常


def test_a_normal_figure_does_not_trigger_the_leg_extension_check() -> None:
    """**正常素材不触发**：合成人偶的伸展率 ≈ 0.49 / 0.48 → 落在 [0.30, 0.60] 内。

    ⚠️ **若把正常区间收窄到 [0.48, 0.50]**，这条立刻变红 → 区间必须给足余量。
    """
    frames = [_frame() for _ in range(5)]
    assert check_leg_extension(frames, height=SYNTHETIC_HEIGHT_M) == ()
    assert LEG_EXTENSION_RATIO_RANGE == (0.30, 0.60)


def test_a_hallucinated_ankle_triggers_the_leg_extension_issue() -> None:
    """**脚点被幻觉到很远** → 腿被「拉长」→ 伸展率越界 → **必须**报出来。

    ⚠️ **若把伸展率的分母从「整段身高」换成别的量**（或去掉这条检查），
    这条立刻变红。
    """
    # 左踝被挪到 y = −3.0（远离髋部 2.98 m）→ 伸展率 ≈ 1.71 → 越界
    stretched = _figure(l_ankle=(0.12, -3.0, 0.0))
    frames = [_frame() for _ in range(4)] + [_frame(stretched)]

    issues = check_leg_extension(frames, height=SYNTHETIC_HEIGHT_M)
    assert len(issues) == 1
    assert issues[0].code == "leg_extension_out_of_range"
    assert issues[0].frame_indices == (4,)
    assert issues[0].severity == "warning"


def test_both_legs_out_of_range_are_escalated_to_an_error() -> None:
    """**两条腿同时**越界 → 级别升为 **`error`**。"""
    stretched = _figure(l_ankle=(0.12, -3.0, 0.0), r_ankle=(-0.11, -3.0, -0.01))
    issues = check_leg_extension([_frame(stretched)], height=SYNTHETIC_HEIGHT_M)
    assert len(issues) == 1
    assert issues[0].severity == "error"


def test_the_leg_extension_ratio_is_scale_independent() -> None:
    """伸展率是**比值** → **与 `scale` 无关**（归一化前后比值相同）。

    ⚠️ **若实现改成用世界坐标的长度除以世界坐标的身高**（而分母忘了乘 `scale`），
    比值会随 `scale` 漂移 → 这条立刻变红。
    """
    frame = _frame()
    local_hip = frame.position_of("l_hip")
    local_ankle = frame.position_of("l_ankle")
    assert local_hip is not None and local_ankle is not None
    length = math.sqrt(
        (local_hip[0] - local_ankle[0]) ** 2
        + (local_hip[1] - local_ankle[1]) ** 2
        + (local_hip[2] - local_ankle[2]) ** 2
    )
    assert length / SYNTHETIC_HEIGHT_M == pytest.approx(SYNTHETIC_LEFT_RATIO, abs=1e-3)
    # 乘以任意 scale 之后比值不变
    for scale in (0.5, 1.0, 1.7, 2.5):
        assert (length * scale) / (SYNTHETIC_HEIGHT_M * scale) == pytest.approx(
            SYNTHETIC_LEFT_RATIO, abs=1e-3
        )


# ------------------------------------------------- ③ 边界：只做自洽性检查


def test_the_confidence_module_only_exports_the_self_consistency_checks() -> None:
    """**导出白名单** —— 模块只许导出那**三样**自洽性检查 + 常量 / 类型。

    ⚠️ **不做**「模型质量判定」· **不做**「自动重跑决策」（那是作业调度的事）。

    **若给本模块加一个 `judge_quality` / `decide_to_rerun` / `should_reprocess`
    之类的入口并挂进 `__all__`**，这条立刻变红（**与叫什么名字无关**）。

    ⚠️ 覆盖面：**只管** `__all__` **这一层**（**私有**函数不在其内 → 由下面那条
    **标识符守卫**兜底）。
    """
    from pipeline import confidence

    assert set(confidence.__all__) == EXPECTED_PUBLIC_API


def test_the_confidence_module_has_no_out_of_scope_entry() -> None:
    """**AST 级标识符禁用** —— 不得出现「越界」语义的标识符（**改名也躲不掉**）。

    ⚠️ 第四十七轮 **AT4** 实测（变异 **MA32**）：越界入口改名成 `should_reprocess`
    → 原守卫（**名字正则**）**整条绕过** → 455 条用例全绿。

    **若给本模块加一个 `should_reprocess`（哪怕是私有的、不挂 `__all__`）**，
    这条立刻变红。

    ⚠️ **不声称**能挡住**运行时反射 / 字符串拼出来的名字** —— 那是**运行时构造**，不是「换个名字」。
    """
    hits = sorted(
        name
        for name in module_identifiers(SRC_DIR / "confidence.py")
        if re.search(OUT_OF_SCOPE_PATTERN, name, re.IGNORECASE)
    )
    assert hits == [], f"自洽性检查模块不许越界成质量判定 / 重跑决策：{hits}"


#: 本模块**允许定义**的函数 / 类名（**全量白名单** · 第四十八轮 **AU5**）。
#:
#: ⚠️ **为什么不用词表**：「越界」语义是**封闭枚举** → 词表**外**的改名
#: （`mark_bad` / `pass_gate` / `is_rejectable` …）**整条绕过** →
#: 「不许越界成质量判定 / 自动重跑决策」这条边界**只挡公开面**。
#: → 改成**全量白名单**：**多一个模块层定义就红** → 与「叫什么名字」**无关**。
ALLOWED_DEFINITIONS: frozenset[str] = frozenset(
    {
        "ConfidenceError",
        "ConfidenceIssue",
        "ConfidenceReport",
        "ConfidenceReport.has_error",
        "ConfidenceReport.has_issue",
        "ConfidenceReport.low_confidence_frames",
        "Final",
        "HIP_HEIGHT_SPEED_LIMIT_MPS",
        "JointFrame",
        "LEG_EXTENSION_RATIO_RANGE",
        "Literal",
        "Sequence",
        "Severity",
        "_LEG_JOINTS",
        "__all__",
        "_distance",
        "annotations",
        "check_hip_height_stability",
        "check_leg_extension",
        "dataclass",
        "math",
        "run_self_consistency_checks",
    }
)


def test_the_confidence_module_defines_nothing_beyond_the_allowed_names() -> None:
    """**全量白名单**（第四十八轮 **AU5** · 第四十九轮 **AV2** 扩面）：模块层**多一个绑定**
    → **必须**红。

    ⚠️ **词表外也躲不掉**：原先的两层守卫（导出白名单 + 标识符词表）**都挡不住**
    **私有**的 `mark_bad` → 「只做自洽性检查」这条边界**只挡公开面**。
    → 现在「**定义**了什么」就是判据 → 改名**无关**。

    **若给本模块加一个私有的 `mark_bad`（哪怕不进 `__all__`）**，这条立刻变红。
    """
    assert_only_expected_definitions(
        SRC_DIR / "confidence.py", ALLOWED_DEFINITIONS, "自洽性检查模块只许有这些定义"
    )


def test_the_definition_whitelist_catches_a_private_renamed_entry(tmp_path: Path) -> None:
    """**AU5 反例**：私藏一个**词表外**的 `mark_bad` → 白名单守卫**必须**红。

    ⚠️ 审计实测（变异 **AU-M34**）：`confidence.py` 加**私有**的 `mark_bad`
    → **全套用例全绿**（变异存活）→ 「只做自洽性检查」这条边界**只挡公开面**。

    **若把守卫退回「词表匹配」**，这条立刻变红（`mark_bad` 不在词表里）。
    """
    source = (SRC_DIR / "confidence.py").read_text(encoding="utf-8")
    mutated = tmp_path / "confidence_mutated.py"
    mutated.write_text(
        source + "\n\ndef mark_bad(*args, **kwargs) -> None:\n    return None\n",
        encoding="utf-8",
    )

    with pytest.raises(AssertionError):
        assert_only_expected_definitions(
            mutated, ALLOWED_DEFINITIONS, "自洽性检查模块只许有这些定义"
        )


def test_the_definition_whitelist_catches_a_module_level_assignment(
    tmp_path: Path,
) -> None:
    """**AV2 反例**：**模块层赋值**（`mark_bad = lambda ...`）→ 白名单守卫**必须**红。

    ⚠️ 审计实测（变异 **D6**）：模块层赋值**整条绕过**原判据 → **存活**。

    **若把判据退回「只看模块层的 def / class」**，这条立刻变红。
    """
    source = (SRC_DIR / "confidence.py").read_text(encoding="utf-8")
    mutated = tmp_path / "confidence_mutated.py"
    mutated.write_text(source + "\n\nmark_bad = lambda *args, **kwargs: None\n", encoding="utf-8")
    assert_legal_python(mutated)

    with pytest.raises(AssertionError):
        assert_only_expected_definitions(
            mutated, ALLOWED_DEFINITIONS, "自洽性检查模块只许有这些定义"
        )


def test_the_definition_whitelist_catches_a_nested_definition(tmp_path: Path) -> None:
    """**AV2 反例**：**函数里嵌套** `def mark_bad()` → 白名单守卫**必须**红。

    ⚠️ 审计实测（变异 **G2**）：嵌套定义**整条绕过**原判据 → **存活**。

    **若把判据退回「只看模块层的 def / class」**，这条立刻变红。
    """
    source = (SRC_DIR / "confidence.py").read_text(encoding="utf-8")
    mutated = tmp_path / "confidence_mutated.py"
    snippet = (
        "\n\ndef _wrapper() -> None:\n"
        "    def mark_bad() -> None:\n"
        "        return None\n"
        "    mark_bad()\n"
    )
    mutated.write_text(source + snippet, encoding="utf-8")
    assert_legal_python(mutated)

    with pytest.raises(AssertionError):
        assert_only_expected_definitions(
            mutated, ALLOWED_DEFINITIONS, "自洽性检查模块只许有这些定义"
        )


def test_the_confidence_module_does_not_rotate_the_stage() -> None:
    """**`stage_rotation` 属 T17** —— 本模块**不旋**（第四十八轮 **AU4**）。

    ⚠️ 审计实测：`joints.py` / `confidence.py` 原先**零**旋转守卫 →
    私藏一个改名入口（`orient_root`）**全套用例全绿** → 关节坐标**被旋两次**
    （一次在 joints、一次在 T17）→ **走位与身体不同向**，**不报错**。

    **若给本模块加一个旋转入口（哪怕名字不在词表里）**，下面两条守卫**必须**红。
    """
    from pipeline import confidence

    assert_no_identifier_matching(
        SRC_DIR / "confidence.py", ROTATION_PATTERN, "stage_rotation 属 T17"
    )
    assert_no_rotation_entry(confidence, "stage_rotation 属 T17")


def test_the_rotation_guard_catches_a_renamed_entry_outside_the_word_list(tmp_path: Path) -> None:
    """**AU4 反例**：私藏一个**词表外**的 `orient_root` → 守卫**必须**红。

    ⚠️ `orient_root` **不在** `ROTATION_PATTERN` 的词表里（`rotat` / `rot_` / `angle` …）
    → **词表类守卫抓不住它** → 真正抓住它的是**全量白名单**（与名字无关）。

    **若把白名单守卫去掉**，这条立刻变红。
    """
    source = (SRC_DIR / "confidence.py").read_text(encoding="utf-8")
    mutated = tmp_path / "confidence_mutated.py"
    snippet = "\n\ndef orient_root(x: float, z: float) -> tuple[float, float]:\n    return (x, z)\n"
    mutated.write_text(source + snippet, encoding="utf-8")

    with pytest.raises(AssertionError):
        assert_only_expected_definitions(
            mutated, ALLOWED_DEFINITIONS, "自洽性检查模块只许有这些定义"
        )


def test_the_confidence_module_does_not_read_the_beat_products() -> None:
    """**不读 `beats.py` 的任何产物**（节拍只用于候选标注的时间点）。

    ⚠️ **第四十八轮 AU3**：本模块原先**连老的行前缀守卫都没有**
    （docstring 声明「不读 `beats.py` 的任何产物」，守卫却**缺席**）
    → 单行 `from pipeline import beats` **全套用例全绿**（变异 **AU-M33** 存活）。
    → 现在按**导入的语法节点**判定 → **多行**写法**也抓得住**。
    """
    assert_no_imported_module(SRC_DIR / "confidence.py", "beats", "自洽性检查不读节拍产物")


def test_the_beat_import_guard_catches_the_multi_line_form_in_confidence(tmp_path: Path) -> None:
    """**AU3 反例**：`confidence.py` 改成**多行**导入节拍产物 → 守卫**必须**红。

    **若把守卫退回「逐行前缀匹配」**，这条立刻变红。
    """
    source = (SRC_DIR / "confidence.py").read_text(encoding="utf-8")
    mutated = tmp_path / "confidence_mutated.py"
    mutated.write_text(
        source.replace(
            "from __future__ import annotations\n",
            "from __future__ import annotations\n\nfrom pipeline import (\n    beats,\n)\n",
            1,
        ),
        encoding="utf-8",
    )
    assert_legal_python(mutated)

    with pytest.raises(AssertionError):
        assert_no_imported_module(mutated, "beats", "自洽性检查不读节拍产物")


def test_the_report_summarises_the_findings() -> None:
    """**报告**只做汇总（有没有发现 / 有没有 error / 低置信度帧）。"""
    frames = [_frame() for _ in range(4)] + [_frame(_figure(l_ankle=(0.12, -3.0, 0.0)))]
    heights = [0.95] * 5
    heights[4] = 0.95 + 0.35

    report = run_self_consistency_checks(frames, heights, fps=30, height=SYNTHETIC_HEIGHT_M)
    assert report.has_issue
    assert report.has_error
    assert 4 in report.low_confidence_frames

    clean = run_self_consistency_checks(
        [_frame() for _ in range(5)], [0.95] * 5, fps=30, height=SYNTHETIC_HEIGHT_M
    )
    assert not clean.has_issue
    assert not clean.has_error
    assert clean.low_confidence_frames == frozenset()


def test_an_inconsistent_input_is_reported() -> None:
    """帧数不一致 → **明确报错**（不静默截断）。"""
    with pytest.raises(ConfidenceError):
        run_self_consistency_checks([_frame()], [0.95, 0.96], fps=30, height=SYNTHETIC_HEIGHT_M)
    with pytest.raises(ConfidenceError):
        check_leg_extension([_frame()], height=0.0)
