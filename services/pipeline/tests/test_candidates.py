"""`pipeline/candidates.py` 的单测（阶段 ② · **T18-B1** · 候选标注）。

逐条覆盖**四类候选**（方案 §5.5 管线的第 ⑪ 步）的判据，外加三条**元约束**：

1. **四类候选都产出**（8 拍边界 / **朝向分段** / 队形变化点 / 低置信度段）；
2. **候选 ≠ 权威值**（每一条都带 `status = "candidate"` · `confirmed = False`）；
3. **确定性**（同一输入 → **逐字节**相同）· **全局帧基准** · **不进素材包**。

⚠️ 本文件**不依赖 MediaPipe、不联网**（用**合成**输入）。
⚠️ **期望值是手算的**（不复用生产代码的公式）→ 否则断言会变成「用同一个式子自证」。
"""

from __future__ import annotations

import ast
import json
import math
import re
from pathlib import Path

import pytest
from pipeline.beats import BeatCue, BeatGrid, EightCount
from pipeline.candidates import (
    CANDIDATE_EIGHT_COUNT,
    CANDIDATE_FACING_BLOCK,
    CANDIDATE_FORMATION_CHANGE,
    CANDIDATE_LOW_CONFIDENCE,
    CANDIDATE_STATUS,
    Candidate,
    CandidateError,
    build_candidates,
    detect_eight_count_candidates,
    detect_facing_block_candidates,
    detect_formation_change_candidates,
    detect_low_confidence_candidates,
)
from pipeline.confidence import ConfidenceIssue, ConfidenceReport
from pipeline.joints import JOINT_NAMES, JointFrame, JointReading

#: 帧率（合成输入统一用它 → 秒值可手算）。
FPS: int = 30

#: **schema 的唯一真相源**（候选**不进包** → 断言的依据）。
SCHEMA_PATH: Path = Path(__file__).resolve().parents[3] / "schema" / "material.schema.json"

#: **唯一真相源**（`实施方案.md`）—— 候选类别必须与实现**逐条一致**（AX1）。
SPEC_PATH: Path = Path(__file__).resolve().parents[3] / "实施方案.md"

#: **执行计划**（`后台工具实施计划.md`）—— §11 规则 5 的同批同步对象（AX1）。
PLAN_PATH: Path = Path(__file__).resolve().parents[3] / "后台工具实施计划.md"

#: **源码**（确定性守卫扫它）。
CANDIDATES_SOURCE: Path = Path(__file__).resolve().parents[1] / "src" / "pipeline" / "candidates.py"
#: **确定性守卫**禁止的**模块名根**（= 守卫的承诺范围 · 与实现一致）。
FORBIDDEN_IMPORT_ROOTS: frozenset[str] = frozenset(
    {"random", "time", "datetime", "os", "uuid", "secrets", "numpy"}
)


