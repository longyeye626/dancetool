"""`pipeline/joints.py` 的单测（阶段 ② · T13）。

覆盖**四条硬约束**（每条都有**真能触发它的反例**）：

1. **19 个关节、顺序固定**（`AGENTS.md` §3.2）→ 顺序错 = 契约错；
2. **33 → 19 映射表逐项落地**（方案 §5.5.1 的映射表）→ 索引对调 / 取错关节 = 错；
3. **坐标轴映射**（MP 的 `+Y` 向下 / `+Z` 远离相机 → 本项目 `+Y` 向上 / `+Z` 朝向镜头）
   → 符号写反 = 镜像 / 上下颠倒，**且不报错**；
4. **派生关节确定性** + **解剖学左右** + **朝向公式**（`cross(leftVec, up)`）。

⚠️ 本文件**不依赖 mediapipe、不联网**（`pipeline/joints.py` 本身**不 import mediapipe**）。

⚠️ **期望值是手算的**（`synthetic_pose.EXPECTED_PROJECT_POSITIONS`），
**不复用生产代码的公式** → 否则断言会变成「用同一个式子自证」（恒真断言）。
"""

from __future__ import annotations

import math
import struct
from pathlib import Path

import pytest
from pipeline import joints
from pipeline.joints import (
    DERIVED_JOINTS,
    DERIVED_ORDER,
    DIRECT_MP_INDICES,
    JOINT_NAMES,
    MP_LANDMARK_COUNT,
    MP_TO_PROJECT_AXIS,
    NECK_RATIO,
    MpLandmark,
    facing_from_shoulders,
    map_frame,
)
from source_guards import (
    ROTATION_PATTERN,
    assert_legal_python,
    assert_no_identifier_matching,
    assert_no_rotation_entry,
    assert_only_expected_definitions,
)
from synthetic_pose import (
    EXPECTED_PROJECT_POSITIONS,
    MP_INDEX_BY_JOINT,
    PROJECT_FIGURE,
    mp_landmarks_from_project,
    rotate_project,
)

#: `AGENTS.md` §3.2 的 19 个关节（**手抄**，用于钉住顺序）。
AGENTS_JOINT_ORDER = (
    "hips",
    "spine",
    "chest",
    "neck",
    "head",
    "l_shoulder",
    "l_elbow",
    "l_wrist",
    "r_shoulder",
    "r_elbow",
    "r_wrist",
    "l_hip",
    "l_knee",
    "l_ankle",
    "l_toe",
    "r_hip",
    "r_knee",
    "r_ankle",
    "r_toe",
)

#: 源码目录（**单一真相源**的守卫用）。
SRC_DIR = Path(__file__).resolve().parents[1] / "src" / "pipeline"


def _frame():
    """造一帧映射结果（合成人偶 → MP landmark → 本项目 19 关节）。"""
    return map_frame(mp_landmarks_from_project())


def _bits(frame) -> bytes:
    """把一帧的坐标与置信度**逐位**打包（用于「两次跑逐位相同」的判据）。

    :param frame: 关节帧
    :returns: 字节串
    """
    payload = bytearray()
    for reading in frame.joints:
        values = list(reading.position) if reading.position is not None else []
        values.extend([] if reading.confidence is None else [reading.confidence])
        for value in values:
            payload += struct.pack("<d", value)
    return bytes(payload)


# ------------------------------------------------- ① 19 个关节、顺序固定


def test_joint_names_follow_the_agenda_order() -> None:
    """**19 个关节、顺序固定**（`AGENTS.md` §3.2）—— 顺序即契约。"""
    assert JOINT_NAMES == AGENTS_JOINT_ORDER
    assert len(JOINT_NAMES) == 19


def test_direct_and_derived_tables_cover_every_joint_exactly_once() -> None:
    """直接表 + 派生表**恰好**覆盖 19 个关节（不重不漏）。"""
    direct = set(DIRECT_MP_INDICES)
    derived = set(DERIVED_JOINTS)
    assert direct | derived == set(JOINT_NAMES)
    assert direct & derived == set()
    assert len(direct) + len(derived) == 19


def test_derived_order_resolves_the_dependency_chain() -> None:
    """派生的**计算顺序**必须让 `chest` 排在 `spine` 前面（否则算不出来）。"""
    assert DERIVED_ORDER.index("chest") < DERIVED_ORDER.index("spine")
    assert DERIVED_ORDER.index("hips") < DERIVED_ORDER.index("spine")
    assert "head" not in DERIVED_ORDER, "head 是直接取用的（MP 鼻尖），不是派生"


