"""组包（阶段 ② · T18-A · `pipeline/assemble.py`）。

把 T13 ~ T17 的管线产物**组装成一个合法的素材包**（`package.json` + 每条轨一个 `.bin`），
产物落在 `workspace/materials/<material_id>/`（**不进版本库**）。

对应方案 §3.2（素材包格式）、§3.3（帧布局 / 轨长）、§5.5（管线十步）与 `AGENTS.md` §3.1 ~ §3.5。

**职责边界（不与 T13 ~ T17 / T18-B 重叠）**：

* **本模块负责**：**包内字段的落盘口径**（哪些字段写进哪一块）· **二进制的字节布局**
  （full 轨 `bin_f32_v1` / root 轨 `bin_root_f32_v1`）· **轨长校验**（写入前）
  · **走位口径的逐帧核对**（`formation.assert_root_projection`）·
  **契约校验**（写完用生成的 Pydantic 模型验一遍）· **确定性**（同一输入 → 逐字节相同）；
* **本模块不负责**：**候选标注生成**（`candidates.py`，属 T18-B）· **镜像守门 ②**
  （门禁 ⑫，属 T18-B）· **§5.5.1 ① ~ ⑧ 的端到端断言**（属 T18-B）· 节拍网格的**检测**
  （T12）· 姿态（**T13**）· 归一化 / 接地 / 世界化（**T14**）· 朝向（**T15**）·
  走位（**T16**）· 舞台整帧旋转（**T17**）。

**十条硬口径**（逐条都有**真能触发它的反例**，见 `tests/test_assemble.py`）：

1. **产物结构**：素材包目录 = `workspace/materials/<material_id>/`，内含 `package.json`
   + 每条轨一个 `.bin`（**ASCII 文件名**）；**凭证实体**在同目录的 `license/` 下
   （**不进包**、**不进 CDN**）→ 包内**只记相对路径**（`source.license_evidence`）。
2. **必填字段齐**（`AGENTS.md` §3.5）：`schema_version` · `id` · `song.version_type` ·
   `source.url` / `kind` / `license` · `beats` · `choreo.tracks` / `fps` / `frame_count` ·
   `choreo.tracks[].skeleton`（`kind == "full"` 才有）。
3. **`stage_rotation` 写进包**（**可选**，弧度，默认 0）—— 它是**溯源数据**，
   **不是渲染参数**（R8）：包内坐标**即舞台坐标** → 渲染器**不读**这个字段。
4. **`choreo.members[]` 才有 name / role**，track **只带 `member_id`**。
5. **`annotations.facing_overrides[]`** 正好四字段（`member_id` / `start`（秒）/
   `end`（秒，**开**）/ `reason`）—— 来自 T15 的消歧登记（**绝对秒**、**全局帧基准**）。
6. **`grid.cues` 写进 `annotations.cues`**（`type = "cue"`、`note = "半拍"`）——
   **不在 `beats` 块里**（那一块 `additionalProperties: false`，塞不进去；
   漏掉 → 半拍信息**静默丢失**且不报错；审计 AO4）。
7. **二进制布局**：full 轨 `bin_f32_v1` · `xyz_conf_facing` · **stride = 19×3 + 19 + 1 = 77**；
   root 轨 `bin_root_f32_v1` · `xz_facing` · **stride = 3**（x, z, facing）· **无 `skeleton`**。
   ⚠️ **关节顺序来自 `pipeline.joints.JOINT_NAMES`**（**不许**手抄、**不许**调整顺序：
   照错误顺序「更正」会制造**真的二进制错位**且**不报错**；审计 AE5）。
8. **轨长校验**：轨长 = `choreo.frame_count − tracks[].start_index`，且**必须等于**
   `.bin` 的实际帧数（不一致 = 数据损坏 → **报错**，不补帧、不兜底）。
9. **走位口径**：root **恒为世界坐标**（米）→ 组包时**逐帧核对**「世界帧的 `hips` 水平投影
   == root」（`formation.assert_root_projection`）→ **前提不成立就报错**，
   不许把「root ≠ 髋部投影」的数据悄悄装进包里（第四十九轮 **AV1**）。
10. **确定性 + 许可红线**：同一输入 → **逐字节**相同（不许随机数 / 时间戳 /
    `datetime.now()`）；产物里**不得**有音频、原始视频、真人画面（R7 / `AGENTS.md` §5）。

**依赖**：`pipeline.beats`（节拍网格 · **唯一的豁免**：组包必须读它写进包）·
`pipeline.formation`（root 轨常量 / 走位断言）· `pipeline.joints`（19 关节的**规范顺序**
与角色 / 父子关系）· `pipeline.store`（工作区布局）· `pipeline.generated`
（**契约校验**：生成的 Pydantic 模型）。
"""

from __future__ import annotations

import hashlib
import json
import math
import re
import struct
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Final, Literal

from pydantic import ValidationError

from pipeline.beats import BeatGrid
from pipeline.formation import (
    ROOT_TRACK_FORMAT,
    ROOT_TRACK_LAYOUT,
    ROOT_TRACK_STRIDE,
    FormationError,
    RootSample,
    assert_root_projection,
)
from pipeline.generated.material_models import Material
from pipeline.joints import JOINT_NAMES, JOINT_PARENTS, JOINT_ROLES
from pipeline.store import Workspace, atomic_write_bytes, material_dir, validate_material_id

__all__ = [
    "FULL_FORMAT",
    "FULL_LAYOUT",
    "FULL_STRIDE",
    "ROOT_FORMAT",
    "ROOT_LAYOUT",
    "ROOT_STRIDE",
    "SCHEMA_VERSION",
    "AssembleError",
    "AssembleResult",
    "FullFrame",
    "MemberSpec",
    "PackageSpec",
    "RollbackReport",
    "assemble_package",
    "assert_material_artifacts",
    "build_package_json",
    "material_dir_digests",
    "material_dir_files",
    "pack_full_track",
    "pack_root_track",
    "rollback_assembly",
    "rollback_assembly_report",
    "skeleton_spec",
    "validate_package",
]

