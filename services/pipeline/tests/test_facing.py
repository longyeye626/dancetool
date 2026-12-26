"""`pipeline/facing.py` 的单测（阶段 ② · T15）。

覆盖**第四十五轮审计 §7X.2 的 T15 准入清单**（逐条都有**真能触发它的反例**）：

1. **必须复用** `pipeline.joints.facing_from_shoulders()`（**不许另写一份叉积**）；
2. **8 点方位在度域算**（8 个扇区边界 + 舞者口径 + **跨语言一致性**）；
3. **180° 时序消歧**（**确定性**；**不许**只靠单帧几何）；
4. **消歧帧必须登记**（**四字段**口径 + `reason = temporal_disambig` + **带 `member_id`**）；
5. **朝向与坐标同源同帧**（逐帧一一对应）；
6. **`stage_rotation` 属 T17**（不抢活）· **不读 `beats.py` 的产物**；
7. **不变式 ⑧ 自检**（含「消歧帧不登记 → **必然假红**」那条坑）。

⚠️ 本文件**不依赖 MediaPipe、不联网**（用**合成关节序列**）。
⚠️ **期望值是手算的**（不复用生产代码的公式）→ 否则断言会变成「用同一个式子自证」。
"""

from __future__ import annotations

import math
import re
from collections.abc import Mapping
from dataclasses import replace
from pathlib import Path

import pytest
from pipeline.facing import (
    DISAMBIGUATION_REASON,
    FACING_8_LABELS,
    FacingError,
    FacingOverride,
    FacingTrack,
    angular_distance,
    assert_facing_invariant,
    check_facing_invariant,
    covered_frames,
    facing_index,
    facing_to_points,
    geometric_facing,
    normalize_facing,
    resolve_facing,
)
from pipeline.joints import JointFrame, facing_from_shoulders, map_frame
from source_guards import (
    ROTATION_PATTERN,
    SRC_DIR,
    assert_no_identifier_matching,
    assert_no_rotation_entry,
    module_identifiers,
)
from synthetic_pose import (
    MP_INDEX_BY_JOINT,
    PROJECT_FIGURE,
    mp_landmarks_from_project,
    rotate_project,
)

#: **共享基准**：core（TS）那边的扇区边界期望表 —— 改一处必须改另一处。
SHARED_TS_FACING_TEST = (
    Path(__file__).resolve().parents[3] / "packages" / "material" / "test" / "facing.test.ts"
)

#: **8 个扇区边界**（与 core 的 `facing.test.ts` **逐条相同**）。
BOUNDARY_CASES: tuple[tuple[float, str], ...] = (
    (22.5, "1点"),
    (-22.5, "2点"),
    (67.5, "8点"),
    (-67.5, "3点"),
    (112.5, "7点"),
    (-112.5, "4点"),
    (157.5, "6点"),
    (-157.5, "5点"),
)

#: **缺失 / 低置信**的阈值（与 `pipeline.joints` 同一套判据）。
MISSING_PRESENCE: float = 3.0e-07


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
    *,
    presence_by_joint: Mapping[str, float] | None = None,
) -> JointFrame:
    """造一帧（走 **T13 的映射链路** → 本项目坐标系）。

    :param figure: 项目坐标表（默认 `PROJECT_FIGURE`）
    :param presence_by_joint: 逐关节覆盖的**存在度**
    :returns: 一帧的 19 个关节读数
    """
    source = dict(PROJECT_FIGURE) if figure is None else dict(figure)
    landmarks = list(mp_landmarks_from_project(source))
    for name, value in (presence_by_joint or {}).items():
        index = MP_INDEX_BY_JOINT[name]
        landmarks[index] = replace(landmarks[index], presence=value)
    return map_frame(tuple(landmarks))


def _swapped_shoulders() -> dict[str, tuple[float, float, float]]:
    """**左右标签认反**的假人偶（模型把 `l_` / `r_` 搞反了）。

    ⚠️ 这是**真实失败模式**：MediaPipe 偶尔把左右**编号**认反 → 肩向量取反
    → 几何朝向**差 180°** → 必须靠**时序消歧**钉回去。

    :returns: 坐标表
    """
    return _figure(
        l_shoulder=PROJECT_FIGURE["r_shoulder"],
        r_shoulder=PROJECT_FIGURE["l_shoulder"],
    )