# ------------------------------------------------- ② 33 → 19 映射表逐项


def test_direct_mapping_table_matches_the_spec_item_by_item() -> None:
    """**映射表逐项**对方案 §5.5.1 的表（15 个直接取用的关节）。"""
    assert dict(DIRECT_MP_INDICES) == dict(MP_INDEX_BY_JOINT)
    assert DIRECT_MP_INDICES["head"] == 0, "head = MP 鼻尖（审计 D3）"
    assert (DIRECT_MP_INDICES["l_shoulder"], DIRECT_MP_INDICES["r_shoulder"]) == (11, 12)
    assert (DIRECT_MP_INDICES["l_elbow"], DIRECT_MP_INDICES["r_elbow"]) == (13, 14)
    assert (DIRECT_MP_INDICES["l_wrist"], DIRECT_MP_INDICES["r_wrist"]) == (15, 16)
    assert (DIRECT_MP_INDICES["l_hip"], DIRECT_MP_INDICES["r_hip"]) == (23, 24)
    assert (DIRECT_MP_INDICES["l_knee"], DIRECT_MP_INDICES["r_knee"]) == (25, 26)
    assert (DIRECT_MP_INDICES["l_ankle"], DIRECT_MP_INDICES["r_ankle"]) == (27, 28)
    assert (DIRECT_MP_INDICES["l_toe"], DIRECT_MP_INDICES["r_toe"]) == (31, 32)


def test_anatomical_left_and_right_are_paired_by_mp_index() -> None:
    """MP 的编号**自带解剖学左右**：每一对都是「左在前、右在后」。"""
    for left, right in (
        ("l_shoulder", "r_shoulder"),
        ("l_elbow", "r_elbow"),
        ("l_wrist", "r_wrist"),
        ("l_hip", "r_hip"),
        ("l_knee", "r_knee"),
        ("l_ankle", "r_ankle"),
        ("l_toe", "r_toe"),
    ):
        assert DIRECT_MP_INDICES[left] + 1 == DIRECT_MP_INDICES[right], (left, right)


@pytest.mark.parametrize("name", AGENTS_JOINT_ORDER)
def test_every_joint_maps_to_the_hand_computed_position(name: str) -> None:
    """**19 个关节逐项**：输出 = 手算的期望坐标（方案 §5.5.1 的映射表）。"""
    frame = _frame()
    expected = EXPECTED_PROJECT_POSITIONS[name]
    actual = frame.position_of(name)
    assert actual is not None, name
    assert actual[0] == pytest.approx(expected[0], abs=1e-12)
    assert actual[1] == pytest.approx(expected[1], abs=1e-12)
    assert actual[2] == pytest.approx(expected[2], abs=1e-12)


def test_mapping_rejects_a_wrong_landmark_count() -> None:
    """landmark 数量不对 → **明确报错**（不静默补齐）。"""
    with pytest.raises(ValueError):
        map_frame(tuple(mp_landmarks_from_project()[:-1]))


# ------------------------------------------------- ③ 坐标轴映射


def test_axis_mapping_signs_are_written_down() -> None:
    """**坐标轴映射常量**：x 不取反、y 取反、z 取反（方案 §5.5.1 第 1 ~ 3 步）。"""
    assert MP_TO_PROJECT_AXIS["x"] == 1.0
    assert MP_TO_PROJECT_AXIS["y"] == -1.0
    assert MP_TO_PROJECT_AXIS["z"] == -1.0


def test_head_is_above_hips_and_closer_points_toward_the_camera() -> None:
    """**两个方向语义**（不靠朝向断言间接覆盖）：

    * `head.y > hips.y` → MP 的「`+Y` 向下」翻成了本项目的「`+Y` 向上」；
    * MP 里 z **更小**（更靠近相机）的点，映射后 z **更大**（朝向镜头）。
    """
    frame = _frame()
    head = frame.position_of("head")
    hips = frame.position_of("hips")
    assert head is not None and hips is not None
    assert head[1] > hips[1], "头顶必须比髋部高（+Y 向上）"

    landmarks = list(mp_landmarks_from_project())
    # 造一个「比鼻尖更靠近相机」的点（MP 的 z 更小 = 更近）。
    closer = MpLandmark(x=0.0, y=0.0, z=-0.5, visibility=1.0, presence=1.0)
    landmarks[0] = closer
    closer_frame = map_frame(landmarks)
    assert closer_frame.position_of("head") == pytest.approx((0.0, 0.0, 0.5), abs=1e-12)