#: 素材包的格式版本（**唯一真相源 = `schema/material.schema.json`** 的 `v1` 骨架）。
#:
#: ⚠️ **任何格式变更都要递增它**（`AGENTS.md` §3.4 规则 1 / 规则 2）→ 本棒**未改格式**
#: → 仍为 **1**（单测逐条核对 schema 的 `const`）。
SCHEMA_VERSION: Final[int] = 1

#: full 轨的二进制格式（**schema 已定**，不许改）。
FULL_FORMAT: Final[str] = "bin_f32_v1"

#: full 轨的帧内布局（**schema 已定**，不许改）：19×(x,y,z) + 19×conf + 1×facing。
FULL_LAYOUT: Final[str] = "xyz_conf_facing"

#: 关节数（**19**，R5）—— 与 `JOINT_NAMES` 同源。
JOINT_COUNT: Final[int] = len(JOINT_NAMES)

#: full 轨的 **stride**（= 19×3 + 19 + 1 = 77）。
#:
#: ⚠️ **不许**把它与 root 轨的 stride（3）混用：full 轨的 facing 在**第 77** 个 float，
#: root 轨的在**第 3** 个 → 用错 = 读侧**整段错位**且**不报错**。
FULL_STRIDE: Final[int] = JOINT_COUNT * 3 + JOINT_COUNT + 1

#: root 轨的二进制格式 / 布局 / stride —— **复用 `pipeline.formation`**（**单一真相源**）。
ROOT_FORMAT: Final[str] = ROOT_TRACK_FORMAT
ROOT_LAYOUT: Final[str] = ROOT_TRACK_LAYOUT
ROOT_STRIDE: Final[int] = ROOT_TRACK_STRIDE

#: 包内运动数据的**子目录**（与 `实施方案.md` §3.2 的示例一致）。
MOTION_DIR_NAME: Final[str] = "motion"

#: 包内 manifest 的文件名。
PACKAGE_FILE_NAME: Final[str] = "package.json"

#: 成员 id → `.bin` 文件名的**允许字符**（**ASCII**，且能安全地当文件名）。
#:
#: ⚠️ schema 的 `relative_path` 只允许 `[A-Za-z0-9._/-]` → 成员 id 一旦带别的字符，
#: 包内路径就**校验不过** → 在组包期就**报错**，而不是产出一个非法包。
MEMBER_ID_PATTERN: Final[re.Pattern[str]] = re.compile(r"\A[A-Za-z0-9_-]+\Z")

#: 包内 `choreo.fps` 的合法范围（与 schema 一致）。
_FPS_MIN: Final[int] = 1
_FPS_MAX: Final[int] = 240


class AssembleError(RuntimeError):
    """组包的输入**不满足硬约束**（**明确报错**，不静默降级）。"""


@dataclass(frozen=True, slots=True)
class FullFrame:
    """full 轨的**一帧**（**世界坐标**）。

    ⚠️ **坐标是世界坐标**（米，**已经乘过 `scale`**）—— 与 `AGENTS.md` §3.1 一致。

    :param joints: 19 个关节的世界坐标（顺序 = `JOINT_NAMES`）；`None` = 该关节**缺失**
    :param confidences: 19 个关节的置信度（0 ~ 1）；`None` = **缺失**
    :param facing: 该帧的朝向（**弧度**）；`None` = **无法解算**
    """

    joints: tuple[tuple[float, float, float] | None, ...]
    confidences: tuple[float | None, ...]
    facing: float | None


@dataclass(frozen=True, slots=True)
class MemberSpec:
    """**一个成员**的组包输入。

    ⚠️ **`roots` 对两种 kind 都有**：full 成员的**走位**同样要带 ——
    组包时**逐帧核对**「世界帧的 hips 水平投影 == 走位」（`assert_root_projection`）。

    :param member_id: 成员 id（**ASCII**，且能安全地当文件名）
    :param kind: `full`（19 关节全身）/ `root`（只存走位与朝向）
    :param start_index: 该轨在**全局帧序列**中的起始帧（`tracks[].start_index`）
    :param roots: 逐帧的走位（**世界坐标**，米）+ 朝向（**弧度**；`None` = 无法解算）
    :param frames: 逐帧的**世界坐标**关节（`kind == "full"` 才有）
    :param name: 成员显示名（**只在这里**，track 不带）
    :param role: 成员角色（**只在这里**，track 不带）
    """

    member_id: str
    kind: Literal["full", "root"]
    start_index: int
    roots: tuple[RootSample, ...]
    frames: tuple[FullFrame, ...] = ()
    name: str | None = None
    role: str | None = None


@dataclass(frozen=True, slots=True)
class PackageSpec:
    """**整个素材包**的组包输入。

    :param material_id: 素材 id（格式 `song_slug__version_type__editNN`）
    :param song: `song` 块（**必填** `version_type`）
    :param source: `source` 块（**必填** `url` / `kind` / `license`）
    :param beats_grid: 节拍网格（**唯一**的 `beats` 块来源 · **半拍提示点的唯一来源**）
    :param fps: 全包帧率（**整数**）
    :param frame_count: 总帧数（**必填** · 轨长校验的参照长度）
    :param members: 成员列表（**顺序即成员序号**）
    :param stage_rotation: 镜头相对舞台前方的方位角（**弧度**）；`None` = 不写这个字段
    :param facing_overrides: 朝向覆盖登记（**绝对秒** · **全局帧基准**）
    :param sections: 段落标注
    :param point_part: 招牌动作区间
    :param formation_events: 队形变化点
    """

    material_id: str
    song: Mapping[str, object]
    source: Mapping[str, object]
    beats_grid: BeatGrid
    fps: int
    frame_count: int
    members: tuple[MemberSpec, ...]
    stage_rotation: float | None = None
    facing_overrides: tuple[Mapping[str, object], ...] = ()
    sections: tuple[Mapping[str, object], ...] = ()
    point_part: Mapping[str, object] | None = None
    formation_events: tuple[Mapping[str, object], ...] = ()


