"""**标注写回**（实施计划 **T23** · 标注台）—— 把工具端的标注改动**合并**进素材包。

⚠️ **写回的目标只有一处**：素材自己的 package.json
（workspace/materials/<material_id>/package.json）——
**不许新建旁路文件**（另建一份 annotations.json → 导出（T27）读包时**看不到**这些标注
→ 白标一场，且**不报错**）。

⚠️ **合并语义**：请求体是一份 **patch 文档**；
**列出的键整块替换**对应的那一块（**没列的键原样保留**）。
为什么是「整块替换」而不是「逐项合并」：
数组的**删除**（「取消招牌动作」「删掉一个 cue」）在逐项合并的口径下**没法表达**
→ 整块替换是唯一能把删除也表达出来的口径 → **一处规则**。

⚠️ **合并后必须过 schema 校验**：复用 pipeline.assemble.validate_package
（**与 schema 同源**的生成物）→ **不另写一份校验**。
校验不过 → **不落盘** + 明确的拒因码。

⚠️ **路径只由后端按素材 id 推导**（客户端**不能**指定路径）
→ 目录穿越在后端就被拒（pipeline.store.material_dir 会校验 id 并阻断穿越）。

⚠️ **帧号口径**：包里的时间量一律是**秒**；
「全局帧号 ↔ 秒」的换算在共享层（frameAt）与 core 的朝向原语里各有一处，
**本模块不做帧号换算**（只搬秒）。
"""

from __future__ import annotations

import contextlib
import copy
import json
import math
import os
import tempfile
from collections.abc import Mapping
from pathlib import Path
from typing import Any, Final, get_args

from pipeline.assemble import PACKAGE_FILE_NAME, AssembleError, package_bytes, validate_package
from pipeline.generated.material_models import Section
from pipeline.store import InvalidIdentifierError, PathEscapeError, material_dir

__all__ = [
    "ALLOWED_PATCH_FIELDS",
    "WRITE_REASON_INCONSISTENT",
    "WRITE_REASON_INVALID_PAYLOAD",
    "WRITE_REASON_MATERIAL_NOT_FOUND",
    "WRITE_REASON_PACKAGE_MISSING",
    "WRITE_REASON_PACKAGE_REJECTED",
    "WRITE_REASON_UNKNOWN_FIELD",
    "WRITE_REASON_WRITE_FAILED",
    "AnnotationWriteError",
    "merge_annotations",
    "section_labels",
    "write_annotations",
]

#: **素材不存在**（库里没有这一行）。
WRITE_REASON_MATERIAL_NOT_FOUND: Final[str] = "material_not_found"
#: **素材包不在位**（登记了素材但还没组包）。
WRITE_REASON_PACKAGE_MISSING: Final[str] = "material_package_missing"
#: **请求体里有不认识的键**（拼错字段名 → 静默丢掉 → **不报错**）。
WRITE_REASON_UNKNOWN_FIELD: Final[str] = "annotations_unknown_field"
#: **请求体本身不合法**（不是对象 / 类型不对 / 越界 / 非单调）。
WRITE_REASON_INVALID_PAYLOAD: Final[str] = "annotations_invalid_payload"
#: **请求体内部自相矛盾**（拍序号越界 / downbeat 不在拍点里 / 成员不存在 …）。
WRITE_REASON_INCONSISTENT: Final[str] = "annotations_inconsistent"
#: **合并后的包不满足 schema 契约** → **不落盘**。
WRITE_REASON_PACKAGE_REJECTED: Final[str] = "annotations_package_rejected"
#: **写盘失败**（IO 故障 / 权限 / 磁盘满）→ **原文件保持原样**（原子写）。
#: ⚠️ **为什么要有这一条**：以前写盘失败是**裸 500**（无拒因码）→ 前端**分流不了**
#:   （审计 **BS1 · P2**：「500 无拒因码」→ 用户只看到一句「Internal Server Error」）。
WRITE_REASON_WRITE_FAILED: Final[str] = "annotations_write_failed"

#: **patch 文档允许的键**（**多一个就拒** —— 拼错的字段名不许被静默丢掉）。
ALLOWED_PATCH_FIELDS: Final[frozenset[str]] = frozenset(
    {
        "beats",
        "downbeats",
        "eight_counts",
        "sections",
        "point_part",
        "cues",
        "facing_overrides",
        "formation_events",
    }
)