def test_axis_mapping_has_exactly_one_source_in_the_codebase() -> None:
    """**坐标轴映射只有一处**（不许第二份）。"""
    offenders = [
        path.name
        for path in sorted(SRC_DIR.glob("*.py"))
        if path.name != "joints.py" and "MP_TO_PROJECT_AXIS" in path.read_text(encoding="utf-8")
    ]
    assert offenders == [], f"坐标轴映射常量在别处又出现了：{offenders}"


def test_joint_mapping_has_exactly_one_source_in_the_codebase() -> None:
    """**33 → 19 映射表只有一处**（不许第二份）。"""
    offenders = [
        path.name
        for path in sorted(SRC_DIR.glob("*.py"))
        if path.name != "joints.py" and "DIRECT_MP_INDICES" in path.read_text(encoding="utf-8")
    ]
    assert offenders == [], f"关节映射表在别处又出现了：{offenders}"


# ------------------------------------------------- ④ 派生关节 / 左右 / 朝向


def test_derived_joints_are_bitwise_deterministic() -> None:
    """**派生关节确定性**：同一输入跑两次 → **逐位相同**。"""
    first = _bits(_frame())
    second = _bits(_frame())
    assert first == second


def test_derived_joint_formulas_are_the_specified_ones() -> None:
    """派生公式与方案 §5.5.1 的映射表**逐条**一致。"""
    assert DERIVED_JOINTS["hips"] == "midpoint(l_hip, r_hip)"
    assert DERIVED_JOINTS["chest"] == "midpoint(l_shoulder, r_shoulder)"
    assert DERIVED_JOINTS["spine"] == "0.5 * (hips + chest)"
    assert DERIVED_JOINTS["neck"] == "chest + 0.35 * (head - chest)"
    assert NECK_RATIO == 0.35


def test_anatomical_left_is_on_positive_x_and_right_on_negative_x() -> None:
    """**解剖学左右**：`l_` 在 **+X**、`r_` 在 **−X**（右手系，参考姿态）。"""
    frame = _frame()
    for name in ("l_shoulder", "l_elbow", "l_wrist", "l_hip", "l_knee", "l_ankle", "l_toe"):
        position = frame.position_of(name)
        assert position is not None, name
        assert position[0] > 0, name
    for name in ("r_shoulder", "r_elbow", "r_wrist", "r_hip", "r_knee", "r_ankle", "r_toe"):
        position = frame.position_of(name)
        assert position is not None, name
        assert position[0] < 0, name


def test_face_camera_with_raised_right_hand() -> None:
    """**「面朝相机、抬右手」**（方案 §5.5.1 ③ / 审计 D1 / E12）：

    断言写在**转换后**（本项目坐标）：`r_wrist.x < 0`、`l_wrist.x > 0`、`facing ≈ 0`。
    """
    frame = _frame()
    r_wrist = frame.position_of("r_wrist")
    l_wrist = frame.position_of("l_wrist")
    l_shoulder = frame.position_of("l_shoulder")
    r_shoulder = frame.position_of("r_shoulder")
    assert r_wrist is not None and l_wrist is not None
    assert l_shoulder is not None and r_shoulder is not None

    assert r_wrist[0] < 0, "解剖学右手必须落在 −X（右手系）"
    assert l_wrist[0] > 0, "解剖学左手必须落在 +X（右手系）"

    facing = facing_from_shoulders(l_shoulder, r_shoulder)
    assert facing == pytest.approx(0.0, abs=1e-9), f"facing = {facing}"


def test_facing_follows_the_body_rotation() -> None:
    """**朝向公式** = `cross(leftVec, up)`：身体转多少度，朝向就差多少度。"""
    for angle in (0.0, math.radians(30), math.radians(-75), math.radians(120)):
        figure = {name: rotate_project(point, angle) for name, point in PROJECT_FIGURE.items()}
        frame = map_frame(mp_landmarks_from_project(figure))
        l_shoulder = frame.position_of("l_shoulder")
        r_shoulder = frame.position_of("r_shoulder")
        assert l_shoulder is not None and r_shoulder is not None
        facing = facing_from_shoulders(l_shoulder, r_shoulder)
        assert facing == pytest.approx(angle, abs=1e-9), f"angle = {angle}"