@dataclass(frozen=True, slots=True)
class AssembleResult:
    """组包的结果。

    :param material_dir: 素材包目录
    :param package_path: `package.json` 的路径
    :param track_paths: 各条轨的 `.bin` 路径（顺序 = `spec.members` 的顺序）
    :param warnings: 降级 / 告警记录（**不许**静默）
    """

    material_dir: Path
    package_path: Path
    track_paths: tuple[Path, ...]
    warnings: tuple[str, ...] = ()
    #: **回滚账本**（本次动过的每个文件 + 它**替换前**的字节）。
    #:
    #: ⚠️ **为什么把它交出去**（审计 **BW4** · **P3**）：组包与「状态位推进」是**两件事**
    #:   → 状态位推进要用**条件更新**（CAS）→ CAS 失败 = 状态**已被别人改过**
    #:   → 此时**必须回滚本次写过的文件**（否则目录里留下「新 .bin + 旧 package.json」
    #:   → 按 §3.3 的**轨长校验**这条素材**读不出来**）。
    #: → **复用这里的回滚机制**（`rollback_assembly`）→ **不另写一份**。
    touched: tuple[tuple[Path, bytes | None], ...] = ()
    #: **组包前**素材目录里已有的文件（相对路径 · 排序）。
    #:
    #: ⚠️ **为什么需要**（审计 **BX3 · P2**）：回滚之后要能**逐文件核对**
    #:   「目录 == 失败前的状态」→ 没有这份基线就**只能靠嘴说**。
    pre_existing_files: tuple[str, ...] = ()
    #: **组包前**素材目录里已有的文件 + **它们的内容摘要**（相对路径 → sha256）。
    #:
    #: ⚠️ **为什么要有这一份**（审计 **BY3 · P3**）：只比**文件集合**的话，
    #:   「失败前就存在、但被覆盖成新内容」的文件**既不残留也不丢失**
    #:   → 报告自认 `is_clean` → worker 正文照写「已逐文件核对 = 失败前的状态」
    #:   → **那句话是假的**（目录内容已经变了）。
    #:   → 有了**内容基线**，报告才能**逐文件比对内容**并**点名**不一致的那个文件。
    #:
    #: ⚠️ **与 `pre_existing_files` 同源**（同一次目录扫描）→ 两者覆盖**同一批路径**；
    #:   路径集合 = 「哪些文件在」，内容摘要 = 「它们当时是什么内容」。
    pre_existing_digests: tuple[tuple[str, str], ...] = ()


def skeleton_spec() -> dict[str, object]:
    """full 轨的 `skeleton` 块（**关节元信息**）。

    ⚠️ **关节顺序来自 `JOINT_NAMES`**（`pipeline.joints` 的**规范 19 名顺序**）——
    **不许**手抄、**不许**调整顺序（顺序即二进制里的下标顺序；照错误顺序「更正」
    会制造**真的二进制错位**且**不报错**；审计 AE5）。
    ⚠️ **角色 / 父子关系来自 `JOINT_ROLES` / `JOINT_PARENTS`**（**单一真相源**）——
    **不许**在别处再抄一份（漏一个关节就是**非法包**：schema 要求 19 个齐全）。

    :returns: `skeleton` 字典（字段名照 schema）
    """
    return {
        "format": FULL_FORMAT,
        "layout": FULL_LAYOUT,
        "joint_names": list(JOINT_NAMES),
        "joint_roles": dict(JOINT_ROLES),
        "joint_parents": dict(JOINT_PARENTS),
    }


def pack_full_track(frames: Sequence[FullFrame]) -> bytes:
    """把逐帧的 full 轨数据打包成 `bin_f32_v1` 的字节流。

    ```text
    每帧 = 19×(x, y, z) + 19×conf + 1×facing      （stride = 77 floats）
    ```

    ⚠️ **字节序 = 小端**（`struct` 的 `<f`）—— 共享层用 `Float32Array` 读同一块内存。
    ⚠️ **缺失关节 → 坐标写 0.0、置信度写 0.0**（格式里**没有**缺失标记位；
    `conf = 0` 即「不可信 / 缺失」的标记）→ **如实登记**在 `AssembleResult.warnings`。
    ⚠️ **朝向缺失 → 写 0.0**（同上，格式没有缺失标记位）。

    :param frames: 逐帧的数据（顺序 = 帧序）
    :returns: 字节流（长度 = 帧数 × 77 × 4）
    :raises AssembleError: 关节数 / 置信度数不对 / 坐标里有非有限数时
    """
    values: list[float] = []
    for index, frame in enumerate(frames):
        if len(frame.joints) != JOINT_COUNT:
            raise AssembleError(
                f"第 {index} 帧的关节数必须是 {JOINT_COUNT}，收到 {len(frame.joints)}"
            )
        if len(frame.confidences) != JOINT_COUNT:
            raise AssembleError(
                f"第 {index} 帧的置信度数必须是 {JOINT_COUNT}，收到 {len(frame.confidences)}"
            )
        for joint in frame.joints:
            if joint is None:
                values.extend((0.0, 0.0, 0.0))
                continue
            values.extend((_finite(joint[0]), _finite(joint[1]), _finite(joint[2])))
        for confidence in frame.confidences:
            values.append(0.0 if confidence is None else _finite(confidence))
        values.append(0.0 if frame.facing is None else _finite(frame.facing))
    return struct.pack(f"<{len(values)}f", *values)


def pack_root_track(roots: Sequence[RootSample]) -> bytes:
    """把逐帧的 root 轨数据打包成 `bin_root_f32_v1` 的字节流。

    ```text
    每帧 = (x, z, facing)      （stride = 3 floats）
    ```

    ⚠️ **facing 在第 3 个**（stride 3）—— **不是** full 轨的第 77 个。
    ⚠️ **朝向缺失 → 写 0.0**（格式没有缺失标记位）。

    :param roots: 逐帧的走位与朝向（顺序 = 帧序）
    :returns: 字节流（长度 = 帧数 × 3 × 4）
    :raises AssembleError: 坐标里有非有限数时
    """
    values: list[float] = []
    for sample in roots:
        values.append(_finite(sample.x))
        values.append(_finite(sample.z))
        values.append(0.0 if sample.facing is None else _finite(sample.facing))
    return struct.pack(f"<{len(values)}f", *values)


