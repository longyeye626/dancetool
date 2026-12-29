"""**运动数据写回**（实施计划 **T24** · 标注台）—— 把算好的轨数据**原子**落盘。

⚠️ **为什么单独一个模块**：标注写回（`annotation_write`）写的是 `package.json`，
   运动数据写回写的是 `motion/<member>.bin` → **两条不同的落盘路径** → 各自的拒因码分开。

⚠️ **路径只由包内容推导**（`choreo.tracks[].data`）→ 客户端**不能**指定路径
   → 目录穿越在后端就被拒（解算后还要再校验一次「仍在素材目录之内」）。

⚠️ **写回目标必须落在 `<material>/motion/` 之内**（审计 **BU4 · P2** · 按 P2 处理）：
   只校验「仍在素材目录内」→ **包内容异常**时（`data` 指向 `license/` 下的凭证文件）
   → **授权凭证被裸二进制覆盖**（权属记录**不可恢复** · `AGENTS.md` §5 规则 4）
   → 且端点**返回 200、不报错** → 现在**越界即拒**（400 + 新拒因码）。

⚠️ **批量写回是原子的**（审计 **BU2 · P3**）：多成员批量翻转若中途失败 →
   前 k−1 个成员**已落盘**、第 k 个没改 → 素材处于**半改状态**，
   且**重做会重复登记**（每条 `manual_flip` 都进包）→ 现在：
   ① **先**把全部新内容写到**临时文件**（任一失败 → **一个都没替换**）；
   ② **再**逐个 `os.replace`（中途失败 → **回滚已替换的那些** · 回滚走原子写）；
   → **要么全成、要么全不成** → 界面**如实汇报**（不许静默、不许假装全失败）。

⚠️ **写回与朝向登记是同一个请求**（审计 **BU3 · P3**）：登记与数据**分开两次请求**
   → 数据已改、登记未写 → 不变式 ⑧「按记录跳过」的覆盖率变低 → **假红**
   （而数据本身是对的）→ 现在：写回请求**携带**登记 → **先校验（含登记一致性）**
   → **再原子写二进制** → **最后原子写 `package.json`** → `package.json` 写失败
   → **回滚二进制** → 数据与登记**不会**分叉。

⚠️ **登记必须走 core 的 `recordFacingOverride` 语义**（审计 **BU3 · P3**）：
   **前端算好**登记内容随请求提交 → **后端只做一致性校验与落盘**，
   **不许**在后端另算一套朝向（两份算法迟早分叉 → 同一处翻转做出两种结果，且**不报错**）。

⚠️ **长度必须与轨长相符**（`AGENTS.md` §3.3）：轨长 = `choreo.frame_count − tracks[].start_index`，
   且必须等于 `.bin` 的实际帧数 → 长度不符 = **数据损坏** → **当场拒**（400 + 拒因码），
   **不补帧、不截断、不兜底**（写进去 = 解析期才炸 → 报错点离病根很远）。

⚠️ **原子写**（审计 **BS1 · P2** / **BT3 · P3**）：临时文件 → `fsync` → `os.replace`
   → 写盘失败时**原文件逐字节不变**；临时文件落在**专用临时目录**（**不在素材目录内**）
   → 残留**不会**被素材目录守卫判成「无法判定的文件」（审计 **BT2 · P3**）。
"""

from __future__ import annotations

import base64
import binascii
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

from pipeline.assemble import (
    FULL_STRIDE,
    MOTION_DIR_NAME,
    PACKAGE_FILE_NAME,
    ROOT_STRIDE,
    AssembleError,
    package_bytes,
    validate_package,
)
from pipeline.store import (
    InvalidIdentifierError,
    PathEscapeError,
    StagedWrite,
    atomic_write_bytes,
    commit_staged_writes,
    discard_staged_writes,
    material_dir,
    stage_bytes,
    tmp_dir,
)

from . import annotation_write

