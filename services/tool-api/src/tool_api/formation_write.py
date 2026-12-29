"""**队形编辑写回**（实施计划 **T25** · 标注台）—— 拖成员位置 / 朝向。

⚠️ **为什么单独一个模块**：标注写回（`annotation_write`）写 `package.json`，
   运动数据写回（`motion_write`）写 `motion/*.bin` → **两条不同的落盘路径**；
   队形编辑写的是**运动数据**（走位与朝向都在 `.bin` 里）
   → 但它的**入参形状**（逐帧的关键点）与批量写回不同 → 单独一个模块 + 单独一组拒因码。

⚠️ **落盘复用 `motion_write.write_motion_batch`**（**一份落盘路径** · 审计 **BU2 / BU3**）：
   长度校验 + 临时文件 + 逐个替换 + 失败回滚 + 「登记与数据同一个请求」→ **不另写一份**。

⚠️ **帧号 = 全局帧号**（`AGENTS.md` §3.3）：越界 → **当场拒**（400 + 拒因码）。

⚠️ **插值不在后端做**：关键点之间的**折线插值**只有一份实现（共享层的
   `sampleFormationTrack`）→ 前端把**逐帧的值**算好送上来 → 后端**只写**，
   **不另算一套**（两份算法迟早分叉 → 同一处拖拽做出两种结果，且**不报错**）。
"""

from __future__ import annotations

import math
import struct
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

from pipeline.assemble import FULL_STRIDE, JOINT_COUNT, ROOT_STRIDE

from . import editor
from .motion_write import (
    MotionWriteEntry,
    MotionWriteError,
    expected_motion_length,
    find_member_track,
    read_material_package,
    write_motion_batch,
)

__all__ = [
    "WRITE_REASON_EMPTY_POINTS",
    "WRITE_REASON_FRAME_OUT_OF_RANGE",
    "WRITE_REASON_INVALID_VALUE",
    "FormationWriteResult",
    "write_member_facing",
    "write_member_root",
]

#: **一个关节的坐标数**（x / y / z · 二进制布局 `xyz_conf_facing`）。
XYZ_STRIDE: Final[int] = 3
#: **full 轨里 `facing` 的偏移**（= 关节坐标 + 置信度之后）。
FACING_OFFSET: Final[int] = JOINT_COUNT * XYZ_STRIDE + JOINT_COUNT
#: **root 轨里 `facing` 的偏移**（x, z, facing）。
ROOT_FACING_OFFSET: Final[int] = 2

#: **一个帧都没写**（空请求 → 当场拒，不落盘）。
WRITE_REASON_EMPTY_POINTS: Final[str] = "formation_empty_points"
#: **帧号越界**（全局帧不在该轨的范围内 → 当场拒）。
WRITE_REASON_FRAME_OUT_OF_RANGE: Final[str] = "formation_frame_out_of_range"
#: **数值不合法**（NaN / inf → 当场拒；写进去 = 数据损坏）。
WRITE_REASON_INVALID_VALUE: Final[str] = "formation_invalid_value"


@dataclass(frozen=True, slots=True)
class FormationWriteResult:
    """一次队形编辑写回的**结果**。

    :param member_id: 成员 id
    :param data: 写到的**包内相对路径**
    :param bytes: 落盘的字节数
    :param frames: 实际写入的帧数
    :param facing_overrides: 落盘的朝向覆盖登记**条数**
    :param package_updated: 这次是不是**改了 `package.json`**（带登记时才是 `True`）
    """

    member_id: str
    data: str
    bytes: int
    frames: int
    facing_overrides: int
    package_updated: bool


def _reject(reason: str, detail: str, *, status_code: int = 400) -> MotionWriteError:
    """造一条写回失败（**一处口径**）。

    :param reason: 拒因码
    :param detail: 诊断正文
    :param status_code: HTTP 状态码
    :returns: 写回失败
    """
    return MotionWriteError(reason, detail, status_code=status_code)


def _decode(data: bytes) -> list[float]:
    """把 **float32 裸字节**解成 float 列表（**小端** · 与打包时一致）。

    :param data: 字节
    :returns: float 列表
    """
    count = len(data) // 4
    return list(struct.unpack(f"<{count}f", data))


def _encode(values: Sequence[float]) -> bytes:
    """把 float 列表打包成 **float32 裸字节**（**小端** · 与解包时一致）。

    :param values: float 列表
    :returns: 字节
    """
    return struct.pack(f"<{len(values)}f", *values)