def build_package_json(spec: PackageSpec) -> dict[str, object]:
    """组装 `package.json` 的内容（**不落盘**）。

    ⚠️ **字段名照 schema**（`schema/material.schema.json` 是**唯一真相源**）。
    ⚠️ **`beats` 块来自 `BeatGrid.to_package_dict()`**（**不含**漂移标记 / 断点 / 降级提醒），
    **半拍提示点来自 `BeatGrid.to_annotations_cues()`** → 写进 **`annotations.cues`**
    （**不在 `beats` 块里** —— 那一块 `additionalProperties: false`，塞不进去）。

    :param spec: 组包输入
    :returns: 包字典
    :raises AssembleError: 字段缺失 / 类型不对 / 轨长与 `frame_count` 不符 /
        走位与髋部投影不一致时
    """
    _validate_spec(spec)

    tracks: list[dict[str, object]] = []
    members: list[dict[str, object]] = []
    for member in spec.members:
        data_path = _track_data_path(member)
        if member.kind == "full":
            track: dict[str, object] = {
                "member_id": member.member_id,
                "kind": "full",
                "skeleton": skeleton_spec(),
                "data": data_path,
                "start_index": member.start_index,
            }
        else:
            track = {
                "member_id": member.member_id,
                "kind": "root",
                "root_format": ROOT_FORMAT,
                "root_layout": ROOT_LAYOUT,
                "data": data_path,
                "start_index": member.start_index,
            }
        tracks.append(track)
        entry: dict[str, object] = {"member_id": member.member_id}
        if member.name is not None:
            entry["name"] = member.name
        if member.role is not None:
            entry["role"] = member.role
        members.append(entry)

    package: dict[str, object] = {
        "schema_version": SCHEMA_VERSION,
        "id": spec.material_id,
    }
    if spec.stage_rotation is not None:
        package["stage_rotation"] = _finite(spec.stage_rotation)
    package["song"] = dict(spec.song)
    package["source"] = dict(spec.source)
    package["beats"] = spec.beats_grid.to_package_dict()
    choreo: dict[str, object] = {
        "fps": spec.fps,
        "frame_count": spec.frame_count,
        "tracks": tracks,
    }
    if members:
        choreo["members"] = members
    if spec.formation_events:
        choreo["formation_events"] = [dict(item) for item in spec.formation_events]
    package["choreo"] = choreo

    annotations: dict[str, object] = {}
    if spec.sections:
        annotations["sections"] = [dict(item) for item in spec.sections]
    if spec.point_part is not None:
        annotations["point_part"] = dict(spec.point_part)
    cues = spec.beats_grid.to_annotations_cues()
    if cues:
        annotations["cues"] = cues
    if spec.facing_overrides:
        annotations["facing_overrides"] = [dict(item) for item in spec.facing_overrides]
    if annotations:
        package["annotations"] = annotations

    return package


def validate_package(package: Mapping[str, object]) -> None:
    """用**仓内生成的 Pydantic 模型**校验一个包（**与 schema 同源**）。

    ⚠️ **为什么用生成物而不是手搓正则**：生成物由 `scripts/generate-models.py`
    从 `schema/material.schema.json` 生成 → **schema 一改，生成物跟着改**
    → 「组出来的包合不合法」只有一个真相源。
    ⚠️ **契约零变化**：本棒**没有**改 schema → 生成物**未重生成**、`schema_version` 仍为 1。

    :param package: 包字典
    :raises AssembleError: 不满足契约时
    """
    try:
        Material.model_validate(dict(package))
    except ValidationError as exc:
        raise AssembleError(f"组出来的包不满足 schema 契约：{exc}") from exc