def _sequence_with_a_middle_flip() -> list[JointFrame]:
    """10 帧的合成序列：第 4 ~ 6 帧**左右标签认反**（其余正常）。

    :returns: 逐帧读数
    """
    normal = _frame()
    flipped = _frame(_swapped_shoulders())
    return [normal if index < 4 or index >= 7 else flipped for index in range(10)]


def _naive_index_in_radians(facing: float) -> int:
    """**反面教材**：在**弧度域**用 naive `round` 算扇区（`AGENTS.md` §9 点名的错法）。

    :param facing: 朝向角（**弧度**）
    :returns: 方位序号 0 ~ 7
    """
    return math.floor(facing / (math.pi / 4.0) + 0.5) % 8


# ------------------------------------------------- ① 复用肩向量公式（不许另写叉积）


def test_the_facing_reuses_the_joints_shoulder_formula() -> None:
    """**必须复用** `joints.facing_from_shoulders()` —— 逐帧与它**逐位一致**。

    ⚠️ 写成 `cross(rightVec, up)` → `facing` **整体差 180°**，且**不报错**
    （`AGENTS.md` §9 陷阱清单点名）。
    """
    frames = [_frame()] * 4
    track = resolve_facing(frames, member_id="center", fps=30)

    for index, frame in enumerate(frames):
        left = frame.position_of("l_shoulder")
        right = frame.position_of("r_shoulder")
        assert left is not None and right is not None
        expected = facing_from_shoulders(left, right)
        assert track.facings[index] == pytest.approx(expected, abs=1e-12)


def test_facing_does_not_implement_its_own_cross_product() -> None:
    """**源码级守卫**：T15 **不许**自己写叉积 / 自己算朝向角。

    * `facing_from_shoulders` **必须**被导入并调用（复用）；
    * `atan2` **不得**出现（本模块只做消歧与方位，不重新解几何朝向）；
    * 标识符里**不得**有 `cross`（不许另写一份叉积）。
    """
    text = (SRC_DIR / "facing.py").read_text(encoding="utf-8")
    assert "facing_from_shoulders" in text, "T15 必须复用 joints 的肩向量公式"
    assert "atan2" not in text, "T15 不许自己算朝向角（只做消歧与方位）"
    identifiers = module_identifiers(SRC_DIR / "facing.py")
    assert "cross" not in identifiers, "T15 不许另写一份叉积"
    assert "_cross" not in identifiers, "T15 不许另写一份叉积"


# ------------------------------------------------- ② 8 点方位：度域 + 边界 + 跨语言


@pytest.mark.parametrize(("degrees", "label"), BOUNDARY_CASES)
def test_the_eight_sector_boundaries_map_to_the_expected_points(degrees: float, label: str) -> None:
    """**8 个扇区边界**逐条对上（**度域 + floor**；边界取顺时针方向的后一个）。

    ⚠️ **半开区间**：正好落在边界上 → 取**顺时针方向的后一个**方位。
    """
    radians = math.radians(degrees)

    assert facing_to_points(radians) == label
    assert FACING_8_LABELS[facing_index(radians)] == label


def test_the_eight_point_table_matches_the_shared_typescript_expectations() -> None:
    """**跨语言一致性**：Python 端的 8 点方位必须与 core（TS）**逐条一致**。

    ⚠️ **共享基准 = `packages/material/test/facing.test.ts` 的边界表**
    （**改一处必须改另一处** → 这条断言会立刻变红）。
    """
    text = SHARED_TS_FACING_TEST.read_text(encoding="utf-8")
    shared = [
        (float(value), label)
        for value, label in re.findall(r"\[(-?\d+(?:\.\d+)?), '(\d点)'\]", text)
    ]

    assert len(shared) == 8, "共享基准表应当有 8 个边界"
    for degrees, label in shared:
        assert facing_to_points(math.radians(degrees)) == label, degrees