def _track_shape(package: Mapping[str, Any], track: Mapping[str, Any]) -> tuple[str, int, int, int]:
    """取一条轨的**形状**（kind · stride · 起始帧 · **轨长**）。

    ⚠️ **轨长 = `choreo.frame_count − tracks[].start_index`**（`AGENTS.md` §3.3）
      → 这里返回的第四项是**这条轨自己的帧数**（**不是**整包的帧数）。
      → 审计 **BX2 · P2**：此前这里返回的是**整包帧数** → 长度校验按整包帧数判
      → `start_index > 0` 的**合法包**被当成「数据损坏」（而同一个服务的
      `motion_write.expected_motion_length` 判「长度正确」）→ **两条落盘路径结论相反**。

    :param package: 包对象
    :param track: 轨描述
    :returns: `(kind, stride, start_index, track_frames)`
    :raises MotionWriteError: 包 / 轨不合法时
    """
    kind = track.get("kind")
    if kind == "full":
        stride = FULL_STRIDE
    elif kind == "root":
        stride = ROOT_STRIDE
    else:
        raise _reject(
            "motion_package_invalid",
            f"轨的 kind 不认识：{kind!r}（只认 'full' / 'root'）",
            status_code=500,
        )
    choreo = package.get("choreo")
    frame_count = choreo.get("frame_count") if isinstance(choreo, dict) else None
    if not isinstance(frame_count, int) or frame_count <= 0:
        raise _reject(
            "motion_package_invalid",
            "素材包里没有合法的 choreo.frame_count",
            status_code=500,
        )
    start_index = track.get("start_index", 0)
    if not isinstance(start_index, int) or start_index < 0 or start_index >= frame_count:
        raise _reject(
            "motion_package_invalid",
            f"轨的 start_index 不合法：{start_index!r}",
            status_code=500,
        )
    # ⚠️ **轨长 = 整包帧数 − start_index**（`AGENTS.md` §3.3）—— **不是**整包帧数。
    return str(kind), stride, start_index, frame_count - start_index


def _load(
    workspace_root: Path, material_id: str, member_id: str
) -> tuple[dict[str, Any], dict[str, Any], str, int, int, int, list[float]]:
    """读**包 + 轨 + 当前轨数据**（**一个字节都不动**）。

    :param workspace_root: 工作区根目录
    :param material_id: 素材 id
    :param member_id: 成员 id
    :returns: `(package, track, kind, stride, start_index, track_frames, values)`
    :raises MotionWriteError: 包 / 成员 / 数据不在位或读不出时
    """
    package = read_material_package(workspace_root, material_id)
    track = find_member_track(package, member_id)
    kind, stride, start_index, track_frames = _track_shape(package, track)
    try:
        data, _relative = editor.read_motion_bytes(workspace_root, material_id, member_id)
    except editor.EditorReadError as exc:
        raise _reject(
            "material_motion_missing",
            f"成员 {member_id} 的运动数据读不出：{exc}",
            status_code=404,
        ) from exc
    values = _decode(data)
    # ⚠️ **长度口径只有一处**（审计 **BX2 · P2**）：直接用
    #   `motion_write.expected_motion_length`（= `frame_count − start_index` × stride × 4）
    #   → **不许**在本文件再写一遍（两套口径 → 合法包被判「数据损坏」· **不报错**）。
    expected_bytes = expected_motion_length(package, track)
    if len(data) != expected_bytes:
        raise _reject(
            "motion_length_mismatch",
            f"成员 {member_id} 的轨数据长度与轨长不符"
            f"（{len(values)} 个 float ≠ {track_frames} 帧 × {stride}）→ 数据损坏",
            status_code=500,
        )
    return package, track, kind, stride, start_index, track_frames, values


def _check_frame(frame: int, start_index: int, track_frames: int, member_id: str) -> int:
    """校验**全局帧号**并换算成**轨内帧号**（越界 → 当场拒）。

    ⚠️ **上界用「轨长」**（审计 **BX2 · P2**）：该轨覆盖的全局帧区间 =
      `[start_index, start_index + 轨长)`（轨长 = `frame_count − start_index`）
      → **不是** `[start_index, start_index + 整包帧数)`（那会让 `start_index > 0`
      的轨**允许越出全局帧范围**的帧号）。

    :param frame: 全局帧号
    :param start_index: 该轨的起始全局帧号
    :param track_frames: 轨长（帧）
    :param member_id: 成员 id（诊断用）
    :returns: 轨内帧号
    :raises MotionWriteError: 帧号越界时
    """
    if not isinstance(frame, int) or frame < 0:
        raise _reject(
            WRITE_REASON_FRAME_OUT_OF_RANGE,
            f"成员 {member_id} 的帧号不合法：{frame!r}",
        )
    if frame < start_index or frame >= start_index + track_frames:
        raise _reject(
            WRITE_REASON_FRAME_OUT_OF_RANGE,
            f"成员 {member_id} 的帧号 {frame} 越界 —— 该轨覆盖全局帧 "
            f"[{start_index}, {start_index + track_frames})",
        )
    return frame - start_index


def _check_finite(value: float, label: str, member_id: str) -> float:
    """校验一个数值**有限**（NaN / inf → 当场拒）。

    :param value: 数值
    :param label: 字段名（诊断用）
    :param member_id: 成员 id（诊断用）
    :returns: 原值
    :raises MotionWriteError: 非有限数时
    """
    number = float(value)
    if not math.isfinite(number):
        raise _reject(
            WRITE_REASON_INVALID_VALUE,
            f"成员 {member_id} 的 {label} 必须是有限数（收到 {value!r}）",
        )
    return number