__all__ = [
    "WRITE_REASON_BATCH_EMPTY",
    "WRITE_REASON_DUPLICATE_MEMBER",
    "WRITE_REASON_INVALID_PAYLOAD",
    "WRITE_REASON_LENGTH_MISMATCH",
    "WRITE_REASON_MATERIAL_NOT_FOUND",
    "WRITE_REASON_MEMBER_NOT_FOUND",
    "WRITE_REASON_PACKAGE_INVALID",
    "WRITE_REASON_PACKAGE_MISSING",
    "WRITE_REASON_PATH_ESCAPE",
    "WRITE_REASON_REGISTRATION_REJECTED",
    "WRITE_REASON_TARGET_OUTSIDE_MOTION_DIR",
    "WRITE_REASON_WRITE_FAILED",
    "MotionWriteEntry",
    "MotionWriteError",
    "MotionWriteResult",
    "decode_entry",
    "expected_motion_length",
    "find_member_track",
    "read_material_package",
    "write_motion_batch",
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
#: **写回目标不在 `<material>/motion/` 之内**（审计 **BU4 · P2**）。
#:
#: ⚠️ **为什么单独一个码**：越出素材目录 = **目录穿越**（`motion_path_escape`）；
#:   仍在素材目录内、但**不在 `motion/` 里** = **可能覆盖授权凭证**
#:   （凭证文件就在 `license/` 下）→ 两件不同的事 → 前端**按码分流**。
WRITE_REASON_TARGET_OUTSIDE_MOTION_DIR: Final[str] = "motion_target_outside_motion_dir"
#: **长度与轨长不符**（= 数据损坏 → 当场拒，不落盘）。
WRITE_REASON_LENGTH_MISMATCH: Final[str] = "motion_length_mismatch"
#: **批量请求里一个成员都没有**（空请求 → 当场拒，不落盘）。
WRITE_REASON_BATCH_EMPTY: Final[str] = "motion_batch_empty"
#: **请求体本身不合法**（base64 解不开 / 字段缺失）→ **一个字节都不动**。
WRITE_REASON_INVALID_PAYLOAD: Final[str] = "motion_invalid_payload"
#: **批量请求里同一个成员出现多次**（→ 拒绝型：同一成员写两次 = 两次结果互相覆盖）。
WRITE_REASON_DUPLICATE_MEMBER: Final[str] = "motion_duplicate_member"
#: **朝向覆盖登记不合法 / 与包不一致**（审计 **BU3 · P3**）→ **二进制一个字节都不动**。
WRITE_REASON_REGISTRATION_REJECTED: Final[str] = "motion_registration_rejected"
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


@dataclass(frozen=True, slots=True)
class MotionWriteEntry:
    """一次批量写回里的**一个成员**。

    :param member_id: 成员 id（**必须在包内 `choreo.tracks[]` 里**）
    :param payload: 新的轨数据字节（长度必须与轨长相符）
    """

    member_id: str
    payload: bytes


@dataclass(frozen=True, slots=True)
class MotionWriteResult:
    """一次（批量）写回的结果。

    :param members: 每个成员的落盘结果（成员 id · 包内相对路径 · 字节数）
    :param facing_overrides: 落盘的朝向覆盖登记**条数**（**登记一次** · 审计 BU2 / BU3）
    :param package_updated: 这次是不是**改了 `package.json`**（带登记时才是 `True`）
    """

    members: tuple[dict[str, object], ...]
    facing_overrides: int
    package_updated: bool


def decode_entry(member_id: str, data_base64: str) -> MotionWriteEntry:
    """把 **base64 载荷**解成字节（**解不开 → 当场拒**）。

    ⚠️ **为什么走 base64**：批量写回是 **JSON** 请求体（多个成员 + 登记）
    → 二进制只能编码进 JSON → **解不开就是请求体坏了** → **当场拒**，
    **不许**拿「解出来的空字节」去写（那会把轨写成 0 长度 → 轨长校验当场炸）。

    :param member_id: 成员 id
    :param data_base64: base64 载荷
    :returns: 写回条目
    :raises MotionWriteError: base64 不合法时
    """
    try:
        payload = base64.b64decode(data_base64, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise _reject(
            WRITE_REASON_INVALID_PAYLOAD,
            f"成员 {member_id} 的运动数据不是合法的 base64：{exc}",
            status_code=400,
        ) from exc
    return MotionWriteEntry(member_id=member_id, payload=payload)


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


def read_material_package(workspace_root: Path, material_id: str) -> dict[str, Any]:
    """读素材包并解成对象（**公开入口** · 队形编辑写回复用它）。

    :param workspace_root: 工作区根目录
    :param material_id: 素材 id
    :returns: 包对象
    :raises MotionWriteError: 素材 id 不合法 / 包不在位 / 包不是 JSON 对象时
    """
    return _read_package(workspace_root, material_id)


def find_member_track(package: dict[str, Any], member_id: str) -> dict[str, Any]:
    """从包里找出某成员的轨（**公开入口** · 队形编辑写回复用它）。

    :param package: 包对象
    :param member_id: 成员 id
    :returns: 轨描述
    :raises MotionWriteError: 包里没有这个成员 / 该轨没有 data 路径时
    """
    return _find_track(package, member_id)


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


def _resolve_target(root: Path, member_id: str, relative: str) -> Path:
    """解算写回目标（**必须在 `<material>/motion/` 之内**）。

    ⚠️ **两道守卫**（审计 **BU4 · P2**）：
    ① **仍在素材目录内** → 否则 `motion_path_escape`（目录穿越）；
    ② **在 `motion/` 之内** → 否则 `motion_target_outside_motion_dir`
    （**授权凭证就住在素材目录的 `license/` 下** →
    只守①的话，**凭证会被裸二进制覆盖**且**端点返回 200**）。

    :param root: 素材目录
    :param member_id: 成员 id（诊断用）
    :param relative: 包内相对路径（`choreo.tracks[].data`）
    :returns: 目标文件（**绝对路径**）
    :raises MotionWriteError: 越出素材目录 / 不在 `motion/` 之内时
    """
    candidate = (root / relative).resolve()
    root_resolved = root.resolve()
    if candidate == root_resolved or root_resolved not in candidate.parents:
        raise _reject(
            WRITE_REASON_PATH_ESCAPE,
            f"成员 {member_id} 的运动数据路径越出素材目录：{relative}",
            status_code=400,
        )
    motion_root = (root / MOTION_DIR_NAME).resolve()
    if candidate == motion_root or not candidate.is_relative_to(motion_root):
        raise _reject(
            WRITE_REASON_TARGET_OUTSIDE_MOTION_DIR,
            f"成员 {member_id} 的运动数据路径不在素材的 {MOTION_DIR_NAME}/ 目录之内：{relative}"
            "（写回目标**只许**落在运动数据目录里 —— 否则**授权凭证**"
            "（license/ 下的凭证文件）会被裸二进制覆盖 · 审计 BU4）",
            status_code=400,
        )
    return candidate


def _validate_entries(
    package: dict[str, Any],
    entries: Sequence[MotionWriteEntry],
    root: Path,
) -> list[tuple[MotionWriteEntry, dict[str, Any], Path]]:
    """**先校验**这一批要写什么（成员存在 · 长度相符 · 路径合法）。

    ⚠️ **校验全过才允许动盘**：任何一条不合法 → **一个字节都不动**
    （校验不过 → 原文件保持原样）。

    :param package: 包对象
    :param entries: 要写的成员
    :param root: 素材目录（写回目标要**限定在它的 `motion/` 之内**）
    :returns: （条目 · 轨描述 · 目标路径）的列表
    :raises MotionWriteError: 批次为空 / 成员重复 / 成员不存在 / 长度不符 / 路径越界时
    """
    if not entries:
        raise _reject(
            WRITE_REASON_BATCH_EMPTY,
            "批量写回一个成员都没有 → 当场拒（空批次不做任何落盘）",
            status_code=400,
        )
    seen: set[str] = set()
    for entry in entries:
        if entry.member_id in seen:
            raise _reject(
                WRITE_REASON_DUPLICATE_MEMBER,
                f"批量写回里成员 {entry.member_id} 出现了多次"
                "（同一个成员写两次 = 两次结果互相覆盖 → 当场拒）",
                status_code=400,
            )
        seen.add(entry.member_id)
    validated: list[tuple[MotionWriteEntry, dict[str, Any], Path]] = []
    for entry in entries:
        track = _find_track(package, entry.member_id)
        expected = expected_motion_length(package, track)
        if len(entry.payload) != expected:
            raise _reject(
                WRITE_REASON_LENGTH_MISMATCH,
                f"成员 {entry.member_id} 的运动数据是 {len(entry.payload)} 字节，"
                f"与轨长不符（应为 {expected} 字节）→ 数据损坏，不落盘",
                status_code=400,
            )
        relative = track.get("data")
        if not isinstance(relative, str) or relative == "":
            raise _reject(
                WRITE_REASON_PACKAGE_INVALID,
                f"成员 {entry.member_id} 的轨没有 data 路径",
                status_code=500,
            )
        validated.append((entry, track, _resolve_target(root, entry.member_id, relative)))
    return validated


def _merge_registration(
    package: dict[str, Any], facing_overrides: Sequence[Mapping[str, Any]]
) -> dict[str, Any]:
    """把**朝向覆盖登记**合并进包（**只校验与合并，不落盘**）。

    ⚠️ **复用 `annotation_write.merge_annotations`**（**不另写一份校验**）：
    它逐条校验「成员存在 · 区间非空 · 原因在枚举内」，并做**整块替换**
    → **重做同一次批量写回不会重复登记**（登记是**替换**，不是**追加**）。

    ⚠️ **登记内容由前端算好**（core 的 `recordFacingOverride` 语义 · 审计 **BU3**）
    → 后端**不另算一套朝向**。

    :param package: 包对象
    :param facing_overrides: 新的**完整**登记列表
    :returns: 合并后的包
    :raises MotionWriteError: 登记不合法 / 合并后不合契约时
    """
    try:
        merged = annotation_write.merge_annotations(
            package, {"facing_overrides": list(facing_overrides)}
        )
    except annotation_write.AnnotationWriteError as exc:
        raise _reject(
            WRITE_REASON_REGISTRATION_REJECTED,
            f"朝向覆盖登记不合法：**二进制一个字节都没动** —— {exc}",
            status_code=400,
        ) from exc
    try:
        validate_package(merged)
    except AssembleError as exc:
        raise _reject(
            WRITE_REASON_REGISTRATION_REJECTED,
            f"合并登记后的素材包不满足 schema 契约：**二进制一个字节都没动** —— {exc}",
            status_code=422,
        ) from exc
    return merged


def _restore(staged: Sequence[StagedWrite]) -> list[str]:
    """把**已替换**的二进制恢复成替换前的样子（**回滚**）。

    ⚠️ **回滚走原子写**（`atomic_write_bytes`）→ 回滚本身**不会**把文件写成半截。
    ⚠️ **回滚失败不许静默** → 返回失败的描述（**空列表 = 全部恢复成功**）。

    :param staged: 已替换的写（`StagedWrite.previous` = 替换前的字节）
    :returns: 恢复失败的描述列表
    """
    problems: list[str] = []
    for item in reversed(staged):
        try:
            if item.previous is None:
                item.target.unlink(missing_ok=True)
            else:
                atomic_write_bytes(item.target, item.previous, tmp_dir=item.temporary.parent)
        except OSError as exc:
            problems.append(f"{item.target}：{exc}")
    return problems


def write_motion_batch(
    workspace_root: Path,
    material_id: str,
    entries: Sequence[MotionWriteEntry],
    *,
    facing_overrides: Sequence[Mapping[str, Any]] | None = None,
) -> MotionWriteResult:
    """**原子**地写回一批成员的运动数据（**可选**携带朝向覆盖登记）。

    ⚠️ **顺序**（审计 **BU2 / BU3 / BU4**）：
    ① **校验**（成员存在 · 长度相符 · 目标在 `motion/` 之内 · 登记合法）→ 不合**一个字节都不动**；
    ② **落临时文件**（全部落成才继续）→ 任一失败 → **一个都没替换**；
    ③ **逐个替换** → 中途失败 → **回滚已替换的那些**（回滚走原子写）；
    ④ **原子写 `package.json`**（带登记时）→ 写失败 → **回滚二进制**。

    ⚠️ **要么全成、要么全不成** → 素材**不会**停在「半改状态」
    → 界面**如实汇报**（失败时正文里写明「已全部回滚，没有任何成员被改动」）。

    :param workspace_root: 工作区根目录
    :param material_id: 素材 id（**路径由它推导** —— 客户端不能指定路径）
    :param entries: 要写的成员（**同一成员不许出现两次**）
    :param facing_overrides: **新的完整**朝向覆盖登记（`None` = 这次不登记）
    :returns: 写回结果
    :raises MotionWriteError: 校验不过 / 写盘失败 / 登记不合法时
    """
    package = _read_package(workspace_root, material_id)
    root = material_dir(workspace_root, material_id)
    validated = _validate_entries(package, entries, root)
    # ⚠️ **登记先合并、先校验**（审计 **BU3**）：登记不合法 → **二进制一个字节都不动**。
    merged: dict[str, Any] | None = None
    if facing_overrides is not None:
        merged = _merge_registration(package, facing_overrides)

    staged: list[StagedWrite] = []
    try:
        for entry, _track, target in validated:
            staged.append(stage_bytes(target, entry.payload, tmp_dir=tmp_dir(workspace_root)))
    except OSError as exc:
        leftovers = discard_staged_writes(staged)
        detail = f"运动数据的临时文件写盘失败，**原文件保持原样**：{exc}"
        if leftovers:
            detail += f"；**临时文件残留（需人工清理）**：{leftovers}"
        raise _reject(WRITE_REASON_WRITE_FAILED, detail, status_code=500) from exc

    try:
        commit_staged_writes(staged)
    except OSError as exc:
        leftovers = discard_staged_writes(staged)
        detail = (
            f"运动数据写盘失败，**已回滚（没有任何成员被改动）**：{exc}"
            "（批量写回是原子的 · 审计 BU2）"
        )
        if leftovers:
            detail += f"；**临时文件残留（需人工清理）**：{leftovers}"
        raise _reject(WRITE_REASON_WRITE_FAILED, detail, status_code=500) from exc

    if merged is not None:
        package_path = root / PACKAGE_FILE_NAME
        try:
            atomic_write_bytes(
                package_path,
                package_bytes(merged),
                tmp_dir=tmp_dir(workspace_root),
            )
        except OSError as exc:
            problems = _restore(staged)
            detail = (
                f"素材包写盘失败，**二进制已回滚（没有任何成员被改动）**：{exc}"
                "（登记与写回是同一个请求 → 数据与登记**不会**分叉 · 审计 BU3）"
            )
            if problems:
                detail += f"；⚠️ **回滚不完整** → {problems}（需要人工核对）"
            raise _reject(WRITE_REASON_WRITE_FAILED, detail, status_code=500) from exc

    results = tuple(
        {
            "member_id": entry.member_id,
            "data": str(track.get("data")),
            "bytes": len(entry.payload),
        }
        for entry, track, _target in validated
    )
    return MotionWriteResult(
        members=results,
        facing_overrides=len(facing_overrides) if facing_overrides is not None else 0,
        package_updated=merged is not None,
    )


def write_motion_bytes(
    workspace_root: Path, material_id: str, member_id: str, payload: bytes
) -> str:
    """把某成员的运动二进制**原子**落盘（**长度必须与轨长相符**）。

    ⚠️ **顺序**：读包 → 找成员 → **核长度** → 解算路径 → **原子写**
    → 长度不符时**原文件一个字节都不动**（连临时文件都不会留下）。

    ⚠️ **它是 `write_motion_batch` 的单成员 specialization**（**一条落盘路径**）
    → 不带登记（**登记必须走批量端点** · 审计 **BU3**：登记与写回**同一请求**）。

    :param workspace_root: 工作区根目录
    :param material_id: 素材 id（**路径由它推导** —— 客户端不能指定路径）
    :param member_id: 成员 id（**必须在包内 `choreo.tracks[]` 里**）
    :param payload: 新的轨数据字节
    :returns: 写到的**包内相对路径**
    :raises MotionWriteError: 素材 / 成员不存在、长度不符、路径越界、写盘失败时
    """
    result = write_motion_batch(
        workspace_root,
        material_id,
        [MotionWriteEntry(member_id=member_id, payload=payload)],
    )
    first = result.members[0]
    return str(first["data"])
