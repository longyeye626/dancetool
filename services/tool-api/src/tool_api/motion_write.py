"""**运动数据写回**（实施计划 **T24** · 标注台）—— 把算好的轨数据**原子**落盘。

⚠️ **为什么单独一个模块**：标注写回（`annotation_write`）写的是 `package.json`，
   运动数据写回写的是 `motion/<member>.bin` → **两条不同的落盘路径** → 各自的拒因码分开。

⚠️ **路径只由包内容推导**（`choreo.tracks[].data`）→ 客户端**不能**指定路径
   → 目录穿越在后端就被拒（解算后还要再校验一次「仍在素材目录之内」）。

⚠️ **长度必须与轨长相符**（`AGENTS.md` §3.3）：轨长 = `choreo.frame_count − tracks[].start_index`，
   且必须等于 `.bin` 的实际帧数 → 长度不符 = **数据损坏** → **当场拒**（400 + 拒因码），
   **不补帧、不截断、不兜底**（写进去 = 解析期才炸 → 报错点离病根很远）。

⚠️ **原子写**（审计 **BS1 · P2** / **BT3 · P3**）：临时文件 → `fsync` → `os.replace`
   → 写盘失败时**原文件逐字节不变**；临时文件落在**专用临时目录**（**不在素材目录内**）
   → 残留**不会**被素材目录守卫判成「无法判定的文件」（审计 **BT2 · P3**）。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Final

from pipeline.assemble import FULL_STRIDE, PACKAGE_FILE_NAME, ROOT_STRIDE
from pipeline.store import (
    InvalidIdentifierError,
    PathEscapeError,
    atomic_write_bytes,
    material_dir,
    tmp_dir,
)

__all__ = [
    "WRITE_REASON_LENGTH_MISMATCH",
    "WRITE_REASON_MATERIAL_NOT_FOUND",
    "WRITE_REASON_MEMBER_NOT_FOUND",
    "WRITE_REASON_PACKAGE_INVALID",
    "WRITE_REASON_PACKAGE_MISSING",
    "WRITE_REASON_PATH_ESCAPE",
    "WRITE_REASON_WRITE_FAILED",
    "MotionWriteError",
    "expected_motion_length",
    "write_motion_bytes",
]

#: **素材不存在**（库里没有这一行）。
WRITE_REASON_MATERIAL_NOT_FOUND: Final[str] = "material_not_found"
#: **素材包不在位**（登记了素材但还没组包）。
WRITE_REASON_PACKAGE_MISSING: Final[str] = "material_package_missing"
#: **素材包读不出来 / 不是 JSON 对象**（**数据损坏**）。
WRITE_REASON_PACKAGE_INVALID: Final[str] = "material_package_invalid"
#: **包里没有这个成员**（`member_id` 不在 `choreo.tracks[]` 里）。
WRITE_REASON_MEMBER_NOT_FOUND: Final[str] = "material_member_not_found"
#: **路径越出素材目录**（包里声明的 `data` 指向外面 → 当场拒，不落盘）。
WRITE_REASON_PATH_ESCAPE: Final[str] = "motion_path_escape"
#: **长度与轨长不符**（= 数据损坏 → 当场拒，不落盘）。
WRITE_REASON_LENGTH_MISMATCH: Final[str] = "motion_length_mismatch"
#: **写盘失败**（IO 故障 / 权限 / 磁盘满）→ **原文件保持原样**（原子写）。
WRITE_REASON_WRITE_FAILED: Final[str] = "motion_write_failed"


class MotionWriteError(Exception):
    """**运动数据写回**的失败（**带机器可读的拒因码**）。

    ⚠️ **为什么带码**：前端要**按码分流**（「素材没了」/「长度不对」/「写盘失败」
    是三件不同的事）→ 只给一句中文措辞 → 改文案就**静默打断**分流。
    """

    def __init__(self, reason: str, detail: str, *, status_code: int = 400) -> None:
        """建一条带拒因码的写回失败。

        :param reason: **拒因码**（给机器看）
        :param detail: 诊断正文（给人看 · 措辞可以改）
        :param status_code: HTTP 状态码（默认 **400**）
        """
        super().__init__(detail)
        self.reason = reason
        self.detail = detail
        self.status_code = status_code


def _reject(reason: str, detail: str, *, status_code: int = 400) -> MotionWriteError:
    """造一条写回失败（**一处口径**）。

    :param reason: 拒因码
    :param detail: 诊断正文
    :param status_code: HTTP 状态码
    :returns: 写回失败
    """
    return MotionWriteError(reason, detail, status_code=status_code)


def _read_package(workspace_root: Path, material_id: str) -> dict[str, Any]:
    """读素材包并解成对象（**包不在位 / 读不出 → 当场拒**）。

    :param workspace_root: 工作区根目录
    :param material_id: 素材 id
    :returns: 包对象
    :raises MotionWriteError: 素材 id 不合法 / 包不在位 / 包不是 JSON 对象时
    """
    try:
        root = material_dir(workspace_root, material_id)
    except (InvalidIdentifierError, PathEscapeError) as exc:
        raise _reject(WRITE_REASON_MATERIAL_NOT_FOUND, str(exc), status_code=404) from exc
    package_path = root / PACKAGE_FILE_NAME
    if not package_path.is_file():
        raise _reject(
            WRITE_REASON_PACKAGE_MISSING,
            f"素材 {material_id} 的素材包不在位：{package_path}（还没组包？）",
            status_code=404,
        )
    try:
        parsed = json.loads(package_path.read_bytes().decode("utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise _reject(
            WRITE_REASON_PACKAGE_INVALID,
            f"素材 {material_id} 的素材包读不出：{exc}",
            status_code=500,
        ) from exc
    if not isinstance(parsed, dict):
        raise _reject(
            WRITE_REASON_PACKAGE_INVALID,
            f"素材 {material_id} 的素材包不是 JSON 对象",
            status_code=500,
        )
    return parsed


def _find_track(package: dict[str, Any], member_id: str) -> dict[str, Any]:
    """从包里找出某成员的轨（**找不到 → 当场拒**）。

    :param package: 包对象
    :param member_id: 成员 id
    :returns: 轨描述
    :raises MotionWriteError: 包里没有这个成员 / 该轨没有 data 路径时
    """
    choreo = package.get("choreo")
    tracks = choreo.get("tracks") if isinstance(choreo, dict) else None
    if not isinstance(tracks, list):
        raise _reject(
            WRITE_REASON_PACKAGE_INVALID,
            "素材包里没有 choreo.tracks",
            status_code=500,
        )
    for track in tracks:
        if not isinstance(track, dict) or track.get("member_id") != member_id:
            continue
        data = track.get("data")
        if not isinstance(data, str) or data == "":
            raise _reject(
                WRITE_REASON_PACKAGE_INVALID,
                f"成员 {member_id} 的轨没有 data 路径",
                status_code=500,
            )
        return track
    raise _reject(
        WRITE_REASON_MEMBER_NOT_FOUND,
        f"素材包里没有成员 {member_id}（member_id 不存在）",
        status_code=404,
    )


def _stride_of(track: dict[str, Any]) -> int:
    """某条轨的 stride（**从 `pipeline.assemble` 取** —— 不许手抄 77 / 3）。

    :param track: 轨描述
    :returns: 每帧 float 数
    :raises MotionWriteError: 轨的 kind 不认识时
    """
    kind = track.get("kind")
    if kind == "full":
        return FULL_STRIDE
    if kind == "root":
        return ROOT_STRIDE
    raise _reject(
        WRITE_REASON_PACKAGE_INVALID,
        f"轨的 kind 不认识：{kind!r}（只认 'full' / 'root'）",
        status_code=500,
    )


def expected_motion_length(package: dict[str, Any], track: dict[str, Any]) -> int:
    """某条轨**应该有多长**（字节数 = float 数 × 4）。

    ⚠️ **口径**（`AGENTS.md` §3.3）：轨长 = `choreo.frame_count − tracks[].start_index`，
    每帧 float 数 = full 轨 **77** / root 轨 **3** → 字节数 = 帧数 × stride × 4。

    :param package: 包对象
    :param track: 轨描述
    :returns: 期望的**字节数**
    :raises MotionWriteError: 包里没有 frame_count / 轨的 kind 不认识时
    """
    choreo = package.get("choreo")
    frame_count = choreo.get("frame_count") if isinstance(choreo, dict) else None
    if not isinstance(frame_count, int) or frame_count <= 0:
        raise _reject(
            WRITE_REASON_PACKAGE_INVALID,
            "素材包里没有合法的 choreo.frame_count",
            status_code=500,
        )
    start_index = track.get("start_index", 0)
    if not isinstance(start_index, int) or start_index < 0 or start_index >= frame_count:
        raise _reject(
            WRITE_REASON_PACKAGE_INVALID,
            f"轨的 start_index 不合法：{start_index!r}",
            status_code=500,
        )
    frames = frame_count - start_index
    return frames * _stride_of(track) * 4


def write_motion_bytes(
    workspace_root: Path, material_id: str, member_id: str, payload: bytes
) -> str:
    """把某成员的运动二进制**原子**落盘（**长度必须与轨长相符**）。

    ⚠️ **顺序**：读包 → 找成员 → **核长度** → 解算路径 → **原子写**
    → 长度不符时**原文件一个字节都不动**（连临时文件都不会留下）。

    :param workspace_root: 工作区根目录
    :param material_id: 素材 id（**路径由它推导** —— 客户端不能指定路径）
    :param member_id: 成员 id（**必须在包内 `choreo.tracks[]` 里**）
    :param payload: 新的轨数据字节
    :returns: 写到的**包内相对路径**
    :raises MotionWriteError: 素材 / 成员不存在、长度不符、路径越界、写盘失败时
    """
    package = _read_package(workspace_root, material_id)
    track = _find_track(package, member_id)
    expected = expected_motion_length(package, track)
    if len(payload) != expected:
        raise _reject(
            WRITE_REASON_LENGTH_MISMATCH,
            f"成员 {member_id} 的运动数据是 {len(payload)} 字节，"
            f"与轨长不符（应为 {expected} 字节）→ 数据损坏，不落盘",
            status_code=400,
        )
    relative = track.get("data")
    if not isinstance(relative, str) or relative == "":
        raise _reject(
            WRITE_REASON_PACKAGE_INVALID,
            f"成员 {member_id} 的轨没有 data 路径",
            status_code=500,
        )
    root = material_dir(workspace_root, material_id)
    candidate = (root / relative).resolve()
    root_resolved = root.resolve()
    if candidate != root_resolved and root_resolved not in candidate.parents:
        raise _reject(
            WRITE_REASON_PATH_ESCAPE,
            f"成员 {member_id} 的运动数据路径越出素材目录：{relative}",
            status_code=400,
        )
    try:
        atomic_write_bytes(candidate, payload, tmp_dir=tmp_dir(workspace_root))
    except OSError as exc:
        raise _reject(
            WRITE_REASON_WRITE_FAILED,
            f"成员 {member_id} 的运动数据写盘失败，**原文件保持原样**：{exc}",
            status_code=500,
        ) from exc
    return relative