def test_facing_is_not_the_right_vector_variant() -> None:
    """**负控制**：写成 `cross(rightVec, up)` 会让 facing **整体差 180°**。

    这条把「两种写法差多少」写成显式断言 → 将来有人改成 rightVec 变体，
    上面那条 `facing ≈ angle` 会红。
    """
    frame = _frame()
    l_shoulder = frame.position_of("l_shoulder")
    r_shoulder = frame.position_of("r_shoulder")
    assert l_shoulder is not None and r_shoulder is not None

    correct = facing_from_shoulders(l_shoulder, r_shoulder)
    wrong = facing_from_shoulders(r_shoulder, l_shoulder)
    difference = abs(((wrong - correct + math.pi) % (2 * math.pi)) - math.pi)
    assert difference == pytest.approx(math.pi, abs=1e-9), "两种写法竟然一样 → 断言本身没牙"


def test_facing_rejects_a_degenerate_shoulder_vector() -> None:
    """左右肩重合 → **明确报错**（不返回 NaN）。"""
    with pytest.raises(ValueError):
        facing_from_shoulders((0.0, 1.0, 0.0), (0.0, 1.0, 0.0))


# ------------------------------------------------- ⑧ `stage_rotation` 属 T17（第四十八轮 AU4）

#: 本模块**允许定义**的函数 / 类名（**全量白名单**）。
#:
#: ⚠️ **为什么不用词表**：`ROTATION_PATTERN` 是**封闭枚举** → 词表**外**的改名
#: （`orient_root`）**整条绕过** → 「不许旋」这条边界**只挡公开面**。
#: → 改成**全量白名单**：**多一个模块层定义就红** → 与「叫什么名字」**无关**。
ALLOWED_DEFINITIONS: frozenset[str] = frozenset(
    {
        "DERIVED_JOINTS",
        "DERIVED_ORDER",
        "DIRECT_MP_INDICES",
        "Final",
        "JOINT_NAMES",
        "JOINT_PARENTS",
        "JOINT_ROLES",
        "JointFrame",
        "JointFrame.confidence_of",
        "JointFrame.position_of",
        "JointReading",
        "MP_LANDMARK_COUNT",
        "MP_TO_PROJECT_AXIS",
        "Mapping",
        "MappingProxyType",
        "MpLandmark",
        "NECK_RATIO",
        "Sequence",
        "TypeAlias",
        "Vec3",
        "_MIN_TRUSTED_CONFIDENCE",
        "_UP",
        "__all__",
        "_confidence",
        "_cross",
        "_derive",
        "_is_missing",
        "_joint_index",
        "_map_axis",
        "_map_point",
        "_midpoint",
        "_mix",
        "_read_direct",
        "annotations",
        "dataclass",
        "facing_from_shoulders",
        "map_frame",
        "math",
    }
)


def test_joints_does_not_rotate_the_stage() -> None:
    """**`stage_rotation` 属 T17** —— `joints.py` **不旋**（第四十八轮 **AU4**）。

    ⚠️ 审计实测（变异 **AU-M36**）：`joints.py` 私藏一个 `orient_root` → **全套用例全绿**
    → `joints.py` 正是「把 MediaPipe 的轴映射成本项目坐标系」的模块 →
    私藏一个旋转入口 → **关节坐标被旋了两次**（一次在 joints、一次在 T17）
    → **走位与身体不同向**，**不报错**。

    **若给本模块加一个旋转入口（哪怕名字不在词表里）**，下面两条守卫**必须**红。
    """
    assert_no_identifier_matching(SRC_DIR / "joints.py", ROTATION_PATTERN, "stage_rotation 属 T17")
    assert_no_rotation_entry(joints, "stage_rotation 属 T17")


def test_the_joints_module_defines_nothing_beyond_the_allowed_names() -> None:
    """**全量白名单**：模块层**多一个绑定** → **必须**红（与名字无关）。

    ⚠️ **覆盖面（第四十九轮 **AV2** 整改）**：判据从「模块层的 def / class」
    扩到「**模块层的所有绑定**（赋值 / 别名 / 循环目标 …）**+ 嵌套的 def / class**
    （限定名 `outer.inner` / `Class.method`）」。

    **若给本模块加一个 `orient_root`（或任何别的新入口）**，这条立刻变红。
    """
    assert_only_expected_definitions(
        SRC_DIR / "joints.py", ALLOWED_DEFINITIONS, "关节映射模块只许有这些定义"
    )