def _fsync(handle: int) -> None:
    """把一个文件描述符的内容**刷到盘**。

    ⚠️ **为什么单列一个函数**：它是**故障注入的接缝** —— 测试要能模拟
    「写了一半刷盘失败」这一真实故障（审计 **BS1** 的探针形态）。

    :param handle 文件描述符
    :raises OSError: 刷盘失败时
    """
    os.fsync(handle)


def _replace(source: Path, target: Path) -> None:
    """**原子替换**一个文件（同文件系统内）。

    ⚠️ **为什么单列一个函数**：它是**故障注入的接缝** —— 测试要能模拟
    「数据已落临时文件、替换这一步失败」（审计 **BS1** 的探针形态）。

    :param source 源文件（临时文件）
    :param target 目标文件（被替换的那个）
    :raises OSError: 替换失败时
    """
    os.replace(source, target)


def _fsync_directory(directory: Path) -> None:
    """把**目录项**刷到盘（POSIX 才有意义 · Windows 上失败就忽略）。

    ⚠️ **为什么**：文件内容刷了盘、但**目录项**没刷 → 断电后**重命名可能丢失**
    → 「原子替换」的**持久性**那一半。

    :param directory 目录
    """
    try:
        handle = os.open(directory, os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(handle)
    except OSError:
        return
    finally:
        os.close(handle)


def _atomic_write_bytes(path: Path, payload: bytes) -> None:
    """**原子**地写一个文件（同目录临时文件 → fsync → 原子替换）。

    ⚠️ **为什么不用** path.write_bytes()：**直接写会截断原文件** ——
      写到一半失败 → 原文件变成**半截** → 该素材包**此后解析全废**
      （且报错**无拒因码**）→ 审计 **BS1 · P2**。

    ⚠️ **三条纪律**：
      ① **临时文件必须在同目录** → 才在**同一文件系统**上 → os.replace 才是原子的；
      ② **先 fsync 再替换** → 替换前内容已落盘；
      ③ **临时文件必清理**（成功时它已被替换掉 · 失败时在 finally 里删掉）
      → 不许在素材目录里留半截文件。

    :param path 目标文件
    :param payload 要写的字节
    :raises OSError: 写盘 / 刷盘 / 替换失败时
    """
    directory = path.parent
    try:
        original_mode = path.stat().st_mode & 0o777
    except OSError:
        original_mode = None
    handle, temporary_name = tempfile.mkstemp(dir=directory, prefix=path.name + ".", suffix=".tmp")
    os.close(handle)
    temporary: Path | None = Path(temporary_name)
    try:
        # ⚠️ **临时文件也走 Path.write_bytes**（不是 os.write）：
        #   故障注入的探针打在这个调用面上（审计 **BS1** 的原探针形态）
        #   → 换成别的写法就「测不到真正的故障点」了。
        temporary.write_bytes(payload)
        with temporary.open("r+b") as stream:
            stream.flush()
            _fsync(stream.fileno())
        if original_mode is not None:
            with contextlib.suppress(OSError):
                os.chmod(temporary, original_mode)
        _replace(temporary, path)
        temporary = None
    finally:
        if temporary is not None:
            with contextlib.suppress(OSError):
                temporary.unlink()
    _fsync_directory(directory)


def section_labels() -> tuple[str, ...]:
    """**段落标签的取值机**（**从生成物推导** —— schema 是唯一真相源）。

    ⚠️ **为什么不写死一份**：写死 = **两处各说各话**（schema 改了这里没改）
    → 界面能选、后端不认（**不报错**）。
    → 这里从**由 schema 生成的 Pydantic 模型**里取 Literal 的取值
    → schema 一改，这里自动跟着改（**一处口径**）。

    :returns: 段落标签（按 schema 里的顺序）
    """
    return get_args(Section.model_fields["label"].annotation)


#: **提示点类型**（同 schema）。
_CUE_TYPES: Final[tuple[str, ...]] = ("count_in", "cue")

#: **队形变化点的类型**（同 schema；v1 只有一种）。
_FORMATION_EVENT_TYPES: Final[tuple[str, ...]] = ("formation_change",)

#: **朝向覆盖原因**（同 schema）。
_FACING_REASONS: Final[tuple[str, ...]] = ("manual_flip", "manual_point", "temporal_disambig")


class AnnotationWriteError(Exception):
    """标注写回的失败（**带机器可读的拒因码**）。

    ⚠️ **为什么带码**：前端要**按码分流**（「素材没了」与「你写坏了」是两件事）
    → 只给一句中文措辞 → 改文案就**静默打断**分流（审计 **BK3** 的同款口径）。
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


def _reject(reason: str, detail: str, *, status_code: int = 400) -> AnnotationWriteError:
    """造一条写回失败（**省掉每个 raise 的重复参数**）。

    :param reason: 拒因码
    :param detail: 诊断正文
    :param status_code: HTTP 状态码
    :returns: 异常实例
    """
    return AnnotationWriteError(reason, detail, status_code=status_code)


def _number(value: Any, where: str) -> float:
    """把一个值读成**有限数**（**不是有限数就拒**）。

    :param value: 待读的值
    :param where: 字段路径（诊断用）
    :returns: 数值
    :raises AnnotationWriteError: 不是有限数时
    """
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise _reject(WRITE_REASON_INVALID_PAYLOAD, f"{where} 必须是数值，实得 {value!r}")
    number = float(value)
    if not math.isfinite(number):
        raise _reject(WRITE_REASON_INVALID_PAYLOAD, f"{where} 必须是有限数，实得 {value!r}")
    return number


def _object(value: Any, where: str) -> dict[str, Any]:
    """把一个值读成**对象**。

    :param value: 待读的值
    :param where: 字段路径（诊断用）
    :returns: 对象
    :raises AnnotationWriteError: 不是对象时
    """
    if not isinstance(value, dict):
        raise _reject(WRITE_REASON_INVALID_PAYLOAD, f"{where} 必须是对象，实得 {value!r}")
    return value


def _list(value: Any, where: str) -> list[Any]:
    """把一个值读成**数组**。

    :param value: 待读的值
    :param where: 字段路径（诊断用）
    :returns: 数组
    :raises AnnotationWriteError: 不是数组时
    """
    if not isinstance(value, list):
        raise _reject(WRITE_REASON_INVALID_PAYLOAD, f"{where} 必须是数组，实得 {value!r}")
    return value


def _strictly_ascending(times: list[float], where: str) -> None:
    """验一组时间**严格升序**（**重复拍时间也算非升序** —— 审计 X5 裁决 A）。

    :param times: 时间数组
    :param where: 字段路径（诊断用）
    :raises AnnotationWriteError: 非严格升序时
    """
    for index in range(1, len(times)):
        if times[index] <= times[index - 1]:
            raise _reject(
                WRITE_REASON_INVALID_PAYLOAD,
                f"{where} 必须严格升序，第 {index} 项 {times[index]}"
                f" 不大于前一项 {times[index - 1]}",
            )


def _non_negative(value: Any, where: str) -> float:
    """读一个**非负**的秒数。

    :param value: 待读的值
    :param where: 字段路径（诊断用）
    :returns: 数值
    :raises AnnotationWriteError: 不是数值 / 为负时
    """
    number = _number(value, where)
    if number < 0:
        raise _reject(WRITE_REASON_INVALID_PAYLOAD, f"{where} 不得为负，实得 {number}")
    return number


def _validate_beats(value: Any) -> list[float]:
    """验**拍点**数组（严格升序 · 至少一项 · 非负）。

    :param value: 请求体里的那一块
    :returns: 拍点时间（秒）
    :raises AnnotationWriteError: 不合法时
    """
    items = _list(value, "beats")
    if len(items) == 0:
        raise _reject(
            WRITE_REASON_INVALID_PAYLOAD, "beats 至少要有 1 项（审计 S4：空网格自相矛盾）"
        )
    times = [_non_negative(item, f"beats[{index}]") for index, item in enumerate(items)]
    _strictly_ascending(times, "beats")
    return times


def _validate_downbeats(value: Any, beats: list[float]) -> list[float]:
    """验**强拍**数组（非负 · 至少一项 · **每一项都是拍点里的一项**）。

    ⚠️ **⑫ 落成硬校验**：它是**写入侧的 sanity check**（正常写入时恒成立）
    → 写进来却不是拍点 → 说明写侧坏了 → **当场拒**，不写进包。

    :param value: 请求体里的那一块
    :param beats: 拍点时间（秒）
    :returns: 强拍时间（秒）
    :raises AnnotationWriteError: 不合法时
    """
    items = _list(value, "downbeats")
    if len(items) == 0:
        raise _reject(WRITE_REASON_INVALID_PAYLOAD, "downbeats 至少要有 1 项（8 拍成组的锚点）")
    times = [_non_negative(item, f"downbeats[{index}]") for index, item in enumerate(items)]
    for index, moment in enumerate(times):
        if moment not in beats:
            raise _reject(
                WRITE_REASON_INCONSISTENT,
                f"downbeats[{index}] = {moment} 不是 beats[] 中的一项（⑫：落包的是吸附后的拍时间）",
            )
    return times


def _validate_eight_counts(value: Any, beats: list[float]) -> list[dict[str, Any]]:
    """验**8 拍组**数组（编号 ≥ 1 且递增 · 拍序号在范围内 · 区间非空）。

    ⚠️ **不校验 start / end 与 beats 的一致性**：schema 写死了
    「该关系**由 beat_start / beat_end 蕴含，不单独校验**」→ **不另立口径**。

    :param value: 请求体里的那一块
    :param beats: 拍点时间（秒）
    :returns: 8 拍组（包内字段名）
    :raises AnnotationWriteError: 不合法时
    """
    items = _list(value, "eight_counts")
    groups: list[dict[str, Any]] = []
    previous_index = 0
    for position, item in enumerate(items):
        where = f"eight_counts[{position}]"
        record = _object(item, where)
        unknown = set(record) - {"index", "start", "end", "beat_start", "beat_end", "label"}
        if unknown:
            raise _reject(
                WRITE_REASON_INVALID_PAYLOAD,
                f"{where} 有不认识的字段：{sorted(unknown)}",
            )
        index_value = record.get("index")
        if isinstance(index_value, bool) or not isinstance(index_value, int):
            raise _reject(WRITE_REASON_INVALID_PAYLOAD, f"{where}.index 必须是整数")
        if index_value < 1:
            raise _reject(WRITE_REASON_INVALID_PAYLOAD, f"{where}.index 不得小于 1")
        if groups and index_value <= previous_index:
            raise _reject(
                WRITE_REASON_INVALID_PAYLOAD,
                f"{where}.index = {index_value} 必须大于上一组的 {previous_index}"
                "（R11：编号只增不减、不重排）",
            )
        previous_index = index_value
        start = _non_negative(record.get("start"), f"{where}.start")
        end = _non_negative(record.get("end"), f"{where}.end")
        if end <= start:
            raise _reject(WRITE_REASON_INVALID_PAYLOAD, f"{where}.end 必须大于 start")
        beat_start = record.get("beat_start")
        beat_end = record.get("beat_end")
        for name, number in (("beat_start", beat_start), ("beat_end", beat_end)):
            if isinstance(number, bool) or not isinstance(number, int):
                raise _reject(WRITE_REASON_INVALID_PAYLOAD, f"{where}.{name} 必须是整数")
        if beat_start < 0 or beat_end < beat_start:
            raise _reject(
                WRITE_REASON_INVALID_PAYLOAD,
                f"{where} 的拍序号区间非法：[{beat_start}, {beat_end}]",
            )
        if beat_end >= len(beats):
            raise _reject(
                WRITE_REASON_INCONSISTENT,
                f"{where}.beat_end = {beat_end} 越界（拍点共 {len(beats)} 项 · ⑩）",
            )
        group: dict[str, Any] = {
            "index": index_value,
            "start": start,
            "end": end,
            "beat_start": beat_start,
            "beat_end": beat_end,
        }
        label = record.get("label")
        if isinstance(label, str):
            group["label"] = label
        groups.append(group)
    return groups


def _validate_sections(value: Any) -> list[dict[str, Any]]:
    """验**段落**数组（标签在枚举内 · 区间非空）。

    :param value: 请求体里的那一块
    :returns: 段落（包内字段名）
    :raises AnnotationWriteError: 不合法时
    """
    items = _list(value, "sections")
    sections: list[dict[str, Any]] = []
    for position, item in enumerate(items):
        where = f"sections[{position}]"
        record = _object(item, where)
        unknown = set(record) - {"label", "name", "start", "end"}
        if unknown:
            raise _reject(
                WRITE_REASON_INVALID_PAYLOAD, f"{where} 有不认识的字段：{sorted(unknown)}"
            )
        label = record.get("label")
        if not isinstance(label, str) or label not in section_labels():
            raise _reject(
                WRITE_REASON_INVALID_PAYLOAD,
                f"{where}.label = {label!r} 不在枚举内（取值：{list(section_labels())}）",
            )
        start = _non_negative(record.get("start"), f"{where}.start")
        end = _non_negative(record.get("end"), f"{where}.end")
        if end <= start:
            raise _reject(WRITE_REASON_INVALID_PAYLOAD, f"{where}.end 必须大于 start")
        section: dict[str, Any] = {"label": label, "start": start, "end": end}
        name = record.get("name")
        if isinstance(name, str):
            section["name"] = name
        sections.append(section)
    return sections


def _validate_point_part(value: Any) -> dict[str, Any] | None:
    """验**招牌动作区间**（区间非空；null = 取消）。

    :param value: 请求体里的那一块
    :returns: 区间（None = 取消）
    :raises AnnotationWriteError: 不合法时
    """
    if value is None:
        return None
    record = _object(value, "point_part")
    unknown = set(record) - {"start", "end"}
    if unknown:
        raise _reject(WRITE_REASON_INVALID_PAYLOAD, f"point_part 有不认识的字段：{sorted(unknown)}")
    start = _non_negative(record.get("start"), "point_part.start")
    end = _non_negative(record.get("end"), "point_part.end")
    if end <= start:
        raise _reject(WRITE_REASON_INVALID_PAYLOAD, "point_part.end 必须大于 start")
    return {"start": start, "end": end}


def _validate_cues(value: Any) -> list[dict[str, Any]]:
    """验**提示点**数组（类型在枚举内 · 时刻非负）。

    :param value: 请求体里的那一块
    :returns: 提示点（包内字段名）
    :raises AnnotationWriteError: 不合法时
    """
    items = _list(value, "cues")
    cues: list[dict[str, Any]] = []
    for position, item in enumerate(items):
        where = f"cues[{position}]"
        record = _object(item, where)
        unknown = set(record) - {"t", "type", "note"}
        if unknown:
            raise _reject(
                WRITE_REASON_INVALID_PAYLOAD, f"{where} 有不认识的字段：{sorted(unknown)}"
            )
        moment = _non_negative(record.get("t"), f"{where}.t")
        cue_type = record.get("type")
        if not isinstance(cue_type, str) or cue_type not in _CUE_TYPES:
            raise _reject(
                WRITE_REASON_INVALID_PAYLOAD,
                f"{where}.type = {cue_type!r} 不在枚举内（取值：{list(_CUE_TYPES)}）",
            )
        cue: dict[str, Any] = {"t": moment, "type": cue_type}
        note = record.get("note")
        if isinstance(note, str):
            cue["note"] = note
        cues.append(cue)
    return cues


def _validate_facing_overrides(value: Any, member_ids: set[str]) -> list[dict[str, Any]]:
    """验**朝向覆盖**数组（成员必须存在 · 区间非空 · 原因在枚举内）。

    :param value: 请求体里的那一块
    :param member_ids: 包里已有的成员 id
    :returns: 覆盖记录（包内字段名）
    :raises AnnotationWriteError: 不合法时
    """
    items = _list(value, "facing_overrides")
    records: list[dict[str, Any]] = []
    for position, item in enumerate(items):
        where = f"facing_overrides[{position}]"
        record = _object(item, where)
        unknown = set(record) - {"member_id", "start", "end", "reason"}
        if unknown:
            raise _reject(
                WRITE_REASON_INVALID_PAYLOAD, f"{where} 有不认识的字段：{sorted(unknown)}"
            )
        member_id = record.get("member_id")
        if not isinstance(member_id, str) or member_id == "":
            raise _reject(WRITE_REASON_INVALID_PAYLOAD, f"{where}.member_id 必须是非空字符串")
        if member_id not in member_ids:
            raise _reject(
                WRITE_REASON_INCONSISTENT,
                f"{where}.member_id = {member_id!r} 不在包里的成员里（{sorted(member_ids)}）",
            )
        start = _non_negative(record.get("start"), f"{where}.start")
        end = _non_negative(record.get("end"), f"{where}.end")
        if end <= start:
            raise _reject(
                WRITE_REASON_INVALID_PAYLOAD, f"{where}.end 必须大于 start（零长度区间被拒）"
            )
        reason = record.get("reason")
        if not isinstance(reason, str) or reason not in _FACING_REASONS:
            raise _reject(
                WRITE_REASON_INVALID_PAYLOAD,
                f"{where}.reason = {reason!r} 不在枚举内（取值：{list(_FACING_REASONS)}）",
            )
        records.append({"member_id": member_id, "start": start, "end": end, "reason": reason})
    return records


def _validate_formation_events(value: Any) -> list[dict[str, Any]]:
    """验**队形变化点**数组（类型在枚举内 · 时刻非负）。

    :param value: 请求体里的那一块
    :returns: 队形变化点（包内字段名）
    :raises AnnotationWriteError: 不合法时
    """
    items = _list(value, "formation_events")
    events: list[dict[str, Any]] = []
    for position, item in enumerate(items):
        where = f"formation_events[{position}]"
        record = _object(item, where)
        unknown = set(record) - {"t", "type", "note"}
        if unknown:
            raise _reject(
                WRITE_REASON_INVALID_PAYLOAD, f"{where} 有不认识的字段：{sorted(unknown)}"
            )
        moment = _non_negative(record.get("t"), f"{where}.t")
        event_type = record.get("type")
        if not isinstance(event_type, str) or event_type not in _FORMATION_EVENT_TYPES:
            raise _reject(
                WRITE_REASON_INVALID_PAYLOAD,
                f"{where}.type = {event_type!r} 不在枚举内（取值：{list(_FORMATION_EVENT_TYPES)}）",
            )
        event: dict[str, Any] = {"t": moment, "type": event_type}
        note = record.get("note")
        if isinstance(note, str):
            event["note"] = note
        events.append(event)
    return events


def _member_ids(package: Mapping[str, Any]) -> set[str]:
    """包里已有的**成员 id**（用于校验朝向覆盖指向谁）。

    :param package: 包对象
    :returns: 成员 id 集合
    """
    choreo = package.get("choreo")
    tracks = choreo.get("tracks") if isinstance(choreo, dict) else None
    if not isinstance(tracks, list):
        return set()
    ids: set[str] = set()
    for track in tracks:
        if isinstance(track, dict):
            member_id = track.get("member_id")
            if isinstance(member_id, str):
                ids.add(member_id)
    return ids


def _container(package: dict[str, Any], key: str) -> dict[str, Any]:
    """取（或建）包里的一个**对象块**（beats / annotations / choreo）。

    :param package: 包对象（**就地改**）
    :param key: 块名
    :returns: 块对象
    """
    existing = package.get(key)
    if isinstance(existing, dict):
        return existing
    created: dict[str, Any] = {}
    package[key] = created
    return created


def _current_beats(beats_block: Mapping[str, Any]) -> list[float]:
    """包**当前**的拍点数组（用于校验依赖它的那些块）。

    :param beats_block: 包的 beats 块
    :returns: 拍点时间（秒）
    :raises AnnotationWriteError: 包里没有拍点时
    """
    raw = beats_block.get("beats")
    if not isinstance(raw, list) or not raw:
        raise _reject(WRITE_REASON_INVALID_PAYLOAD, "素材包里没有 beats[]（无法校验依赖它的块）")
    return [_number(item, "beats[]") for item in raw]


def merge_annotations(package: Mapping[str, Any], patch: Mapping[str, Any]) -> dict[str, Any]:
    """把一份 **patch 文档**合并进包（**纯函数** · 不落盘）。

    ⚠️ **列出的键整块替换**；没列的键**原样保留**。
    ⚠️ **不改原包**（深拷贝后改）→ 调用方手里的包不被就地改坏。

    :param package: 原包
    :param patch: patch 文档（**键名见 ALLOWED_PATCH_FIELDS**）
    :returns: 合并后的包
    :raises AnnotationWriteError: 请求体不合法时
    """
    if not isinstance(patch, dict):
        raise _reject(WRITE_REASON_INVALID_PAYLOAD, "请求体必须是 JSON 对象")
    unknown = sorted(set(patch) - ALLOWED_PATCH_FIELDS)
    if unknown:
        raise _reject(
            WRITE_REASON_UNKNOWN_FIELD,
            f"请求体里有不认识的键：{unknown}（允许的键：{sorted(ALLOWED_PATCH_FIELDS)}）",
        )
    merged = copy.deepcopy(dict(package))
    beats_block = _container(merged, "beats")
    annotations_block = _container(merged, "annotations")
    choreo_block = _container(merged, "choreo")

    beats: list[float] | None = None
    if "beats" in patch:
        beats = _validate_beats(patch["beats"])
        beats_block["beats"] = beats
    if "downbeats" in patch:
        source_beats = beats if beats is not None else _current_beats(beats_block)
        beats_block["downbeats"] = _validate_downbeats(patch["downbeats"], source_beats)
    if "eight_counts" in patch:
        source_beats = beats if beats is not None else _current_beats(beats_block)
        beats_block["eight_counts"] = _validate_eight_counts(patch["eight_counts"], source_beats)
    if "sections" in patch:
        annotations_block["sections"] = _validate_sections(patch["sections"])
    if "point_part" in patch:
        point_part = _validate_point_part(patch["point_part"])
        if point_part is None:
            annotations_block.pop("point_part", None)
        else:
            annotations_block["point_part"] = point_part
    if "cues" in patch:
        annotations_block["cues"] = _validate_cues(patch["cues"])
    if "facing_overrides" in patch:
        annotations_block["facing_overrides"] = _validate_facing_overrides(
            patch["facing_overrides"], _member_ids(merged)
        )
    if "formation_events" in patch:
        choreo_block["formation_events"] = _validate_formation_events(patch["formation_events"])
    return merged


def write_annotations(
    workspace_root: Path, material_id: str, patch: Mapping[str, Any]
) -> dict[str, Any]:
    """把标注改动**合并进素材包并落盘**（**校验不过就不落盘**）。

    ⚠️ **顺序**：读包 → 合并 → **过 schema 校验** → 才写盘
    → 校验不过时**包还是原来那份**（不留下半成品）。

    :param workspace_root: 工作区根目录
    :param material_id: 素材 id（**路径由它推导** —— 客户端不能指定路径）
    :param patch: patch 文档
    :returns: 合并后的包
    :raises AnnotationWriteError: 素材 / 包不在位、请求体不合法、合并后不合契约时
    """
    try:
        root = material_dir(workspace_root, material_id)
    except (InvalidIdentifierError, PathEscapeError) as exc:
        raise _reject(WRITE_REASON_MATERIAL_NOT_FOUND, str(exc)) from exc
    package_path = root / PACKAGE_FILE_NAME
    if not package_path.is_file():
        raise _reject(
            WRITE_REASON_PACKAGE_MISSING,
            f"素材 {material_id} 的素材包不在位：{package_path}（还没组包？）",
            status_code=404,
        )
    try:
        original = json.loads(package_path.read_bytes().decode("utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise _reject(
            WRITE_REASON_PACKAGE_MISSING,
            f"素材 {material_id} 的素材包读不出来：{exc}",
            status_code=404,
        ) from exc
    if not isinstance(original, dict):
        raise _reject(
            WRITE_REASON_PACKAGE_MISSING,
            f"素材 {material_id} 的素材包不是 JSON 对象",
            status_code=404,
        )
    merged = merge_annotations(original, patch)
    try:
        validate_package(merged)
    except AssembleError as exc:
        raise _reject(
            WRITE_REASON_PACKAGE_REJECTED,
            f"合并后的素材包不满足 schema 契约，**没有落盘**：{exc}",
            status_code=422,
        ) from exc
    payload = package_bytes(merged)
    try:
        _atomic_write_bytes(package_path, payload)
    except Exception as exc:
        # ⚠️ **写盘失败必须带拒因码**（审计 **BS1 · P2**）：以前这里是裸 500
        #   （无拒因码）→ 前端分流不了 → 且原文件已被截断。
        #   现在：**原文件保持原样**（原子写）→ 素材包**没有**被写坏。
        raise _reject(
            WRITE_REASON_WRITE_FAILED,
            f"素材 {material_id} 的素材包写盘失败，**原文件保持原样**：{exc}",
            status_code=500,
        ) from exc
    return merged