def test_normalize_facing_maps_into_the_half_open_interval() -> None:
    """**归一化到 `(-π, π]`** —— `-π` 要归到 `+π`（半开区间的**方向**别搞反）。"""
    assert normalize_facing(math.pi) == pytest.approx(math.pi, abs=1e-12)
    assert normalize_facing(-math.pi) == pytest.approx(math.pi, abs=1e-12)
    assert normalize_facing(2 * math.pi) == pytest.approx(0.0, abs=1e-12)
    assert normalize_facing(0.2 + math.pi) == pytest.approx(0.2 - math.pi, abs=1e-12)


def test_the_dancer_convention_is_used_for_the_eight_points() -> None:
    """**舞者口径**（R12）：**3 点 = 角色右手** / **7 点 = 角色左手**。

    ⚠️ **不得**改成「观众视角」：那与舞者口径**正好相反** → 8 点方位整体差 180° 且**不报错**。
    """
    assert facing_to_points(0.0) == "1点"
    assert facing_to_points(math.radians(90)) == "7点"
    assert facing_to_points(math.radians(-90)) == "3点"
    assert facing_to_points(math.pi) == "5点"


def test_the_radian_domain_naive_formula_would_be_wrong_at_the_boundaries() -> None:
    """**反面教材**：在**弧度域** naive `round` → 扇区边界**差一整个扇区**，且**不报错**。

    这条用例的作用是**证明「必须在度域算」这条约束是真的** ——
    如果哪天有人把公式改成弧度域，这条会立刻变红。
    """
    differences = []
    for degrees, _label in BOUNDARY_CASES:
        radians = math.radians(degrees)
        naive = FACING_8_LABELS[_naive_index_in_radians(radians)]
        correct = facing_to_points(radians)
        if naive != correct:
            differences.append((degrees, naive, correct))

    assert len(differences) == len(BOUNDARY_CASES), "8 个边界应当**全部**被弧度域算法算错"
    assert (22.5, "2点", "1点") in differences


# ------------------------------------------------- ③ 180° 时序消歧


def test_the_temporal_disambiguation_resolves_the_middle_flip() -> None:
    """**180° 时序消歧**：第 4 ~ 6 帧左右**标签认反** → 整段朝向**连续**。

    ⚠️ **不许**只靠单帧几何：单帧几何在标签认反的帧上给的是 `π`（差 180°）
    → 整段出现 **180° 的跳变** → 渲染上人偶**背对镜头**且**不报错**。
    """
    frames = _sequence_with_a_middle_flip()
    track = resolve_facing(frames, member_id="center", fps=30)

    # 几何值：第 4 ~ 6 帧**确实是** π（左右标签认反 → 肩向量取反）
    for index in (4, 5, 6):
        geometric = geometric_facing(frames[index])
        assert geometric == pytest.approx(math.pi, abs=1e-9)
    assert geometric_facing(frames[0]) == pytest.approx(0.0, abs=1e-12)

    # 消歧之后：整段**连续**（都 ≈ 0）
    for index in range(10):
        assert track.facings[index] == pytest.approx(0.0, abs=1e-9)
    jumps = [
        angular_distance(first, second)
        for first, second in zip(track.facings, track.facings[1:], strict=False)
    ]
    assert max(jumps) < 1e-9, "整段不允许有 180° 的跳变"


def test_the_resolution_is_deterministic() -> None:
    """**确定性**：同样输入 → 逐位相同的输出（不依赖随机 / 时钟 / 遍历序）。"""
    frames = _sequence_with_a_middle_flip()

    first = resolve_facing(frames, member_id="center", fps=30)
    second = resolve_facing(frames, member_id="center", fps=30)

    assert first.facings == second.facings
    assert first.overrides == second.overrides