def assemble_package(spec: PackageSpec, *, workspace: Workspace) -> AssembleResult:
    """把管线产物**组装成素材包**并落盘。

    ⚠️ **确定性**：同一输入 → **逐字节**相同（JSON 的键序固定、`\n` 行尾、
    二进制是定长 float32）→ **不许**写时间戳 / `datetime.now()` / 随机数。
    ⚠️ **产物目录** = `workspace/materials/<material_id>/`（**不进版本库**）。
    ⚠️ **顺序**：**先校验 → 再写二进制 → 最后写 manifest** → 校验不过时**不留下半成品**。
    ⚠️ **写盘失败 → 回滚**（审计 **BU1 · P3**）：**原子写只保证「单个文件」原子**，
    不保证「多文件事务」→ 写 `package.json` 失败时若不回滚，目录里会留下
    「**新一版的 `.bin` + 上一版的 `package.json`**」→ 按 §3.3 的**轨长校验**
    这条素材**读不出来**（一条本来可用的素材变成废品，且**重跑才恢复**）
    → 现在失败时**逐个恢复本次写过的文件** → 目录要么是**旧状态**、要么**完全干净**。

    :param spec: 组包输入
    :param workspace: 工作区（`workspace/` 的布局入口）
    :returns: 组包结果（含告警）
    :raises AssembleError: 输入不合法 / 轨长不符 / 走位口径不成立 / 契约校验不过时
    """
    package = build_package_json(spec)
    validate_package(package)

    material_dir = workspace.ensure_material(spec.material_id)
    motion_dir = material_dir / MOTION_DIR_NAME
    motion_dir.mkdir(parents=True, exist_ok=True)

    warnings: list[str] = []
    track_paths: list[Path] = []
    expected_names: set[str] = set()
    # ⚠️ **组包前**目录里已有的文件（**回滚后要逐文件核对** · 审计 **BX3 · P2**）。
    pre_existing_files: tuple[str, ...] = material_dir_files(material_dir)
    # ⚠️ **内容基线**（审计 **BY3 · P3**）：路径集合**看不出**「被覆盖成新内容」的文件
    #   → 回滚报告要能**逐文件比对内容** → 组包前先把**内容摘要**记下来。
    pre_existing_digests: tuple[tuple[str, str], ...] = material_dir_digests(material_dir)
    # ⚠️ **回滚账本**（审计 **BU1 · P3**）：本次**动过**的每个文件 + 它**替换前**的字节
    # → 写盘失败时**逐个恢复** → 目录要么是**旧状态**、要么**完全干净**
    # → **绝不**留下「新 `.bin` + 旧 `package.json`」的混合目录
    # （那种目录按 §3.3 的轨长校验**读不出来** → 一条本来可用的素材变成废品）。
    touched: list[tuple[Path, bytes | None]] = []
    try:
        for member in spec.members:
            data_path = _track_data_path(member)
            expected_names.add(data_path.rsplit("/", 1)[-1])
            target = material_dir / data_path
            if member.kind == "full":
                payload = pack_full_track(member.frames)
                warnings.extend(_full_track_warnings(member))
            else:
                payload = pack_root_track(member.roots)
                warnings.extend(_root_track_warnings(member))
            previous = target.read_bytes() if target.is_file() else None
            _write_bytes(target, payload, tmp_dir=workspace.tmp_root)
            touched.append((target, previous))
            actual = target.stat().st_size
            if actual != len(payload):
                raise AssembleError(
                    f"{data_path} 写完后的字节数是 {actual}，"
                    f"与打包结果 {len(payload)} 不符 → 数据损坏"
                )
            track_paths.append(target)

        # 产物目录里**不许**留下上一次的陈旧二进制（否则「逐字节相同」只对包内文件成立，
        # 目录内容会随重跑次数变化）→ 只清理 motion/ 直属的、这次不产生的 .bin。
        for stale in sorted(motion_dir.glob("*.bin")):
            if stale.name not in expected_names:
                previous = stale.read_bytes()
                stale.unlink()
                touched.append((stale, previous))

        package_path = material_dir / PACKAGE_FILE_NAME
        # ⚠️ **`package.json` 也进回滚账本**（审计 **BX3 · P2**）：
        #   此前账本里**只有 `.bin`** → CAS 失败时回滚把 `.bin` 还原了、
        #   **却把新写的 `package.json` 留在原地** → 目录变成「旧 .bin + 新 manifest」
        #   → 按 §3.3 的**轨长校验**这条素材**读不出来**（一条本来可用的素材变成废品），
        #   而回滚**自认「干净」**（返回空问题列表）→ **不报错**。
        previous_package = package_path.read_bytes() if package_path.is_file() else None
        _write_bytes(package_path, package_bytes(package), tmp_dir=workspace.tmp_root)
        touched.append((package_path, previous_package))
    except BaseException as exc:
        # ⚠️ **回滚**（审计 **BU1 · P3**）：失败 → **把本次动过的文件恢复回去**
        # → 目录回到**旧状态**（之前没有组过包 → 就是**完全干净**）。
        problems = _rollback_written(touched, tmp_dir=workspace.tmp_root)
        note = (
            "组包写盘失败 → **已回滚本次写过的文件**"
            "（目录回到失败前的状态：新旧混合的不一致目录**不会**留下 · 审计 BU1）"
        )
        if problems:
            note += f"；⚠️ **回滚不完整** → {problems}（需要人工核对）"
        exc.add_note(note)
        raise
    return AssembleResult(
        material_dir=material_dir,
        package_path=package_path,
        track_paths=tuple(track_paths),
        warnings=tuple(warnings),
        touched=tuple(touched),
        pre_existing_files=pre_existing_files,
        pre_existing_digests=pre_existing_digests,
    )


def assert_material_artifacts(workspace: Workspace, material_id: str) -> None:
    """断言这条素材的**组包产物在位且包本身合法**（**写入侧保证** · 审计 **BM1 / BM7 / BM8**）。

    ⚠️ **为什么落在写入侧**：读侧（共享层）**禁止 IO**（`AGENTS.md` §4）
    → 读包路径**只校验「是包内相对路径」**、**不校验文件在不在**
    → 包里声明了不存在的 `derived.*` → 播放端取分享物料时 **404 且不报错**
    → 所以**写入侧必须保证**：① `package.json` 在；② 它声明的 `derived.*` 都真的落盘。

    ⚠️ **它也是「发布前置」的全部**（审计 **BM1** / **BM8**）：`published` 要求
    **产物在位** + **包本身合法**（过 schema 校验 + 包内 `id` 等于素材 id）
    → 组包**尚未接线**（`T21-B1`）时**没有素材过得了这一关** → **发布当前不可达**（诚实）。

    ⚠️ **为什么复用 `validate_package`**（审计 **BM8**）：「组出来的包合不合法」**只有一个真相源**
    （schema 生成的 Pydantic 模型）→ **不许另写一份校验**（两份校验迟早分叉）。

    :param workspace: 工作区（`workspace/` 的布局入口）
    :param material_id: 素材 id
    :raises AssembleError: 产物缺失 / `package.json` 读不出 / **包不满足 schema 契约** /
        **包内 id 与素材 id 不一致** / `derived.*` 声明的文件不在时
    """
    material_root = material_dir(workspace.root, material_id)
    package_path = material_root / PACKAGE_FILE_NAME
    if not package_path.is_file():
        raise AssembleError(
            f"素材 {material_id} 的组包产物不存在：{package_path}"
            "（组包未接线 → 不许发布；审计 BM1：发布前置 = 产物在位）"
        )
    try:
        raw = package_path.read_text(encoding="utf-8")
        package = json.loads(raw)
    except (OSError, ValueError) as exc:
        raise AssembleError(
            f"素材 {material_id} 的 {PACKAGE_FILE_NAME} 读不出 / 不是合法 JSON：{exc}"
        ) from exc
    if not isinstance(package, dict):
        raise AssembleError(f"素材 {material_id} 的 {PACKAGE_FILE_NAME} 不是 JSON 对象")
    # ⚠️ **包本身必须合法**（审计 BM8 · P3）：此前这里只查「产物在位」
    #    → 垃圾包（`{}`）/ 包内 id 与素材 id 不一致**都能发布成功**
    #    → 播放端解析失败被推迟到 CDN 侧，**发布当时不报错**。
    try:
        validate_package(package)
    except AssembleError as exc:
        raise AssembleError(
            f"素材 {material_id} 的 {PACKAGE_FILE_NAME} 不满足 schema 契约：{exc}"
            " → 不许发布（审计 BM8：发布前置要验「包本身合法」）"
        ) from exc
    package_id = package.get("id")
    if package_id != material_id:
        raise AssembleError(
            f"素材 {material_id} 的 {PACKAGE_FILE_NAME} 里 id = {package_id!r}，"
            "与素材 id 不一致 → 不许发布（审计 BM8：包内自指必须与外部索引一致）"
        )
    derived = package.get("derived")
    if not isinstance(derived, dict):
        return
    for key, relative in derived.items():
        if not isinstance(relative, str) or not relative:
            continue
        target = (material_root / relative).resolve()
        if not target.is_relative_to(material_root.resolve()):
            raise AssembleError(
                f"素材 {material_id} 的包声明了 derived.{key} = {relative!r}，"
                "它不在产物目录内 → 不许发布"
            )
        if not target.is_file():
            raise AssembleError(
                f"素材 {material_id} 的包声明了 derived.{key} = {relative!r}，"
                "但产物目录里没有这个文件（写入侧必须保证落盘 · 审计 BM7）"
            )