def test_the_definition_whitelist_catches_a_module_level_assignment(
    tmp_path: Path,
) -> None:
    """**AV2 反例**：**模块层赋值**（`tilt_world = lambda ...`）→ 白名单守卫**必须**红。

    ⚠️ 审计实测（变异 **D4**）：模块层赋值**整条绕过**原判据（它只看 def / class）
    → **527 条用例全绿**（变异存活）→ 「不许旋」这条边界**只挡公开面**。

    **若把判据退回「只看模块层的 def / class」**，这条立刻变红。
    """
    source = (SRC_DIR / "joints.py").read_text(encoding="utf-8")
    mutated = tmp_path / "joints_mutated.py"
    snippet = "\n\ntilt_world = lambda x, z: (x, z)\n"
    mutated.write_text(source + snippet, encoding="utf-8")
    assert_legal_python(mutated)

    with pytest.raises(AssertionError):
        assert_only_expected_definitions(mutated, ALLOWED_DEFINITIONS, "关节映射模块只许有这些定义")


def test_the_definition_whitelist_catches_a_nested_definition(tmp_path: Path) -> None:
    """**AV2 反例**：**函数里嵌套** `def` → 白名单守卫**必须**红。

    ⚠️ 审计实测（变异 **G2**）：嵌套定义**整条绕过**原判据 → **存活**。

    **若把判据退回「只看模块层的 def / class」**，这条立刻变红。
    """
    source = (SRC_DIR / "joints.py").read_text(encoding="utf-8")
    mutated = tmp_path / "joints_mutated.py"
    snippet = (
        "\n\ndef _wrapper() -> None:\n"
        "    def mark_bad() -> None:\n"
        "        return None\n"
        "    mark_bad()\n"
    )
    mutated.write_text(source + snippet, encoding="utf-8")
    assert_legal_python(mutated)

    with pytest.raises(AssertionError):
        assert_only_expected_definitions(mutated, ALLOWED_DEFINITIONS, "关节映射模块只许有这些定义")


def test_the_definition_whitelist_catches_a_class_method(tmp_path: Path) -> None:
    """**AV2 反例**：**类里的方法** → 白名单守卫**必须**红。

    ⚠️ 审计实测（变异 **G1**）：类里的方法**整条绕过**原判据 → **存活**。

    **若把判据退回「只看模块层的 def / class」**，这条立刻变红。
    """
    source = (SRC_DIR / "joints.py").read_text(encoding="utf-8")
    mutated = tmp_path / "joints_mutated.py"
    snippet = (
        "\n\nclass _Holder:\n"
        "    def orient_root(self, x: float, z: float) -> tuple[float, float]:\n"
        "        return (x, z)\n"
    )
    mutated.write_text(source + snippet, encoding="utf-8")
    assert_legal_python(mutated)

    with pytest.raises(AssertionError):
        assert_only_expected_definitions(mutated, ALLOWED_DEFINITIONS, "关节映射模块只许有这些定义")


def test_the_rotation_guard_catches_a_renamed_entry_outside_the_word_list(tmp_path: Path) -> None:
    """**AU4 反例**：私藏一个**词表外**的 `orient_root` → 守卫**必须**红。

    ⚠️ `orient_root` **不在** `ROTATION_PATTERN` 的词表里 → **词表类守卫抓不住它**
    → 真正抓住它的是**全量白名单**（与名字无关）。

    **若把白名单守卫去掉**，这条立刻变红。
    """
    source = (SRC_DIR / "joints.py").read_text(encoding="utf-8")
    mutated = tmp_path / "joints_mutated.py"
    snippet = "\n\ndef orient_root(x: float, z: float) -> tuple[float, float]:\n    return (x, z)\n"
    mutated.write_text(source + snippet, encoding="utf-8")

    with pytest.raises(AssertionError):
        assert_only_expected_definitions(mutated, ALLOWED_DEFINITIONS, "关节映射模块只许有这些定义")


# ------------------------------------------------- 置信度 / 可见性