def test_the_anchor_facing_decides_the_whole_segment() -> None:
    """**锚点**：调用方给了 `anchor_facing` → 第一帧按它解 → 整段跟着它走。

    ⚠️ 没有锚点时**默认**以第一个可解算帧的几何值为锚（**不翻转**）。
    """
    frames = _sequence_with_a_middle_flip()

    default = resolve_facing(frames, member_id="center", fps=30)
    anchored = resolve_facing(frames, member_id="center", fps=30, anchor_facing=math.pi)

    assert default.facings[0] == pytest.approx(0.0, abs=1e-9)
    assert anchored.facings[0] == pytest.approx(math.pi, abs=1e-9)
    # 锚点变了 → **登记的区间也变了**（消歧帧换了）
    assert anchored.overrides[0].start == pytest.approx(0.0)
    assert default.overrides[0].start == pytest.approx(4 / 30)


# ------------------------------------------------- ④ 消歧帧登记（四字段口径）


def test_the_disambiguated_frames_are_registered_with_the_four_field_shape() -> None:
    """**消歧帧必须登记**：四字段 + `reason = temporal_disambig` + **带 `member_id`**。

    ⚠️ **不登记则不变式 ⑧ 必然假红**（这些帧的 `facing` **故意** ≠ `cross(l−r, up)`）。
    ⚠️ **正好四个字段**（schema 的 `facing_override` 是 `additionalProperties: false`）。
    """
    frames = _sequence_with_a_middle_flip()
    track = resolve_facing(frames, member_id="center", fps=30)

    assert len(track.overrides) == 1
    item = track.overrides[0]
    assert item.member_id == "center"
    assert item.reason == DISAMBIGUATION_REASON == "temporal_disambig"
    # 帧 → 秒：区间 = `[4, 7)` → `[4/30, 7/30)`
    assert item.start == pytest.approx(4 / 30)
    assert item.end == pytest.approx(7 / 30)

    payload = item.to_dict()
    assert set(payload) == {"member_id", "start", "end", "reason"}
    assert payload["member_id"] == "center"
    assert payload["reason"] == "temporal_disambig"


def test_the_registered_interval_is_half_open() -> None:
    """登记区间 = **`[start, end)`**（与 core 的语义一致）→ 第 7 帧**不在**区间内。"""
    frames = _sequence_with_a_middle_flip()
    track = resolve_facing(frames, member_id="center", fps=30)

    tampered = FacingTrack(
        member_id=track.member_id,
        fps=track.fps,
        facings=tuple(
            value if 4 <= index < 7 else (0.5 if value is not None else None)
            for index, value in enumerate(track.facings)
        ),
        overrides=track.overrides,
    )

    violations = check_facing_invariant(frames, tampered)
    reported = {int(item.split()[1]) for item in violations}
    assert reported == {0, 1, 2, 3, 7, 8, 9}


# ------------------------------------------------- ⑤ 不变式 ⑧ 自检


def test_the_invariant_check_passes_on_a_clean_track() -> None:
    """**不变式 ⑧ 成立**：未被登记覆盖的帧，`facing` == `cross(l−r, up)`。"""
    frames = _sequence_with_a_middle_flip()
    track = resolve_facing(frames, member_id="center", fps=30)

    assert check_facing_invariant(frames, track) == ()
    assert_facing_invariant(frames, track)


def test_the_invariant_check_catches_unregistered_disambiguated_frames() -> None:
    """**「必然假红」那条坑**：消歧帧**不登记** → 自检必须把它报出来。

    ⚠️ 这正是审计 F3 说的：**登记漏了 → 不变式 ⑧ 在那些帧上必然红**。
    """
    frames = _sequence_with_a_middle_flip()
    track = resolve_facing(frames, member_id="center", fps=30)

    unregistered = FacingTrack(
        member_id=track.member_id,
        fps=track.fps,
        facings=track.facings,
        overrides=(),
    )

    violations = check_facing_invariant(frames, unregistered)
    assert len(violations) == 3
    with pytest.raises(FacingError):
        assert_facing_invariant(frames, unregistered)


# ------------------------------------------------- ⑥ 越界与缺失