def package_bytes(package: Mapping[str, object]) -> bytes:
    """把包字典序列化成**确定的**字节（UTF-8 · `\n` 行尾 · 末尾换行）。

    :param package: 包字典
    :returns: 字节
    """
    text = json.dumps(package, ensure_ascii=False, indent=2, sort_keys=False)
    return (text + "\n").replace("\r\n", "\n").encode("utf-8")


def _write_bytes(path: Path, payload: bytes, *, tmp_dir: Path) -> None:
    """**原子**地写一个文件（临时文件 → `fsync` → `os.replace`）。

    ⚠️ **为什么不用** `path.write_bytes()`：**直接写会截断原文件** ——
    组包写到一半失败（磁盘满 / 权限 / 进程被杀）→ 已存在的 `package.json` 被**截断**
    → 该素材包**解析全废**（且原片按 `AGENTS.md` §5 规则 6「用完即删」→ **可能不可恢复**）
    → 审计 **BT3 · P3**（与工具端的 `annotation_write` **同款病灶 · 另一条路径**）。

    ⚠️ **口径一处**（审计 **BT3**）：本函数**委托**给 `pipeline.store.atomic_write_bytes`
    —— 组包侧与工具端**写的是同一个 `package.json`** → 原子写必须**一处实现**。

    ⚠️ **临时文件不在素材目录内**（审计 **BT2 · P3**）：落在专用临时目录
    → 残留**不会**被素材目录守卫判成「无法判定的文件」。

    :param path: 目标路径
    :param payload: 字节
    :param tmp_dir: 专用临时目录（**不在素材目录内** · 与目标同一文件系统）
    """
    atomic_write_bytes(path, payload, tmp_dir=tmp_dir)


def _rollback_written(
    touched: Sequence[tuple[Path, bytes | None]],
    *,
    tmp_dir: Path,
) -> list[str]:
    """把**本次写过的文件**恢复成写之前的样子（**回滚** · 审计 **BU1 · P3**）。

    ⚠️ **回滚也走原子写**（`atomic_write_bytes`）→ 回滚本身**不会**把文件写成半截。

    ⚠️ **回滚失败不许静默** → 返回恢复失败的描述（**空列表 = 全部恢复成功**）
    → 调用方把它**写进异常附注**（不许让「已回滚」这句话变成**假的**）。

    :param touched: （文件 · 替换前的字节；`None` = 原来没有这个文件）
    :param tmp_dir: 专用临时目录（回滚的原子写也落这里）
    :returns: 恢复失败的描述列表
    """
    problems: list[str] = []
    for path, previous in reversed(touched):
        try:
            if previous is None:
                path.unlink(missing_ok=True)
            else:
                atomic_write_bytes(path, previous, tmp_dir=tmp_dir)
        except OSError as exc:
            problems.append(f"{path}：{exc}")
    return problems


@dataclass(frozen=True, slots=True)
class RollbackReport:
    """**回滚的结果**（**目录现状** · 审计 **BX3 · P2**）。

    ⚠️ **为什么要有它**：回滚函数只回答「**我写过的文件**恢复成功了吗」
      → 调用方拿到一个**空列表**就会以为「目录干净了」
      → 而实际上目录里可能还留着**本次没写过的**残留（新旧混合 → 素材读不出来）
      → 这里把**目录现状**一并报出来 → 「已回滚」这句话**才是真的**。

    :param problems: 恢复失败的描述（**空 = 本次写过的文件全部恢复成功**）
    :param leftover: 回滚后**仍在**目录里、但**失败前不存在**的文件（**残留**）
      **或**内容与失败前不一致的文件（见 `content_mismatch`）
    :param missing: **失败前存在**、但回滚后**不见了**的文件（**丢失**）
    :param content_mismatch: **失败前存在**、回滚后**仍在**、但**内容变了**的文件
      （**逐字节**不一致 → 审计 **BY3 · P3**）
    """

    problems: tuple[str, ...] = ()
    leftover: tuple[str, ...] = ()
    missing: tuple[str, ...] = ()
    content_mismatch: tuple[str, ...] = ()

    @property
    def is_clean(self) -> bool:
        """目录是不是**逐文件核对** = 失败前的状态。

        ⚠️ **口径含「内容」**（审计 **BY3 · P3**）：只比**文件集合**的话，
        「失败前就存在、但被覆盖成新内容」的文件**既不残留也不丢失**
        → 报告会自认 `is_clean` → worker 正文那句「已逐文件核对 = 失败前的状态」
        **就是假的** → 现在**内容对不上**也算**不干净**。

        :returns: 没有恢复失败 / 没有残留 / 没有丢失 / 没有内容不一致时为 `True`
        """
        return (
            not self.problems
            and not self.leftover
            and not self.missing
            and not self.content_mismatch
        )


def material_dir_files(material_dir: Path) -> tuple[str, ...]:
    """列出素材目录下的**文件**（相对路径 · POSIX 分隔 · 排序）。

    ⚠️ **只列文件**（不列目录）→ 目录本身不算「残留」（空目录留着无害）。

    :param material_dir: 素材目录
    :returns: 相对路径元组（**排序** → 可逐项比对）
    """
    if not material_dir.is_dir():
        return ()
    return tuple(
        sorted(
            path.relative_to(material_dir).as_posix()
            for path in material_dir.rglob("*")
            if path.is_file()
        )
    )