def write_member_root(
    workspace_root: Path,
    material_id: str,
    member_id: str,
    points: Sequence[Mapping[str, Any]],
) -> FormationWriteResult:
    """**写某成员的走位**（拖成员位置点 → 队形图编辑的落库通道）。

    ⚠️ **`kind == "full"` 的成员**：写的是**平移该帧全部关节的水平分量**
      （= 「`hips` 的水平投影」那一条路）→ 不会出现「身体还在老位置、只有髋部被搬过去」。
    ⚠️ **插值不在这里做**：关键点之间的折线由**前端算好**（共享层那一份）→ 这里只写。

    :param workspace_root: 工作区根目录
    :param material_id: 素材 id
    :param member_id: 成员 id
    :param points: 逐帧的走位（每项 = `{"frame": int, "x": float, "z": float}`）
    :returns: 写回结果
    :raises MotionWriteError: 请求体不合法 / 素材或成员不存在 / 写盘失败时
    """
    if not points:
        raise _reject(
            WRITE_REASON_EMPTY_POINTS,
            "队形编辑没有要写的帧（points 为空）→ 当场拒，不落盘",
        )
    _package, _track, kind, stride, start_index, track_frames, values = _load(
        workspace_root, material_id, member_id
    )
    for point in points:
        frame = _check_frame(int(point.get("frame", -1)), start_index, track_frames, member_id)
        x = _check_finite(float(point.get("x", 0.0)), "x", member_id)
        z = _check_finite(float(point.get("z", 0.0)), "z", member_id)
        base = frame * stride
        if kind == "full":
            # ⚠️ **平移全部关节**（不是只改 hips）—— 与 core 的 `setRoot` 同口径。
            dx = x - values[base]
            dz = z - values[base + 2]
            for joint in range(JOINT_COUNT):
                offset = base + joint * XYZ_STRIDE
                values[offset] = values[offset] + dx
                values[offset + 2] = values[offset + 2] + dz
        else:
            values[base] = x
            values[base + 1] = z
    result = write_motion_batch(
        workspace_root,
        material_id,
        [MotionWriteEntry(member_id=member_id, payload=_encode(values))],
    )
    first = result.members[0]
    return FormationWriteResult(
        member_id=member_id,
        data=str(first["data"]),
        bytes=int(first["bytes"]),
        frames=len(points),
        facing_overrides=0,
        package_updated=False,
    )


def write_member_facing(
    workspace_root: Path,
    material_id: str,
    member_id: str,
    facing_points: Sequence[Mapping[str, Any]],
    *,
    facing_overrides: Sequence[Mapping[str, Any]] | None = None,
) -> FormationWriteResult:
    """**写某成员的朝向**（拖朝向箭头 → 队形图编辑的落库通道）。

    ⚠️ **登记与数据同一个请求**（审计 **BU3**）：`facing_overrides` 随请求一起落盘
      → 数据改了、登记没改 → 不变式 ⑧ **假红** → 现在**不会分叉**。
    ⚠️ **登记内容由前端算好**（core 的 `recordFacingOverride` 语义）→ 后端**只校验与落盘**。

    :param workspace_root: 工作区根目录
    :param material_id: 素材 id
    :param member_id: 成员 id
    :param facing_points: 逐帧的朝向（每项 = `{"frame": int, "facing": float}`）
    :param facing_overrides: **新的完整**朝向覆盖登记（`None` = 这次不登记）
    :returns: 写回结果
    :raises MotionWriteError: 请求体不合法 / 素材或成员不存在 / 写盘失败时
    """
    if not facing_points and facing_overrides is None:
        raise _reject(
            WRITE_REASON_EMPTY_POINTS,
            "队形编辑没有要写的朝向（facing 为空）→ 当场拒，不落盘",
        )
    _package, _track, kind, stride, start_index, track_frames, values = _load(
        workspace_root, material_id, member_id
    )
    for point in facing_points:
        frame = _check_frame(int(point.get("frame", -1)), start_index, track_frames, member_id)
        facing = _check_finite(float(point.get("facing", 0.0)), "facing", member_id)
        base = frame * stride
        if kind == "full":
            values[base + FACING_OFFSET] = facing
        else:
            values[base + ROOT_FACING_OFFSET] = facing
    result = write_motion_batch(
        workspace_root,
        material_id,
        [MotionWriteEntry(member_id=member_id, payload=_encode(values))],
        facing_overrides=facing_overrides,
    )
    first = result.members[0]
    return FormationWriteResult(
        member_id=member_id,
        data=str(first["data"]),
        bytes=int(first["bytes"]),
        frames=len(facing_points),
        facing_overrides=result.facing_overrides,
        package_updated=result.package_updated,
    )