def test_confidence_is_the_more_conservative_of_visibility_and_presence() -> None:
    """置信度 = min(可见度, 存在度)。"""
    landmarks = list(mp_landmarks_from_project())
    landmarks[11] = MpLandmark(x=0.18, y=-0.45, z=0.0, visibility=0.95, presence=0.60)
    frame = map_frame(landmarks)
    assert frame.confidence_of("l_shoulder") == pytest.approx(0.60)


def test_confidence_is_none_when_the_model_provides_nothing() -> None:
    """模型**没给**可见度 / 存在度 → 置信度 `None`（**不用 0 冒充**）。"""
    landmarks = list(mp_landmarks_from_project())
    landmarks[15] = MpLandmark(x=0.26, y=0.10, z=-0.08)
    frame = map_frame(landmarks)
    assert frame.confidence_of("l_wrist") is None


def test_missing_landmark_is_none_not_zero() -> None:
    """**presence = 0**（不在画面里）→ 位置与置信度都是 `None`，**不是 0**。"""
    landmarks = list(mp_landmarks_from_project())
    landmarks[16] = MpLandmark(x=-0.24, y=-0.70, z=-0.06, visibility=0.0, presence=0.0)
    frame = map_frame(landmarks)
    assert frame.position_of("r_wrist") is None
    assert frame.confidence_of("r_wrist") is None
    assert frame.joints[10].presence == 0.0


def test_derived_joint_inherits_a_missing_source() -> None:
    """来源缺失 → **派生关节也缺失**（不拿半个身子冒充整个人）。"""
    landmarks = list(mp_landmarks_from_project())
    landmarks[23] = MpLandmark(x=0.10, y=0.02, z=0.0, visibility=0.0, presence=0.0)
    frame = map_frame(landmarks)
    assert frame.position_of("l_hip") is None
    assert frame.position_of("hips") is None
    assert frame.position_of("spine") is None


def test_derived_confidence_is_the_weakest_source() -> None:
    """派生关节的置信度 = **来源的最小值**。"""
    landmarks = list(mp_landmarks_from_project())
    landmarks[23] = MpLandmark(x=0.10, y=0.02, z=0.0, visibility=0.55, presence=0.70)
    frame = map_frame(landmarks)
    assert frame.confidence_of("hips") == pytest.approx(0.55)


def test_low_confidence_landmarks_are_treated_as_missing() -> None:
    """**低置信 = 缺失**（第四十四轮 **AQ1**）：`presence` 或 `visibility` **< 0.5** →
    `position = None`。

    ⚠️ **不是 `presence == 0`** —— 真实输出里**不在画面里**的踝关节给的是
    `**3.0e-07 > 0`** → 按 `== 0` 判 → 在真实数据上**触发 0/4** →
    **幻觉脚点被当成真脚** → 接地与 `scale` 被污染（**不报错**）。
    """
    landmarks = list(mp_landmarks_from_project())
    landmarks[27] = MpLandmark(x=0.12, y=0.28, z=0.0, visibility=0.90, presence=3.0e-07)
    landmarks[28] = MpLandmark(x=-0.11, y=0.28, z=-0.01, visibility=0.90, presence=2.9e-07)
    landmarks[31] = MpLandmark(x=0.12, y=0.30, z=0.12, visibility=0.90, presence=9.5e-07)
    frame = map_frame(landmarks)
    for name in ("l_ankle", "r_ankle", "l_toe"):
        assert frame.position_of(name) is None, name
        assert frame.confidence_of(name) is None, name


def test_low_visibility_also_makes_a_joint_missing() -> None:
    """**可见度过低同样算缺失**（判据是 `presence` **或** `visibility`）。"""
    landmarks = list(mp_landmarks_from_project())
    landmarks[15] = MpLandmark(x=0.26, y=0.10, z=-0.08, visibility=0.31, presence=0.95)
    frame = map_frame(landmarks)
    assert frame.position_of("l_wrist") is None


def test_the_trust_threshold_is_written_down() -> None:
    """**阈值写死 = 0.5**（MediaPipe 的惯例值）—— 改动它必须让上面的用例变红。"""
    assert joints._MIN_TRUSTED_CONFIDENCE == 0.5


def test_landmark_count_is_the_blazepose_contract() -> None:
    """BlazePose 的 landmark 数 = 33（常量与规格一致）。"""
    assert MP_LANDMARK_COUNT == 33
    assert len(mp_landmarks_from_project()) == 33