def rollback_assembly_report(
    touched: Sequence[tuple[Path, bytes | None]],
    *,
    tmp_dir: Path,
    material_dir: Path,
    expected_files: Sequence[str],
    expected_digests: Sequence[tuple[str, str]] = (),
) -> RollbackReport:
    """**回滚一次组包写盘**并**报出目录现状**（审计 **BX3 · P2**）。

    ⚠️ **复用 {@link _rollback_written}**（**不另写一份回滚**）→ 恢复动作与
      {@link rollback_assembly} **完全一致**；本函数只多报一件事：
      **回滚之后的目录 == 失败前的状态吗**（逐文件核对）。

    ⚠️ **逐文件比对的是「路径 + 内容」**（审计 **BY3 · P3**）：
      只比**文件集合**的话，「失败前就存在、但被覆盖成新内容」的文件
      **既不残留也不丢失** → 报告自认干净 → worker 正文那句
      「已逐文件核对 = 失败前的状态」**就是假的**。
      → 给了 `expected_digests`（组包前的**内容基线**）就**逐文件比对内容**
      → 对不上的**点名**列进 `content_mismatch`（并进 `leftover`）。

    :param touched: （文件 · 替换前的字节；`None` = 原来没有这个文件）
    :param tmp_dir: 专用临时目录（回滚的原子写也落这里）
    :param material_dir: 素材目录（用来核对目录现状）
    :param expected_files: **组包前**目录里已有的文件（相对路径）
    :param expected_digests: **组包前**那些文件的**内容摘要**（相对路径 → sha256）；
      缺省 = **不比内容**（只比文件集合）
    :returns: 回滚报告（**目录现状** + 恢复失败清单）
    """
    problems = _rollback_written(touched, tmp_dir=tmp_dir)
    current = set(material_dir_files(material_dir))
    expected = set(expected_files)
    current_digests = dict(material_dir_digests(material_dir))
    mismatch: list[str] = []
    for relative, digest in expected_digests:
        actual = current_digests.get(relative)
        if actual is None:
            # 文件**不见了** → 归 `missing` 报（不重复报成「内容不一致」）。
            continue
        if actual != digest:
            mismatch.append(relative)
    return RollbackReport(
        problems=tuple(problems),
        leftover=tuple(sorted((current - expected) | set(mismatch))),
        missing=tuple(sorted(expected - current)),
        content_mismatch=tuple(sorted(mismatch)),
    )


def material_dir_digests(material_dir: Path) -> tuple[tuple[str, str], ...]:
    """列出素材目录下的**文件 + 内容摘要**（相对路径 → sha256 · 排序）。

    ⚠️ **为什么要有它**（审计 **BY3 · P3**）：**文件集合**看不出
    「失败前就存在、但被覆盖成新内容」的文件 → 回滚报告只比集合的话
    会自认「目录 == 失败前的状态」→ **那句话是假的**。
    → 有了**内容基线**，报告才能**逐文件比对内容**并**点名**不一致的那个文件。

    ⚠️ **摘要算法 = sha256**（标准库 `hashlib` · **不新增第三方依赖**）。

    :param material_dir: 素材目录
    :returns: （相对路径 · sha256 十六进制）元组（**按路径排序**）
    """
    if not material_dir.is_dir():
        return ()
    items: list[tuple[str, str]] = []
    for path in material_dir.rglob("*"):
        if not path.is_file():
            continue
        payload = path.read_bytes()
        items.append(
            (path.relative_to(material_dir).as_posix(), hashlib.sha256(payload).hexdigest())
        )
    return tuple(sorted(items))


def rollback_assembly(
    touched: Sequence[tuple[Path, bytes | None]],
    *,
    tmp_dir: Path,
) -> list[str]:
    """**回滚一次组包写盘**（**公开入口** · 审计 **BW4** · **P3**）。

    ⚠️ **为什么要有它**：组包写盘与「状态位推进」是**两件事** → 状态位推进要用
      **条件更新**（CAS）→ CAS 失败（状态**已被别人改过**）时，必须把**本次写过的文件**
      恢复回去 → 否则目录里留下「新 .bin + 旧 package.json」→ 按 §3.3 的**轨长校验**
      这条素材**读不出来**（一条本来可用的素材变成废品，且**不报错**）。
    → 这里**复用** {@link _rollback_written}（**不另写一份回滚**）。

    :param touched: （文件 · 替换前的字节；`None` = 原来没有这个文件）
    :param tmp_dir: 专用临时目录（回滚的原子写也落这里）
    :returns: 恢复失败的描述列表（**空列表 = 全部恢复成功**）
    """
    return _rollback_written(touched, tmp_dir=tmp_dir)


def _finite(value: float) -> float:
    """校验并返回一个**有限**的 float。

    :param value: 输入值
    :returns: 转换后的 float
    :raises AssembleError: 非有限数（NaN / inf）时
    """
    number = float(value)
    if not math.isfinite(number):
        raise AssembleError(f"包里的数值必须有限（收到 {value!r}）")
    return number


def _track_data_path(member: MemberSpec) -> str:
    """某成员 `.bin` 的**包内相对路径**。

    :param member: 成员
    :returns: 包内相对路径（如 `motion/center.bin`）
    :raises AssembleError: 成员 id 不合法时
    """
    if not MEMBER_ID_PATTERN.match(member.member_id):
        raise AssembleError(
            f"成员 id 只能含 ASCII 字母 / 数字 / 下划线 / 连字符（收到 {member.member_id!r}）"
        )
    suffix = ".root.bin" if member.kind == "root" else ".bin"
    return f"{MOTION_DIR_NAME}/{member.member_id}{suffix}"