def test_facing_does_not_implement_stage_rotation() -> None:
    """**`stage_rotation` 属 T17**（整帧旋转）—— T15 **不做**（别抢）。

    ⚠️ **不得**把 `stage_rotation` 偷偷折进 `facing`（审计 §7X.2 第 6 条）。
    """
    assert_no_identifier_matching(SRC_DIR / "facing.py", ROTATION_PATTERN, "stage_rotation 属 T17")
    from pipeline import facing

    assert_no_rotation_entry(facing, "stage_rotation 属 T17")


def test_facing_does_not_read_the_beat_products() -> None:
    """**T15 不读 `beats.py` 的任何产物**（审计 §7X.2 第 7 条）。"""
    text = (SRC_DIR / "facing.py").read_text(encoding="utf-8")
    imports = [line for line in text.splitlines() if line.strip().startswith(("import ", "from "))]
    assert not any("beats" in line for line in imports)
    assert "downbeats" not in text


def test_a_frame_without_shoulders_is_unresolved_and_warned() -> None:
    """**缺肩** → 该帧**无法解算**（`None`）+ **warning**（不许静默）。"""
    broken = _frame(
        presence_by_joint={"l_shoulder": MISSING_PRESENCE, "r_shoulder": MISSING_PRESENCE}
    )
    assert broken.position_of("l_shoulder") is None
    assert geometric_facing(broken) is None

    track = resolve_facing([broken, _frame()], member_id="center", fps=30)

    assert track.facings[0] is None
    assert track.facings[1] == pytest.approx(0.0, abs=1e-12)
    assert any(warning.code == "shoulders_unavailable" for warning in track.warnings)
    assert track.warnings[0].frame_indices == (0,)


def test_a_segment_without_any_shoulders_raises() -> None:
    """整段**没有一帧**能解算朝向 → **明确报错**（不静默降级）。"""
    broken = _frame(
        presence_by_joint={"l_shoulder": MISSING_PRESENCE, "r_shoulder": MISSING_PRESENCE}
    )
    with pytest.raises(FacingError):
        resolve_facing([broken] * 3, member_id="center", fps=30)


def test_the_facing_and_the_coordinates_come_from_the_same_frame() -> None:
    """**朝向与坐标同源同帧** —— 逐帧一一对应（不许有「时间漂移」）。"""
    angles = [0.0, 0.2, 0.4, 0.6]
    frames = [
        _frame({name: rotate_project(point, angle) for name, point in PROJECT_FIGURE.items()})
        for angle in angles
    ]

    track = resolve_facing(frames, member_id="center", fps=30)

    assert len(track.facings) == len(frames)
    for index, angle in enumerate(angles):
        assert track.facings[index] == pytest.approx(angle, abs=1e-9)


# ------------------------------------------------- ⑦ 全局帧基准（第四十六轮 AS1）


def test_the_registration_uses_the_global_frame_basis() -> None:
    """**登记用【全局帧号】**：`start_index = 50` 时登记的秒 = 全局帧号 / fps。

    ⚠️ 包内 `facing_overrides[].start / .end` 的语义是**绝对秒**，core 读侧
    `Math.round(秒 × fps)` 还原出的是**全局帧号** → 登记**必须**由全局帧号换算。

    **若把 `resolve_facing` 改成「拿段内局部下标当帧号」**，这条立刻变红：
    秒值会从 `54/30` 变成 `4/30`（错位 **50 帧 = 1.667 s**）。
    """
    frames = _sequence_with_a_middle_flip()
    track = resolve_facing(frames, member_id="center", fps=30, start_index=50)

    assert len(track.overrides) == 1
    item = track.overrides[0]
    # 段内消歧帧 4 ~ 6 → **全局**帧 54 ~ 56 → 半开区间 [54, 57)
    assert item.start == pytest.approx(54 / 30)
    assert item.end == pytest.approx(57 / 30)

    # core 读侧口径（`Math.round` = 半值进位）：秒 × fps → 全局帧号
    assert math.floor(item.start * 30 + 0.5) == 54
    assert math.floor(item.end * 30 + 0.5) == 57

    # 被覆盖的**全局帧** = {54, 55, 56}
    covered = covered_frames(
        track.overrides, member_id="center", fps=30, frame_count=10, start_index=50
    )
    assert covered == frozenset({54, 55, 56})