def _imported_module_roots(source: str) -> set[str]:
    """取一段 Python 源码里**导入**的模块名根（**AST 级**）。

    :param source: 源码文本
    :returns: 模块名根集合（from a.b import c -> a）
    """
    tree = ast.parse(source)
    roots: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                roots.add(alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                roots.add("." * node.level + (node.module or ""))
            elif node.module:
                roots.add(node.module.split(".")[0])
    return roots


def _forbidden_import_roots(source: str) -> list[str]:
    """**确定性守卫的判据本体** —— 返回源码里被禁的模块名根（排序后）。

    ⚠️ **判据必须能「被喂源码」**（第五十二轮 **AY4**）：原先那条用例**只**断言
    「**当前** candidates.py 没 import 这些模块」→ 那是**恒真式自检**
    （当前文件当然干净）→ 有人把 forbidden 名单改小（重构 / 抄一份新名单）
    → **全套仍全绿**（审计实测：变异存活）→ 「候选集可复现」这条性质**无人守**。
    → 现在判据抽成本函数（**可喂任意源码**），并由合成源码用例钉住。

    :param source: 源码文本
    :returns: 被禁的模块名根列表（空 = 干净）
    """
    return sorted(_imported_module_roots(source) & FORBIDDEN_IMPORT_ROOTS)


def _beat_grid() -> BeatGrid:
    """造一个节拍网格（**两个** 8 拍组 → 两个 8 拍边界候选）。

    :returns: 节拍网格
    """
    return BeatGrid(
        bpm=120.0,
        offset=0.0,
        beats=(0.0, 0.5, 1.0, 1.5, 2.0, 2.5, 3.0, 3.5, 4.0),
        downbeats=(0.0, 2.0, 4.0),
        eight_counts=(
            EightCount(index=1, start=0.0, end=1.5, beat_start=0, beat_end=3),
            EightCount(index=2, start=2.0, end=3.5, beat_start=4, beat_end=7),
        ),
        cues=(BeatCue(t=0.25, type="cue", note="半拍"),),
    )


def _joint_frame(*, missing: tuple[str, ...] = (), low: tuple[str, ...] = ()) -> JointFrame:
    """造一帧 19 个关节的读数（位置随便给 —— 本模块只看**存在性 / 可信度**）。

    :param missing: 判成**缺失**的关节名
    :param low: 可信度**偏低**的关节名
    :returns: 一帧
    """
    readings: list[JointReading] = []
    for name in JOINT_NAMES:
        if name in missing:
            readings.append(
                JointReading(
                    position=None,
                    confidence=None,
                    visibility=0.2,
                    presence=0.2,
                )
            )
            continue
        confidence = 0.2 if name in low else 0.9
        readings.append(
            JointReading(
                position=(0.0, 0.5, 0.0),
                confidence=confidence,
                visibility=confidence,
                presence=confidence,
            )
        )
    return JointFrame(joints=tuple(readings))


def _frames(count: int) -> tuple[JointFrame, ...]:
    """造若干帧「一切正常」的读数。

    :param count: 帧数
    :returns: 逐帧读数
    """
    return tuple(_joint_frame() for _ in range(count))


def _report() -> ConfidenceReport:
    """造一份自洽性检查的结果（**第 3 ~ 4 帧**髋高突变）。

    :returns: 检查报告
    """
    return ConfidenceReport(
        issues=(
            ConfidenceIssue(
                code="hip_height_jump",
                severity="warning",
                message="第 4 帧的髋高跳了",
                frame_indices=(3, 4),
            ),
        )
    )


# ------------------------------------------------- ① 四类候选都产出


def test_the_four_kinds_of_candidates_are_produced() -> None:
    """**四类候选都产出**（方案 §5.5 第 ⑪ 步列的四类，一个不许少）。

    ⚠️ **如果只产出了三类**（例如漏了低置信度段），这条立刻变红。

    **若把某一类检测函数删掉**，这条立刻变红。
    """
    candidates = build_candidates(
        beat_grid=_beat_grid(),
        facings=(0.0, 0.0, math.pi / 2, math.pi / 2),
        roots=((0.0, 0.0), (0.0, 0.0), (0.0, 0.0), (1.2, 0.0)),
        confidence_report=_report(),
        frames=_frames(4),
        fps=FPS,
    )

    kinds = {item.kind for item in candidates.candidates}
    assert kinds == {
        CANDIDATE_EIGHT_COUNT,
        CANDIDATE_FACING_BLOCK,
        CANDIDATE_FORMATION_CHANGE,
        CANDIDATE_LOW_CONFIDENCE,
    }


# ------------------------------------------------- ② 候选 ≠ 权威值


def test_every_candidate_is_marked_as_an_unconfirmed_candidate() -> None:
    """**候选 ≠ 权威值**：每一条都带 `status = "candidate"` 且 `confirmed = False`。

    ⚠️ **为什么这条最要紧**：候选标注是「**机器给候选，人只确认**」的产物
    （方案 §10 风险表）→ 一旦候选被当成**已确认**的值写进包 → 人在毫不知情的情况下
    被机器的猜测代表 → **教学文案全错且不报错**。

    **若把 `confirmed` 默认改成 `True`**（或把 `status` 改成别的），这条立刻变红。
    """
    candidates = build_candidates(
        beat_grid=_beat_grid(),
        facings=(0.0, 0.0, math.pi / 2, math.pi / 2),
        roots=((0.0, 0.0), (0.0, 0.0), (0.0, 0.0), (1.2, 0.0)),
        confidence_report=_report(),
        frames=_frames(4),
        fps=FPS,
    )

    assert candidates.candidates
    for item in candidates.candidates:
        assert item.confirmed is False, f"{item.kind} 被标成了已确认 → 候选冒充权威值"
        payload = item.to_dict()
        assert payload["status"] == CANDIDATE_STATUS
        assert payload["confirmed"] is False

    job = candidates.to_job_dict()
    assert job["status"] == CANDIDATE_STATUS
    assert job["count"] == len(candidates.candidates)


def test_the_candidates_do_not_enter_the_material_package() -> None:
    """**候选不进素材包**（**契约零变化**）—— schema 里**没有**候选这个位置。

    ⚠️ **为什么**：素材包的 `annotations` 是 `additionalProperties: false` →
    要把候选写进包就得**改 schema + 递增 `schema_version`**（`AGENTS.md` §3.4 规则 1）
    → **本棒不做**；而且更根本的是：**候选是「待确认」的** → 写进包里
    = **把机器的猜测冒充成权威标注** → 候选落在**作业侧**。

    **若有人给 schema 加了 `annotations.candidates`**，这条立刻变红。
    """
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    annotations = schema["$defs"]["annotations"]
    assert "candidates" not in annotations["properties"]
    assert schema["$defs"]["v1"]["properties"]["schema_version"]["const"] == 1


# ------------------------------------------------- ③ 8 拍边界候选


def test_the_eight_count_candidates_sit_on_the_group_starts() -> None:
    """**8 拍边界候选** = 每个 8 拍组的**起点**（时间点来自**节拍网格**）。

    ⚠️ **期望值是手算的**：两组分别从 **0.0 s** 与 **2.0 s** 开始
    （30 fps → 区间宽度 = 1/30 s）。

    **若把「组起点」改成「组中点」或「组终点」**，这条立刻变红。
    """
    candidates = detect_eight_count_candidates(_beat_grid(), fps=FPS)

    assert len(candidates) == 2
    assert candidates[0].start == pytest.approx(0.0)
    assert candidates[0].end == pytest.approx(1.0 / FPS)
    assert candidates[1].start == pytest.approx(2.0)
    assert candidates[1].detail["index"] == 2
    assert candidates[1].detail["beat_start"] == 4
    assert candidates[1].detail["beat_end"] == 7


# ------------------------------------------------- ④ 朝向分段候选


def test_a_facing_block_candidate_appears_when_the_facing_sector_changes() -> None:
    """**朝向分段候选**：**8 点扇区**变了 → 那一帧是候选。

    ⚠️ **手算**：朝向 0 rad → 扇区 0（1 点）；朝向 +π/2（面朝 +X）→ 扇区 6（**7 点**）
    → 第 2 帧扇区变了 → 候选落在 **第 2 帧** = 2/30 s。

    ⚠️ **「朝向分段」≠「歌曲段落」**（AX1）→ 类别名是 `facing_block`，**不是** `section`。

    **若把判据改成「角度变化超过 10°」**，这条立刻变红。
    """
    candidates = detect_facing_block_candidates(
        (0.0, 0.0, math.pi / 2, math.pi / 2),
        fps=FPS,
    )

    assert len(candidates) == 1
    assert candidates[0].kind == CANDIDATE_FACING_BLOCK
    assert candidates[0].start == pytest.approx(2.0 / FPS)
    assert candidates[0].detail["from_sector"] == 0
    assert candidates[0].detail["to_sector"] == 6
    assert candidates[0].detail["from_label"] == "1点"
    assert candidates[0].detail["to_label"] == "7点"


def test_no_facing_block_candidate_appears_while_the_sector_stays_the_same() -> None:
    """**负控制**：扇区**没变** → **不许**产出朝向分段候选。

    ⚠️ 角度在 1 点扇区内摆了 ±20°（**没跨扇区**）→ **不是**朝向分段的边界
    → 教学要的是**离散方位**（R12）→ 扇区内的抖动不该切段。

    **若把判据改成「角度一变就切段」**，这条立刻变红。
    """
    candidates = detect_facing_block_candidates(
        (0.0, math.radians(20.0), math.radians(-20.0)),
        fps=FPS,
    )

    assert candidates == ()


def test_a_missing_facing_does_not_create_a_facing_block_candidate() -> None:
    """**负控制**：朝向**解算不出来**（`None`）的帧**不算**扇区变化。

    ⚠️ 「解算不出来」≠ 「朝向变了」→ 不许拿它切段。

    **若把 `None` 当成「扇区 0」**，这条立刻变红。
    """
    candidates = detect_facing_block_candidates(
        (0.0, None, None, math.pi / 2),
        fps=FPS,
    )

    assert len(candidates) == 1
    assert candidates[0].start == pytest.approx(3.0 / FPS)


# ------------------------------------------------- ⑤ 队形变化点候选


def test_the_formation_change_candidates_use_the_written_threshold() -> None:
    """**队形变化点候选**：与**上一个锚点**的水平距离 **≥ 阈值** → 该帧是候选。

    ⚠️ **手算**：阈值 = `FORMATION_SHIFT_THRESHOLD_M`（0.5 m）；
    走位 (0,0) → (0.1,0) → (0.6,0) → (1.2,0)：
    第 1 帧距锚点 0.1 m（< 0.5 → **不是**候选）、
    第 2 帧距锚点 0.6 m（≥ 0.5 → 候选，锚点挪到 (0.6, 0)）、
    第 3 帧距**新锚点** 0.6 m（≥ 0.5 → 又一个候选）。

    **若把阈值写成 0.05 m**，这条立刻变红。
    """
    candidates = detect_formation_change_candidates(
        ((0.0, 0.0), (0.1, 0.0), (0.6, 0.0), (1.2, 0.0)),
        fps=FPS,
    )

    assert len(candidates) == 2
    assert candidates[0].start == pytest.approx(2.0 / FPS)
    assert candidates[0].detail["shift_m"] == pytest.approx(0.6)
    assert candidates[1].start == pytest.approx(3.0 / FPS)
    assert candidates[1].detail["from"] == (0.6, 0.0)


def test_a_walk_that_stays_inside_the_threshold_yields_no_candidate() -> None:
    """**负控制**：走位**一直小于**阈值 → **不许**产出队形变化点。

    ⚠️ 「站姿微动」不是「队形变了」→ 噪声不该变成教学标记。

    **若把阈值写成 0.001 m**，这条立刻变红。
    """
    candidates = detect_formation_change_candidates(
        ((0.0, 0.0), (0.1, 0.0), (0.2, 0.0)),
        fps=FPS,
    )

    assert candidates == ()


# ------------------------------------------------- ⑥ 低置信度段候选


def test_the_low_confidence_candidates_merge_contiguous_frames() -> None:
    """**低置信度段候选**：连续帧**合并成一段**（不是一帧一条）。

    ⚠️ **手算**：自洽性检查报了第 3 ~ 4 帧 → 一段区间 **[3/30, 5/30)**；
    第 7 帧缺一个关节 → 另一段 **[7/30, 8/30)**。

    **若不合并**（一帧一条），这条立刻变红。
    """
    frames = list(_frames(8))
    frames[7] = _joint_frame(missing=("l_ankle",))

    candidates = detect_low_confidence_candidates(
        _report(),
        frames,
        fps=FPS,
    )

    issue_candidates = [item for item in candidates if item.reason == "confidence_issue"]
    joint_candidates = [item for item in candidates if item.reason == "low_joint_confidence"]
    assert len(issue_candidates) == 1
    assert issue_candidates[0].start == pytest.approx(3.0 / FPS)
    assert issue_candidates[0].end == pytest.approx(5.0 / FPS)
    assert len(joint_candidates) == 1
    assert joint_candidates[0].start == pytest.approx(7.0 / FPS)
    assert joint_candidates[0].end == pytest.approx(8.0 / FPS)


def test_a_frame_whose_joint_confidence_is_low_becomes_a_low_confidence_candidate() -> None:
    """**低置信度段候选**：关节**存在**但可信度**低** → 同样进候选。

    ⚠️ 「缺失」与「可信度低」是**两件事** → 两条判据都要在。

    **若把可信度判据删掉**，这条立刻变红。
    """
    frames = list(_frames(3))
    frames[1] = _joint_frame(low=("l_knee",))

    candidates = detect_low_confidence_candidates(ConfidenceReport(), frames, fps=FPS)

    assert len(candidates) == 1
    assert candidates[0].reason == "low_joint_confidence"
    assert candidates[0].start == pytest.approx(1.0 / FPS)


# ------------------------------------------------- ⑦ 确定性 / 全局帧基准 / 硬约束


def test_two_runs_produce_byte_identical_candidates() -> None:
    """**确定性**：同一输入跑两次 → **逐字节**相同（没有时钟、没有随机）。

    ⚠️ **为什么这条要紧**：候选集会被写进作业记录、还会驱动 UI →
    同一段素材**两次处理**给出**不同的候选** → 用户「怎么又变了」→ 信任崩塌。

    **若在候选生成里引入时间戳 / 随机数 / 无序集合遍历**，这条立刻变红。
    """
    kwargs = {
        "beat_grid": _beat_grid(),
        "facings": (0.0, 0.0, math.pi / 2, math.pi / 2, math.pi, math.pi),
        "roots": ((0.0, 0.0), (0.0, 0.0), (0.9, 0.0), (0.9, 0.0), (1.8, 0.0), (1.8, 0.0)),
        "confidence_report": _report(),
        "frames": _frames(6),
        "fps": FPS,
    }

    first = build_candidates(**kwargs).to_job_dict()
    second = build_candidates(**kwargs).to_job_dict()

    assert json.dumps(first, ensure_ascii=False, sort_keys=True) == json.dumps(
        second, ensure_ascii=False, sort_keys=True
    )


def test_the_candidate_times_use_the_global_frame_base() -> None:
    """**全局帧基准**：中途入场（`start_index > 0`）的成员 → 秒值**先加偏移**。

    ⚠️ **为什么**：包内登记的时间是**绝对秒**，由**全局帧号**换算
    （`AGENTS.md` §3.3）→ 拿段内局部下标当帧号 → 登记落在**错误的时间窗**
    → 读侧还原出的不是那几帧 → **假红 / 假绿，且不报错**。

    **若把 `start_index` 忽略掉**，这条立刻变红。
    """
    candidates = detect_facing_block_candidates(
        (0.0, 0.0, math.pi / 2),
        fps=FPS,
        start_index=50,
    )

    assert len(candidates) == 1
    assert candidates[0].start == pytest.approx(52.0 / FPS)
    assert candidates[0].detail["global_frame"] == 52


def test_a_zero_length_candidate_interval_is_refused() -> None:
    """**硬约束**：候选的区间**不许**为零长度（`start < end`）。

    ⚠️ 与「零长度覆盖区间不合法」**同口径**（共享层硬校验 ⑦）→
    候选自己**不许**造出那种区间。

    **若把 `Candidate.__post_init__` 的检查去掉**，这条立刻变红。
    """
    with pytest.raises(CandidateError):
        Candidate(kind=CANDIDATE_FACING_BLOCK, start=1.0, end=1.0, reason="facing_block_change")


def test_a_non_positive_frame_rate_is_refused() -> None:
    """**硬约束**：帧率必须是**正整数**（帧 → 秒的换算依赖它）。

    **若把帧率校验去掉**，这条立刻变红。
    """
    with pytest.raises(CandidateError):
        detect_eight_count_candidates(_beat_grid(), fps=0)


def test_the_candidates_module_reads_neither_the_clock_nor_randomness() -> None:
    """**确定性守卫（源码级 · AST 级）**：候选模块**不许**读时钟 / 随机数 / 环境。

    ⚠️ 「候选集可复现」这条性质**必须自己守着** —— 否则某天有人「顺手加个时间戳」
    → 两条确定性用例**照样绿**（它们只跑两遍）。

    ⚠️ **为什么必须是 AST 级**（第五十一轮 **AX5**）：原先这条只查**四个子串**
    （`import random` / `import time` / `from time import` / `import datetime`）
    → `from random import randint` / `from os import urandom` / `from uuid import uuid4`
    **全部绕过**（审计实测：变异**存活**）→ docstring 的承诺**不成立**。
    → 现在按 **AST** 扫 `import` / `from … import` 的**模块名根** → **任何形式**都拦住。

    ⚠️ **承诺范围（与实现一致）**：本守卫禁止的**模块名根** = `random` / `time` /
    `datetime` / `os` / `uuid` / `secrets` / `numpy`；
    **除此之外**的导入**不在这条守卫的范围内**（`math` / `collections` 等**允许**）。

    **若在 `candidates.py` 里 import 上列任一模块（任何写法）**，这条立刻变红。
    """
    offenders = _forbidden_import_roots(CANDIDATES_SOURCE.read_text(encoding="utf-8"))
    assert offenders == [], f"候选模块不许 import {offenders}（确定性）"


def test_the_ast_guard_catches_every_forbidden_import_form() -> None:
    """**确定性守卫的判据本身**必须真的拦得住（第五十二轮 **AY4**）。

    ⚠️ **为什么这条要紧**：原先那条用例**只**断言「**当前** candidates.py 没 import
    这些模块」→ 那是**恒真式自检**（当前文件当然干净）→ 有人把 forbidden 名单改小
    （重构 / 抄一份新名单）→ **全套仍全绿**（审计实测：变异存活）
    → 「候选集可复现」这条性质**无人守**。
    → 现在判据抽成 _forbidden_import_roots()（**可喂任意源码**）→ 用**合成源码**钉住。

    ⚠️ **判据分型**：**拒绝型**（这些写法必须被判成 offender）。

    **若把 forbidden 集合里的 random 删掉**，这条立刻变红。
    """
    cases = {
        "from random import randint" + chr(10): "random",
        "import time as t" + chr(10): "time",
        "from os import urandom" + chr(10): "os",
        "import datetime" + chr(10): "datetime",
        "import uuid" + chr(10): "uuid",
        "import secrets" + chr(10): "secrets",
        "import numpy" + chr(10): "numpy",
    }
    for source, expected in cases.items():
        offenders = _forbidden_import_roots(source)
        assert expected in offenders, f"判据没拦住 {source.strip()!r}：{offenders}"

    # 负控制：承诺范围**之外**的导入不许被误伤（否则守卫会被「宁可错杀」地关掉）。
    allowed = "import math" + chr(10) + "from collections import Counter" + chr(10)
    assert _forbidden_import_roots(allowed) == []


def test_the_candidate_set_can_be_filtered_by_kind() -> None:
    """**消费接口**：按类别取候选（保持排序）—— 标注台的候选抽屉按类别分组用。

    **若把 `by_kind` 改成「无序返回」**，这条立刻变红。
    """
    candidates = build_candidates(
        beat_grid=_beat_grid(),
        facings=(0.0, 0.0, math.pi / 2, math.pi / 2),
        roots=((0.0, 0.0), (0.0, 0.0), (0.0, 0.0), (1.2, 0.0)),
        confidence_report=_report(),
        frames=_frames(4),
        fps=FPS,
    )

    eight_counts = candidates.by_kind(CANDIDATE_EIGHT_COUNT)
    assert len(eight_counts) == 2
    assert [item.start for item in eight_counts] == sorted(item.start for item in eight_counts)
    assert candidates.by_kind("no_such_kind") == ()


# ------------------------------------------------- ⑧ 「朝向分段」≠「歌曲段落」（AX1）


def test_the_facing_block_candidate_is_never_a_song_section() -> None:
    """**「朝向分段」≠「歌曲段落」**（AX1）—— 候选类别不许与 `annotations.sections[]` 混淆。

    ⚠️ **为什么这条最要紧**：读侧**不校验** `sections`
    （`packages/material/src/core/read.ts` → 类型被标成 `unknown`）→
    一个「扇区变化」候选被人工当成「段落边界」确认 → **错的段落边界静默进包** →
    产品端在**错误的区间**上显示「副歌」标签，**没有任何一处会报错**。

    ⚠️ **判据分型**：这是**拒绝型**约束（不许出现某类别名），**不是**降级 / 许可型。

    **若把候选类别改回 `section`**（或叫 `song_section` / `chorus`），这条立刻变红。
    """
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    section_labels = set(schema["$defs"]["section"]["properties"]["label"]["enum"])

    candidates = build_candidates(
        beat_grid=_beat_grid(),
        facings=(0.0, 0.0, math.pi / 2, math.pi / 2),
        roots=((0.0, 0.0), (0.0, 0.0), (0.0, 0.0), (1.2, 0.0)),
        confidence_report=_report(),
        frames=_frames(4),
        fps=FPS,
    )

    kinds = {item.kind for item in candidates.candidates}
    assert CANDIDATE_FACING_BLOCK == "facing_block"
    assert "section" not in kinds, f"候选类别仍叫「section」→ 与歌曲段落混淆：{kinds}"
    assert not (kinds & section_labels), f"候选类别与歌曲段落标签撞名：{kinds & section_labels}"

    for item in candidates.candidates:
        payload = item.to_dict()
        assert "label" not in payload, "候选不许带歌曲段落标签"
        assert "sections" not in payload, "候选不许冒充 annotations.sections"


def test_the_spec_lists_the_same_candidate_kinds_as_the_implementation() -> None:
    """**规格与实现逐条一致**（AX1）—— 方案第 ⑪ 步写出的候选类别必须与实现**逐条相同**。

    ⚠️ **为什么这条要紧**：「两层各说各话、都不报错」正是 AX1 的根因
    （实现做的是「朝向分段」，规格写的是「段落」）→ 必须有一条**跨文档**的断言
    把两份清单**钉在一起**。

    **若在实现里改候选类别名**（而不改 `实施方案.md`），这条立刻变红。
    """
    lines = SPEC_PATH.read_text(encoding="utf-8").splitlines()
    index = next(
        (i for i, line in enumerate(lines) if line.strip().startswith("⑪ 候选标注")),
        None,
    )
    assert index is not None, "方案里找不到第 ⑪ 步（候选标注）"

    block: list[str] = []
    for line in lines[index:]:
        if line.strip() and not line.startswith("    "):
            break
        block.append(line)
    text = "\n".join(block)

    match = re.search(r"候选类别：([^；]+)", text)
    assert match is not None, "方案第 ⑪ 步没有写明候选类别"
    declared = {token.strip().strip("`") for token in match.group(1).split("/")}
    implemented = {
        CANDIDATE_EIGHT_COUNT,
        CANDIDATE_FACING_BLOCK,
        CANDIDATE_FORMATION_CHANGE,
        CANDIDATE_LOW_CONFIDENCE,
    }
    assert declared == implemented, f"方案与实现的候选类别不一致：{declared ^ implemented}"

    assert "朝向分段" in text, "方案第 ⑪ 步没有写「朝向分段」"
    assert any("歌曲段落" in line and "不产出候选" in line for line in block), (
        "方案第 ⑪ 步的**块内**没有登记「歌曲段落候选 v1 不产出」"
    )


def test_the_execution_plan_lists_the_same_candidate_kinds_as_the_implementation() -> None:
    """**执行计划与实现逐条一致**（`AGENTS.md` §11 规则 5）—— 计划里的候选类别必须**逐条相同**。

    ⚠️ **为什么这条要紧**：§11 规则 5 要求「引用红线 / 数据契约的文档**同批同步**」→
    计划 §5.3 ⑪ 是候选口径的**派生副本** → 两份副本一旦分叉，**都不报错**。

    **若在计划里删掉某个候选类别代号**（或改掉名字），这条立刻变红。
    """
    text = PLAN_PATH.read_text(encoding="utf-8")

    for kind in (
        CANDIDATE_EIGHT_COUNT,
        CANDIDATE_FACING_BLOCK,
        CANDIDATE_FORMATION_CHANGE,
        CANDIDATE_LOW_CONFIDENCE,
    ):
        assert kind in text, f"计划里没有候选类别 `{kind}`"

    assert "朝向分段" in text, "计划里没有「朝向分段」"
    assert "歌曲段落" in text, "计划里没有「歌曲段落」"


def test_the_candidates_module_itself_declares_that_song_sections_are_not_produced() -> None:
    """**代码这一方**也必须写明「歌曲段落 v1 不产出」（AX1 的**四方一致**）。

    ⚠️ **为什么这条要紧**：AX1 的根因是「**只有派生文档改了，唯一真相源没改**」→
    反过来也一样危险：只有真相源改了、**代码里的注释没改** → 下一个读代码的人
    照样会把「朝向分段」候选读成「段落候选」→ **各说各话、都不报错**。

    ⚠️ **判据分型**：**拒绝型**（不许丢掉那句口径）。

    **若把模块 docstring 里「歌曲段落 v1 不产出」那句删掉**，这条立刻变红。
    """
    docstring = ast.get_docstring(ast.parse(CANDIDATES_SOURCE.read_text(encoding="utf-8")))
    assert docstring is not None, "候选模块必须有模块级 docstring"

    assert "歌曲段落" in docstring, "候选模块的 docstring 必须提到「歌曲段落」"
    assert "不产出" in docstring, "候选模块的 docstring 必须写明「歌曲段落 v1 不产出」"
    assert CANDIDATE_FACING_BLOCK in docstring, (
        "候选模块的 docstring 必须写明「朝向分段」的类别代号"
    )


def test_the_execution_plan_never_calls_the_facing_block_candidate_a_song_section() -> None:
    """**计划 §10.1 的候选来源表**不许把「朝向分段」与「歌曲段落」混为一谈（AX1）。

    ⚠️ **为什么这条要紧**：计划 §10.1 是**候选抽屉**（阶段 ⑦）那张表的来源
    → 它写着「段落 = 动作能量分段」时，人就会把「朝向分段」候选当段落边界确认
    → **错的段落边界静默进包**（读侧不校验 sections）。

    ⚠️ **判据分型**：**拒绝型**（表格里不许有一行叫「段落」）。

    **若把 §10.1 的「朝向分段」那一行改回「段落」**，这条立刻变红。
    """
    lines = PLAN_PATH.read_text(encoding="utf-8").splitlines()
    index = next(
        (i for i, line in enumerate(lines) if line.strip().startswith("### 10.1 候选来源")),
        None,
    )
    assert index is not None, "计划里找不到 §10.1（候选来源）"

    table: list[str] = []
    for line in lines[index:]:
        if line.strip().startswith("### 10.2"):
            break
        table.append(line)

    bare_section_rows = [line for line in table if re.match(r"^\|\s*段落\s*\|", line)]
    assert bare_section_rows == [], (
        f"计划 §10.1 不许有一行叫「段落」（那是歌曲段落）：{bare_section_rows}"
    )

    assert any("朝向分段" in line for line in table), "计划 §10.1 必须有「朝向分段」这一行"
    assert any("歌曲段落" in line and "不产出" in line for line in table), (
        "计划 §10.1 必须登记「歌曲段落 v1 不产出候选」"
    )


def test_the_plan_and_the_spec_both_say_that_song_sections_are_not_produced() -> None:
    """**规格与计划**都必须写明「歌曲段落 v1 不产出候选」（AX1 的四方一致 · 后两方）。

    ⚠️ **为什么这条要紧**：AX1 的根因就是「两层各说各话」→ 必须有一条断言把
    **唯一真相源**与**执行计划**的这句话钉在一起（谁少写一句就变红）。

    ⚠️ **判据分型**：**拒绝型**（那句话不许缺席）。

    **若把计划或规格里「歌曲段落 v1 不产出候选」那句删掉**，这条立刻变红。
    """
    spec = SPEC_PATH.read_text(encoding="utf-8")
    plan = PLAN_PATH.read_text(encoding="utf-8")

    assert "歌曲段落" in spec and "不产出" in spec, "规格没有登记「歌曲段落 v1 不产出候选」"
    assert "歌曲段落" in plan and "不产出" in plan, "计划没有登记「歌曲段落 v1 不产出候选」"

    for text, name in ((spec, "规格"), (plan, "计划")):
        assert "朝向分段" in text, f"{name}里没有「朝向分段」"
        assert "facing_block" in text, f"{name}里没有候选类别代号 facing_block"


def test_the_eight_count_boundary_is_the_group_start_in_both_the_spec_and_the_plan() -> None:
    """**「8 拍边界」= 每个 8 拍组的起点** —— 规格与计划必须**逐条一致**（AX2）。

    ⚠️ **为什么这条要紧**：计划 §5.3 ⑪ 曾写「与动作能量突变处对齐，取折中」，
    而实现与同一份文档的别处只做「每个 8 拍组的起点」→ **同文档内各说各话**；
    且「动作能量突变」这条**尚无数据源**（管线里没有动作能量 / 幅度曲线）→
    照它实现的人会去要一个**根本不存在**的信号。

    ⚠️ **判据分型**：**拒绝型**（不许出现「没登记成 v1 不做」的动作能量突变表述）。

    **若把计划 §5.3 ⑪ 改回「与动作能量突变处对齐，取折中」**（而不写明 v1 不做），
    这条立刻变红。
    """
    spec_lines = SPEC_PATH.read_text(encoding="utf-8").splitlines()
    spec_index = next(
        (i for i, line in enumerate(spec_lines) if line.strip().startswith("⑪ 候选标注")),
        None,
    )
    assert spec_index is not None, "规格里找不到第 ⑪ 步（候选标注）"

    spec_block: list[str] = []
    for line in spec_lines[spec_index:]:
        if line.strip() and not line.startswith("    "):
            break
        spec_block.append(line)

    plan_lines = PLAN_PATH.read_text(encoding="utf-8").splitlines()
    plan_index = next(
        (
            i
            for i, line in enumerate(plan_lines)
            if line.strip().startswith("**⑪ 候选标注（candidates）**")
        ),
        None,
    )
    assert plan_index is not None, "计划里找不到 §5.3 ⑪（候选标注）"

    plan_block: list[str] = []
    for line in plan_lines[plan_index:]:
        if line.strip().startswith("**⑫ 组装（assemble）**"):
            break
        plan_block.append(line)

    for block, name in ((spec_block, "规格"), (plan_block, "计划")):
        text = "\n".join(block)
        assert "8 拍边界" in text, f"{name}里没有「8 拍边界」"
        assert "起点" in text, f"{name}里没有写「每个 8 拍组的起点」"
        for line in block:
            if "动作能量突变" not in line:
                continue
            hint = f"{name}提到了「动作能量突变」却没在**同一句**登记成 v1 不做"
            assert "v1 不做" in line or "留待 **T18-B3**" in line, f"{hint} → 悬空承诺：{line}"

    eight_count_rows = [line for line in plan_lines if line.strip().startswith("| 8 拍边界 |")]
    assert len(eight_count_rows) == 1, f"计划 §10.1 的「8 拍边界」行应恰好一行：{eight_count_rows}"
    assert "动作能量突变" not in eight_count_rows[0], (
        "计划 §10.1 的「8 拍边界」行不许承诺「动作能量突变」（v1 不做）"
    )


def test_the_plan_marks_the_landed_tasks_as_done() -> None:
    """**附录 B 的完成标记**必须与实际落地一致（第五十一轮 **AX6**）。

    ⚠️ **为什么这条要紧**：条目仍写「未落地」→ 读的人（或下一棒代理）**会以为
    **还没做** → **可能重复施工**；反过来写「已落地」而实际没做 = 更坏。

    ⚠️ **判据分型**：**拒绝型**（那两行的勾选框不许是「未勾选」）。

    **若把附录 B 的 `[x] T18-A` / `[x] T18-B1` 改回 `[ ]`**，这条立刻变红。
    """
    lines = PLAN_PATH.read_text(encoding="utf-8").splitlines()

    for task in ("T18-A", "T18-B1"):
        rows = [
            line
            for line in lines
            if line.startswith(f"[ ] {task} ") or line.startswith(f"[x] {task} ")
        ]
        assert len(rows) == 1, f"附录 B 的 {task} 条目应恰好一行：{rows}"
        assert rows[0].startswith("[x] "), f"附录 B 的 {task} 已落地 → 勾选框必须是 [x]：{rows[0]}"


def test_the_spec_summary_line_of_step_eleven_names_the_facing_block() -> None:
    """**规格第 ⑪ 步的摘要行**必须写「朝向分段」，不许写裸的「段落」（第五十二轮 **AY1**）。

    ⚠️ **为什么这条要紧**：AX1 的病灶原文正是**那一行**
    （「⑪ 候选标注  8 拍边界 / **段落** / 队形变化点 / 低置信度段」）
    → 而守门的那条断言只钉住了下面几行的「候选类别：」清单
    → **把摘要行改回「段落」不会红**（审计实测：变异存活）
    → 规格**自己内部**又出现两种说法 → 照摘要行实现的人会把类别叫回 section
    → **错的歌曲段落边界静默进包**（读侧**不校验** sections）。

    ⚠️ **判据分型**：**拒绝型**（摘要行里不许出现裸的「段落」）。

    **若把规格第 ⑪ 步的摘要行改回「8 拍边界 / 段落 / 队形变化点 / 低置信度段」**，
    这条立刻变红。
    """
    lines = SPEC_PATH.read_text(encoding="utf-8").splitlines()
    summary = next((line for line in lines if line.strip().startswith("⑪ 候选标注")), None)
    assert summary is not None, "方案里找不到第 ⑪ 步（候选标注）的摘要行"

    assert "朝向分段" in summary, f"第 ⑪ 步的摘要行必须写「朝向分段」：{summary.strip()}"
    without_facing_block = summary.replace("朝向分段", "")
    assert "段落" not in without_facing_block, (
        f"第 ⑪ 步的摘要行不许出现裸的「段落」（那是歌曲段落）：{summary.strip()}"
    )


def test_the_song_section_clause_is_anchored_in_the_spec_and_the_plan_step_eleven() -> None:
    """**「歌曲段落 v1 不产出候选」**必须**锚定在各自的第 ⑪ 步块内**
    （第五十二轮 **AY2** · 第五十三轮 **AZ3**）。

    ⚠️ **为什么这条要紧**：原先规格侧的断言是**扫全文**找一行同时含「歌曲段落」与
    「不产出候选」→ 而 §12 术语表里**还有**同样意思的一句 → **全文子串检查恒真**
    → 删掉第 ⑪ 步里那句**不会红**（审计实测：变异存活）
    → 唯一真相源不再声明「歌曲段落 v1 不产出」→ 照它实现的人会去要一个
    **根本不存在**的数据源（动作能量曲线）。
    → 现在**两侧都锚定到各自的 ⑪ 步**（规格 = 实施方案.md §5.5 第 ⑪ 步 ·
    计划 = §5.3 第 ⑪ 步）→ 两侧强度**对称**（原先计划侧锚定、规格侧恒真）。
    ⚠️ **两侧的「块」边界口径一致**：规格侧**到下一个步骤标记（⑫）为止**、
    计划侧**到下一个步骤标题（⑫ 组装）为止** —— **都不用缩进启发式**
    （缩进启发式会把下一**步**也吃进块里 → 那句挪到下一步**照样绿** · 第五十三轮 **AZ3**）。

    ⚠️ **判据分型**：**拒绝型**（那句话不许缺席）。

    **若删掉规格第 ⑪ 步里「歌曲段落 … v1 不产出候选」那句**
    （或计划 §5.3 ⑪ 里那句），这条立刻变红。
    """
    spec_lines = SPEC_PATH.read_text(encoding="utf-8").splitlines()
    spec_index = next(
        (i for i, line in enumerate(spec_lines) if line.strip().startswith("⑪ 候选标注")),
        None,
    )
    assert spec_index is not None, "规格里找不到第 ⑪ 步（候选标注）"

    spec_block: list[str] = []
    for line in spec_lines[spec_index:]:
        # ⚠️ **块边界 = 「到下一个步骤标记（⑫）为止」**（第五十三轮 **AZ3**）：
        #    原先用**缩进启发式** → §5.5 的每一步都是 4 空格缩进 → 「块」实际**含 ⑫ 步**
        #    → 把那句挪到 ⑫ 步里**照样绿**（审计实测存活）。
        #    → 现在**逐行判定**：遇到下一个步骤标记就停。
        if line.strip().startswith("⑫"):
            break
        spec_block.append(line)

    assert any("歌曲段落" in line and "不产出候选" in line for line in spec_block), (
        "规格第 ⑪ 步的**块内**必须写明「歌曲段落 … v1 不产出候选」"
    )

    plan_lines = PLAN_PATH.read_text(encoding="utf-8").splitlines()
    plan_index = next(
        (
            i
            for i, line in enumerate(plan_lines)
            if line.strip().startswith("**⑪ 候选标注（candidates）**")
        ),
        None,
    )
    assert plan_index is not None, "计划里找不到 §5.3 ⑪（候选标注）"

    plan_block: list[str] = []
    for line in plan_lines[plan_index:]:
        if line.strip().startswith("**⑫ 组装（assemble）**"):
            break
        plan_block.append(line)

    assert any("歌曲段落" in line and "不产出" in line for line in plan_block), (
        "计划 §5.3 ⑪ 的**块内**必须写明「歌曲段落 … v1 不产出候选」"
    )


# ------------------------------------------------- ⑨ 块内不许自相矛盾（第五十三轮 AZ4）

#: **「产出」前不许出现的限定词**（「不产出」/「无产出」/「未产出」= **没产出**）。
_NO_PRODUCTION_PREFIXES: tuple[str, ...] = ("不", "无", "未")


def _claims_production(line: str) -> bool:
    """这一行**是不是在说「歌曲段落候选会被产出」**。

    ⚠️ **口径**：只看「产出」二字**前面有没有否定词** ——
    「v1 **不产出**歌曲段落候选」= 没产出；「v1 **产出**歌曲段落候选」= 产出。
    「尚无产出」/「没有产出」同理（前面是「无」/「没有」）。

    :param line: 一行文本
    :returns: 是「声称会产出」时为 `True`
    """
    for index, character in enumerate(line):
        if character != "产":
            continue
        if line[index : index + 2] != "产出":
            continue
        prefix = line[max(0, index - 2) : index]
        if any(prefix.endswith(mark) for mark in _NO_PRODUCTION_PREFIXES):
            continue
        return True
    return False


def test_neither_side_may_claim_that_song_sections_are_produced() -> None:
    """**拒绝型**：⑪ 步的块内**不许**出现「产出歌曲段落候选」这种相反写法（两侧都查）。

    ⚠️ **为什么这条要紧**（第五十三轮 **AZ4**）：AY2 只钉住「**至少有一处**写了
    『v1 不产出』」→ 同一个块里**一句说「不产出」、一句说「产出」** → **不变红**
    → 正是本项目反复治理的「**几层各说各话、都不报错**」形态；
    照着「产出」那半句实现的人**会去要一个根本不存在的数据源**
    → **错的段落边界会静默进包**（读侧**不校验** `sections`）。

    ⚠️ **判据分型**：**拒绝型**（反例 = 把块内那处改成「v1 **产出**歌曲段落候选」）。
    """
    spec_lines = SPEC_PATH.read_text(encoding="utf-8").splitlines()
    spec_index = next(
        (i for i, line in enumerate(spec_lines) if line.strip().startswith("⑪ 候选标注")),
        None,
    )
    assert spec_index is not None, "规格里找不到第 ⑪ 步（候选标注）"

    spec_block: list[str] = []
    for line in spec_lines[spec_index:]:
        if line.strip().startswith("⑫"):
            break
        spec_block.append(line)

    plan_lines = PLAN_PATH.read_text(encoding="utf-8").splitlines()
    plan_index = next(
        (
            i
            for i, line in enumerate(plan_lines)
            if line.strip().startswith("**⑪ 候选标注（candidates）**")
        ),
        None,
    )
    assert plan_index is not None, "计划里找不到 §5.3 ⑪（候选标注）"

    plan_block: list[str] = []
    for line in plan_lines[plan_index:]:
        if line.strip().startswith("**⑫ 组装（assemble）**"):
            break
        plan_block.append(line)

    for block, name in ((spec_block, "规格"), (plan_block, "计划")):
        offenders = [
            line.strip() for line in block if "歌曲段落" in line and _claims_production(line)
        ]
        assert offenders == [], (
            f"{name}第 ⑪ 步的块内不许出现「产出歌曲段落候选」这种与不变量相反的写法：{offenders}"
        )


# ------------------------------------------------- ⑩ 任务指针不许指向已关闭的任务（第五十三轮 AZ1）

#: **前向指针**的标记词（「留待 X」/「落在 X」= **未来的工作**挂在这个号上）。
_FORWARD_MARKERS: tuple[str, ...] = ("留待", "落在")

#: **前向指针**的正则（**「已」字前缀不算** —— 「已落在 T18-B2」是**回述**，不是前向指针）。
_FORWARD_POINTER = re.compile(r"(?<!已)(?:留待|落在)\s*\**\s*(T\d+(?:-[A-Z0-9]+)*)")


def _appendix_b_tasks() -> dict[str, bool]:
    """附录 B 的任务清单 → 任务号 → 是否已完成。

    :returns: 任务号 → `[x]` 为真
    """
    lines = PLAN_PATH.read_text(encoding="utf-8").splitlines()
    start = next((i for i, line in enumerate(lines) if line.startswith("## 16. 附录 B")), None)
    assert start is not None, "计划里找不到附录 B（任务清单）"
    end = next((i for i, line in enumerate(lines) if line.startswith("## 17. 附录 C")), len(lines))
    tasks: dict[str, bool] = {}
    for line in lines[start:end]:
        match = re.match(r"^\[( |x)\]\s+(T\d+(?:-[A-Z0-9]+)*)\b", line)
        if match is not None:
            tasks[match.group(2)] = match.group(1) == "x"
    return tasks


def _live_pointer_sections() -> list[tuple[str, list[str]]]:
    """**活动段落**（规格与计划里「活的」那几段）—— 前向指针只在这里查。

    ⚠️ **为什么只查活动段落**：历史实施记录里写着「留待 T04 落地时照做」——
    那是**当时的**指针（记录历史），不是**现在的**待办 → 不该判红。
    → 查的是：规格 §5.5（管线十步）· 计划 §5.3（各步骤要点）· 计划附录 B（任务清单）。

    :returns: （段落名, 行列表）
    """
    spec_lines = SPEC_PATH.read_text(encoding="utf-8").splitlines()
    spec_start = next(
        (i for i, line in enumerate(spec_lines) if line.startswith("### 5.5 处理管线")), None
    )
    assert spec_start is not None, "规格里找不到 §5.5（处理管线）"
    spec_end = next(
        (i for i, line in enumerate(spec_lines) if line.startswith("### 5.6")), len(spec_lines)
    )

    plan_lines = PLAN_PATH.read_text(encoding="utf-8").splitlines()
    plan_start = next(
        (i for i, line in enumerate(plan_lines) if line.startswith("### 5.3 各步骤要点")), None
    )
    assert plan_start is not None, "计划里找不到 §5.3（各步骤要点）"
    plan_end = next(
        (i for i, line in enumerate(plan_lines) if line.startswith("### 5.4")), len(plan_lines)
    )
    app_start = next(
        (i for i, line in enumerate(plan_lines) if line.startswith("## 16. 附录 B")), None
    )
    assert app_start is not None, "计划里找不到附录 B（任务清单）"
    app_end = next(
        (i for i, line in enumerate(plan_lines) if line.startswith("## 17. 附录 C")),
        len(plan_lines),
    )

    return [
        ("规格 §5.5", spec_lines[spec_start:spec_end]),
        ("计划 §5.3", plan_lines[plan_start:plan_end]),
        ("计划 附录 B", plan_lines[app_start:app_end]),
    ]


def test_a_pending_pointer_never_points_at_a_finished_task() -> None:
    """**前向指针必须指向未完成的任务号**（第五十三轮 **AZ1**）。

    ⚠️ **为什么这条要紧**：T18-B2 已 `[x]`（层 1 已落地），而规格与计划里
    **7 处**「留待 T18-B2」的前向指针**指向一个已关闭的任务** →
    「**歌曲段落候选**」与「**8 拍边界与动作能量突变对齐**」这两条**规格级待办无处可挂**
    → 「**登记了 ≠ 会被做**」。

    ⚠️ **判据分型**：**拒绝型**（反例 = 把某一处指针改回 `T18-B2` → 变红）。
    """
    tasks = _appendix_b_tasks()
    offenders: list[str] = []
    for name, lines in _live_pointer_sections():
        for number, line in enumerate(lines, start=1):
            for match in _FORWARD_POINTER.finditer(line):
                target = match.group(1)
                assert target in tasks, f"{name}：指针指向了不存在的任务号 {target}"
                if tasks[target]:
                    offenders.append(f"{name} 第 {number} 行 → {target}（已完成）")
    assert offenders == [], f"前向指针指向了已完成的任务：{offenders}"


def test_the_finished_task_hands_its_remaining_work_to_an_unfinished_task() -> None:
    """**已完成的条目**不许把「本棒未做」挂在**另一个已完成**的任务号上（**AZ1**）。

    ⚠️ **判据分型**：**拒绝型**（反例 = 把 T18-B3 标成 `[x]` 而 T18-B2 仍指向它 → 变红）。
    """
    tasks = _appendix_b_tasks()
    lines = PLAN_PATH.read_text(encoding="utf-8").splitlines()
    start = next((i for i, line in enumerate(lines) if line.startswith("## 16. 附录 B")), None)
    assert start is not None
    end = next((i for i, line in enumerate(lines) if line.startswith("## 17. 附录 C")), len(lines))

    current: str | None = None
    body: list[str] = []
    entries: list[tuple[str, list[str]]] = []
    for line in lines[start:end]:
        match = re.match(r"^\[( |x)\]\s+(T\d+(?:-[A-Z0-9]+)*)\b", line)
        if match is not None:
            if current is not None:
                entries.append((current, body))
            current = match.group(2)
            body = [line]
            continue
        if current is not None:
            body.append(line)
    if current is not None:
        entries.append((current, body))

    for task_id, entry_body in entries:
        if not tasks.get(task_id, False):
            continue
        for line in entry_body:
            for match in _FORWARD_POINTER.finditer(line):
                target = match.group(1)
                if target == task_id:
                    continue
                assert not tasks.get(target, False), (
                    f"已完成的任务 {task_id} 把待办指向了**已完成**的 {target} → "
                    "「登记了 ≠ 会被做」（第五十三轮 AZ1）"
                )