def _validate_spec(spec: PackageSpec) -> None:
    """组包前的**输入校验**（轨长 / 帧率 / 成员 id / 走位一致性）。

    ⚠️ **走位核对 = 前提断言**（第四十九轮 **AV1**）：full 轨的每一帧都要满足
    「世界帧的 `hips` 水平投影 == 该帧的 root」→ 这正是「局部 `hips` ≡ (0,0,0)」
    这个前提的**等价形式** → 前提不成立（**含 `hips` 缺失 → 无法核对**）就**报错**。

    :param spec: 组包输入
    :raises AssembleError: 任一硬约束不满足时
    """
    validate_material_id(spec.material_id)
    if not isinstance(spec.fps, int) or isinstance(spec.fps, bool):
        raise AssembleError(f"choreo.fps 必须是整数（收到 {spec.fps!r}）")
    if not _FPS_MIN <= spec.fps <= _FPS_MAX:
        raise AssembleError(f"choreo.fps 必须落在 {_FPS_MIN} ~ {_FPS_MAX}（收到 {spec.fps}）")
    if spec.frame_count < 0:
        raise AssembleError(f"choreo.frame_count 不能为负（收到 {spec.frame_count}）")

    _validate_facing_overrides(spec)

    seen: set[str] = set()
    for member in spec.members:
        if member.member_id in seen:
            raise AssembleError(f"成员 id 重复：{member.member_id!r}")
        seen.add(member.member_id)
        if member.start_index < 0:
            raise AssembleError(
                f"{member.member_id} 的 start_index 必须是非负的全局帧偏移：{member.start_index!r}"
            )
        expected = spec.frame_count - member.start_index
        if len(member.roots) != expected:
            raise AssembleError(
                f"{member.member_id} 的轨长是 {len(member.roots)} 帧，"
                f"但 frame_count − start_index = {spec.frame_count} − "
                f"{member.start_index} = {expected}"
                "（不一致 = 数据损坏 → 解析期即报错，不补帧、不兜底）"
            )
        if member.kind == "full":
            if len(member.frames) != expected:
                raise AssembleError(
                    f"{member.member_id} 的 full 轨有 {len(member.frames)} 帧，"
                    f"但 frame_count − start_index = {expected}"
                )
            for index, frame in enumerate(member.frames):
                _assert_projection(member, index, frame)
        elif member.frames:
            raise AssembleError(f"{member.member_id} 是 root 轨，不许带关节帧")


def _validate_facing_overrides(spec: PackageSpec) -> None:
    """校验 `annotations.facing_overrides[]`（**写入侧**）。

    ⚠️ **为什么组包器也要校验**（第五十轮 **AW1** 整改）：schema **表达不了**这两条
    （`member_id` 是否指向真实轨 · `start < end`）→ **共享层的读侧硬校验**（⑦ / ⑪）
    会**当场拒收**这样的包 → 若组包器放行，**失败点就被推后**到「导入 / 入库」那一刻
    → 违反本模块「**组包期就报错**，而不是产出一个非法包」的原则。
    → 现在**写入侧与读侧同口径**：不成立 → **组包即报错**。

    :param spec: 组包输入
    :raises AssembleError: 覆盖记录指向不存在的成员 / 区间为零长度或倒置 / 数值非法时
    """
    member_ids = {member.member_id for member in spec.members}
    for index, override in enumerate(spec.facing_overrides):
        member_id = override.get("member_id")
        if not isinstance(member_id, str) or member_id not in member_ids:
            raise AssembleError(
                f"annotations.facing_overrides[{index}].member_id = {member_id!r}，"
                f"但没有任何轨道的 member_id 与之对应"
                f"（现有成员：{sorted(member_ids)}）"
                "（共享层的硬校验 ⑪ 会当场拒收 → 写入侧必须先报错）"
            )
        start = override.get("start")
        end = override.get("end")
        for name, value in (("start", start), ("end", end)):
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise AssembleError(
                    f"annotations.facing_overrides[{index}].{name} 必须是数字（收到 {value!r}）"
                )
            if not math.isfinite(float(value)):
                raise AssembleError(
                    f"annotations.facing_overrides[{index}].{name} 必须是有限数（收到 {value!r}）"
                )
        if not float(start) < float(end):
            raise AssembleError(
                f"annotations.facing_overrides[{index}] 的区间是 [{start}, {end}]"
                "（零长度或倒置）→ 共享层的硬校验 ⑦ 会当场拒收"
                "（写入侧必须先报错）"
            )


def _assert_projection(member: MemberSpec, index: int, frame: FullFrame) -> None:
    """逐帧核对「世界帧的 `hips` 水平投影 == 该帧的 root」。

    :param member: 成员
    :param index: 帧号（该帧在**全局帧序列**里的位置 = `start_index + index`）
    :param frame: 该帧的世界坐标关节
    :raises AssembleError: 前提不成立（含 `hips` 缺失）时
    """
    root = (member.roots[index].x, 0.0, member.roots[index].z)
    try:
        assert_root_projection(root, frame.joints)
    except FormationError as exc:
        raise AssembleError(
            f"{member.member_id} 的第 {member.start_index + index} 帧：{exc}"
            "（走位口径的前提不成立 → 不许装进包里；第四十九轮 AV1）"
        ) from exc


def _full_track_warnings(member: MemberSpec) -> list[str]:
    """full 轨的**告警**（缺失关节 / 缺失朝向 —— **如实登记**，不许静默）。

    :param member: 成员
    :returns: 告警文本列表
    """
    missing_joints = 0
    missing_facing = 0
    for frame in member.frames:
        missing_joints += sum(1 for joint in frame.joints if joint is None)
        if frame.facing is None:
            missing_facing += 1
    warnings: list[str] = []
    if missing_joints:
        warnings.append(
            f"{member.member_id}：{missing_joints} 个关节读数缺失 → 二进制里写 0.0 + conf 0.0"
            "（格式没有缺失标记位；**如实登记**，不静默）"
        )
    if missing_facing:
        warnings.append(
            f"{member.member_id}：{missing_facing} 帧的朝向无法解算 → 二进制里写 0.0"
            "（**不用 0 冒充**：该帧的朝向以 annotations.facing_overrides 为准）"
        )
    return warnings


def _root_track_warnings(member: MemberSpec) -> list[str]:
    """root 轨的**告警**（缺失朝向 —— **如实登记**）。

    :param member: 成员
    :returns: 告警文本列表
    """
    missing = sum(1 for sample in member.roots if sample.facing is None)
    if not missing:
        return []
    return [f"{member.member_id}：{missing} 帧的朝向无法解算 → root 轨写 0.0（**不用 0 冒充**）"]