def test_the_old_local_index_basis_is_wrong_on_the_same_sample() -> None:
    """**反面教材**：拿**段内局部下标**当帧号 → 登记落在**错误的时间窗**。

    同一份样本（`start_index = 50`、段内消歧帧 4 ~ 6）：

    * **旧式**给出 `[4/30, 7/30)` → core 读侧还原出**全局帧 4 ~ 6**；
    * **正确口径**给出 `[54/30, 57/30)` → 还原出**全局帧 54 ~ 56**。

    → 旧式覆盖的帧与真正被消歧的帧**整整错开 50 帧 = 1.667 s**，
    且**全程不报错**（第四十六轮 AS1 的原始病灶）。
    """
    frames = _sequence_with_a_middle_flip()
    track = resolve_facing(frames, member_id="center", fps=30, start_index=50)

    old = FacingOverride(member_id="center", start=4 / 30, end=7 / 30, reason=DISAMBIGUATION_REASON)
    old_frames = covered_frames([old], member_id="center", fps=30, frame_count=10, start_index=0)
    new_frames = covered_frames(
        track.overrides, member_id="center", fps=30, frame_count=10, start_index=50
    )

    assert old_frames == frozenset({4, 5, 6})
    assert new_frames == frozenset({54, 55, 56})
    assert old_frames.isdisjoint(new_frames)
    # 错位量 = start_index = 50 帧 = 1.667 s
    assert 54 - 4 == 50
    assert pytest.approx(1.6667, abs=1e-4) == 50 / 30


def test_the_invariant_check_aligns_the_covered_frames_with_the_local_index() -> None:
    """**全局帧 ↔ 段内局部下标的对齐**：自检仍按**段内**下标报告违规。

    ⚠️ 若自检把登记的**全局**帧号直接拿去和**段内**下标比 → 消歧帧不再被跳过
    → 不变式 ⑧ **必然假红**（3 条违规）→ 这条立刻变红。
    """
    frames = _sequence_with_a_middle_flip()
    track = resolve_facing(frames, member_id="center", fps=30, start_index=50)

    assert check_facing_invariant(frames, track) == ()
    assert_facing_invariant(frames, track)


# ------------------------------------------------- ⑧ 过度登记顶不掉守门（第四十六轮 AS8）


def test_an_over_wide_registration_cannot_disable_the_gate() -> None:
    """**过度登记顶不掉守门**：一条覆盖整段的登记 → 差 0.3 rad 也**必须**报违规。

    ⚠️ 原先的实现是「被登记覆盖 → 直接跳过」→ 一条覆盖整段的登记让**所有帧**被跳过
    → `facing` 与几何值差 **0.3 rad** 也**照绿** → 守门被顶掉**且不报错**（审计 AS8）。

    **若把「`temporal_disambig` 的登记必须对应『差 ≈ π』」这条校验去掉**，这条立刻变红
    （违规列表变空）。
    """
    frames = [_frame() for _ in range(6)]
    track = FacingTrack(
        member_id="center",
        fps=30,
        facings=tuple(0.3 for _ in frames),
        overrides=(
            FacingOverride(
                member_id="center",
                start=0.0,
                end=6 / 30,
                reason=DISAMBIGUATION_REASON,
            ),
        ),
    )

    violations = check_facing_invariant(frames, track)
    assert len(violations) == 6
    assert all("过度登记" in item for item in violations)


def test_a_manual_point_registration_is_not_judged_by_the_pi_rule() -> None:
    """`manual_point`（8 点离散覆盖）**不适用**「差 ≈ π」的校验 —— 两条原因分开处理。

    ⚠️ 8 点覆盖的差值**本就不该**是 π → 若把这条校验套到人工覆盖上，正常的人工标注会被误判。
    """
    frames = [_frame() for _ in range(4)]
    track = FacingTrack(
        member_id="center",
        fps=30,
        facings=tuple(0.3 for _ in frames),
        overrides=(
            FacingOverride(member_id="center", start=0.0, end=4 / 30, reason="manual_point"),
        ),
    )

    assert check_facing_invariant(frames, track) == ()
