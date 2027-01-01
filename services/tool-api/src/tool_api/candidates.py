"""**候选标注的确认闭环**（实施计划 **T26** · 阶段 ⑦ · 候选抽屉）。

⚠️ **候选 ≠ 权威值**：本模块处理的每一条都是「**机器给候选，人只确认**」
→ **接受是人的动作**（`AGENTS.md` §7.2：发布前人工确认 · 候选**不许**自动变成正式标注）。

⚠️ **落点** = `materials/<material_id>/candidates.json`
  （**组包成功时**由 worker 从 `jobs/<job_id>/candidates.json` **复制**过来 ——
  `jobs/` **用完即删** → 不复制的话素材审完后候选就没了 → 抽屉**恒空**）。
  · **不进包**（`package.json` 里**没有**这个键 · schema 是 `additionalProperties: false`）
    → **契约零变化**（`schema_version` 仍为 1）；
  · **不进 CDN 上传清单**（发布清单是固定的那几项）；
  · **不含任何媒体**（R7）；
  · **路径只由后端按素材 id 推导**（客户端**不能**指定路径 → 目录穿越在后端就被拒）。

⚠️ **写回一律复用 T23 那条通道**（`annotation_write.write_annotations`）
  → **合并**进 `package.json` · **复用** `pipeline.assemble.validate_package` · **校验不过不落盘**。

⚠️ **按类别分别对待**（**不许一刀切**）：

· `formation_change` → `choreo.formation_events[]`
  （包内**唯一**合法位置 —— schema 的 `annotations` 是 `additionalProperties: false`
  → 写 `annotations.formation_events` **会被 schema 当场拒**）；
· `facing_block` → `annotations.cues[]`
  （⚠️ **不是** `annotations.sections[]` —— AX1：`facing_block` 只说
  「朝向了哪个 8 点方位」，**不许**写成歌曲段落边界）；
· `eight_count` → `beats.eight_counts[]`
  （**先查** `annotation_write.ALLOWED_PATCH_FIELDS` 是否含 **`eight_counts`**
  → **含** → 走 **beats 块**的写回通道；**不含** → **只标记已处理**
  （**不写包**）并**如实登记**原因）；
  ⚠️ **存在性守卫查的键 = 真正写回用的键**（**`eight_counts`** · 审计 **BZ6 · P3**）
  → 查 `beats` 的话那个键**恒在**允许集里 → 兜底分支**永远不触发**（死代码）
  → 「不含 → 只标记已处理、**不写包**」这条规格**根本没有分支** → 行为与规格**分叉且不报错**；
· `low_confidence` → **没有写回落点**
  （那只是「去修」的提示 → 接受 = **标记已处理**（**不写包**））。

⚠️ **人工耗时统计**（计划 §10.3 的验收指标）：每次**接受 / 拒绝**都记一次耗时
  → 落**该条候选的记录上**（`decided_at` / `elapsed_ms`）→ **不新建表**
  （`job_logs` 属 **T20-B1** · 本棒**不碰**）。
"""

from __future__ import annotations

import json
import math
import threading
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any, Final

from pipeline.candidates import (
    CANDIDATE_EIGHT_COUNT,
    CANDIDATE_FACING_BLOCK,
    CANDIDATE_FORMATION_CHANGE,
    CANDIDATE_KINDS,
    CANDIDATE_LOW_CONFIDENCE,
    CANDIDATE_STATUS,
)
from pipeline.store import InvalidIdentifierError, PathEscapeError, material_dir

from . import annotation_write

__all__ = [
    "CANDIDATES_FILENAME",
    "DECISIONS",
    "DECISION_ACCEPT",
    "DECISION_ACCEPT_EDITED",
    "DECISION_REJECT",
    "CandidateError",
    "candidate_edit_keys",
    "candidate_id",
    "candidate_kinds",
    "decide_candidate",
    "list_candidates",
    "read_store",
]

#: 候选记录的文件名（**素材目录内** · **不进包** · **不进 CDN**）。
CANDIDATES_FILENAME: Final[str] = "candidates.json"

#: **接受**（按候选原值写回）。
DECISION_ACCEPT: Final[str] = "accept"
#: **改后接受**（按人工改过的值写回）。
DECISION_ACCEPT_EDITED: Final[str] = "accept_edited"
#: **拒绝**（**不写包** · 记进 `rejected` 列表 → **不许**下次又冒出来）。
DECISION_REJECT: Final[str] = "reject"

#: **决策的取值机**。
DECISIONS: Final[tuple[str, ...]] = (
    DECISION_ACCEPT,
    DECISION_ACCEPT_EDITED,
    DECISION_REJECT,
)

#: **候选不存在**（素材没有候选文件 / 候选 id 对不上）。
REASON_NOT_FOUND: Final[str] = "candidate_not_found"
#: **请求体不合法**（决策值不在取值机内 / 耗时不是非负整数 / 改后的值非法）。
REASON_INVALID_PAYLOAD: Final[str] = "candidate_invalid_payload"
#: **写回失败**（包不在位 / 合并后不合契约 → **不落盘**）。
REASON_WRITE_FAILED: Final[str] = "candidate_write_failed"
#: **素材不存在**。
REASON_MATERIAL_NOT_FOUND: Final[str] = "material_not_found"
#: **请求体里有不认识的键**（拼错的字段名 → 静默丢掉 → **不报错**）。
#:
#: ⚠️ **审计 BZ1 · P2**：模型层 `extra="forbid"` → **422**；这一层再给一个
#:   **机器可读的拒因码**（前端按码分流 · 不解析中文措辞）。
REASON_UNKNOWN_FIELD: Final[str] = "candidate_unknown_field"
#: **该落点不支持这个改稿键**（例：`cues` 没有 `end` 字段 → 改 `end` 无处安放）。
#:
#: ⚠️ **审计 BZ2 · P2**：改稿**不许**被静默丢掉 → 要么**采用**，要么**当场拒**。
REASON_EDIT_NOT_SUPPORTED: Final[str] = "candidate_edit_not_supported"
#: **8 拍组的时刻不落在拍网格上**（`start` / `end` 必须是某个 `beats[i]`）。
#:
#: ⚠️ **审计 BZ3 · P2**：组的时刻与拍序号**脱节** → schema 放行（**不报错**）
#:   → 8 拍编号整体错位 → 所以**当场拒**，绝不写出脱节的组。
REASON_EIGHT_COUNT_OFF_GRID: Final[str] = "candidate_eight_count_off_grid"
#: **8 拍组的拍序号区间非法**（`beat_start > beat_end` / 越界）。
REASON_EIGHT_COUNT_RANGE: Final[str] = "candidate_eight_count_range"


class CandidateError(Exception):
    """**候选确认**的失败（**带机器可读的拒因码**）。

    ⚠️ **为什么带码**：前端要**按码分流**（「素材没了」与「你写坏了」是两件事）
    → 只给一句中文措辞 → 改文案就**静默打断**分流（审计 **BK3** 的同款口径）。
    """

    def __init__(self, reason: str, detail: str, *, status_code: int = 400) -> None:
        """建一条带拒因码的失败。

        :param reason: **拒因码**（给机器看）
        :param detail: 诊断正文（给人看 · 措辞可以改）
        :param status_code: HTTP 状态码（默认 **400**）
        """
        super().__init__(detail)
        self.reason = reason
        self.detail = detail
        self.status_code = status_code


def _reject(reason: str, detail: str, *, status_code: int = 400) -> CandidateError:
    """造一条带拒因码的失败（**省掉每个 raise 的重复参数**）。

    :param reason: 拒因码
    :param detail: 诊断正文
    :param status_code: HTTP 状态码
    :returns: 异常实例
    """
    return CandidateError(reason, detail, status_code=status_code)


def candidate_kinds() -> tuple[tuple[str, str], ...]:
    """**候选类别的取值机**（**从管线那一份派生** · 唯一真相源）。

    ⚠️ **前端不许自带一份**（与 `content-kinds` / 作业状态同款口径）
    → 界面能选、后端不认（**不报错**）→ 那是最贵的那类洞。

    :returns: （类别 · 显示名）元组
    """
    from pipeline.candidates import CANDIDATE_KIND_LABELS

    return tuple((kind, CANDIDATE_KIND_LABELS[kind]) for kind in CANDIDATE_KINDS)


def candidate_id(record: Mapping[str, Any]) -> str:
    """**一条候选的稳定 id**（**同一份候选重复读出来 id 相同**）。

    ⚠️ **为什么由记录派生**：候选**没有**自己的主键（管线产物里没有 id）
    → 但界面要拿它做 React key、决策请求要拿它定位 → **必须**有个**确定性**的 id
    → 由「类别 + 区间 + 判据代号」派生（**同一份候选 → 同一个 id**）。

    :param record: 候选记录
    :returns: 稳定 id
    """
    kind = str(record.get("kind", ""))
    start = float(record.get("start", 0.0))
    end = float(record.get("end", 0.0))
    reason = str(record.get("reason", ""))
    safe = "".join(char if char.isalnum() or char in "-_" else "_" for char in reason)
    return f"{kind}_{start:.6f}_{end:.6f}_{safe}"


def _store_path(workspace_root: Path, material_id: str) -> Path:
    """**候选记录文件**的路径（**路径由素材 id 推导** · 客户端不能指定）。

    :param workspace_root: 工作区根目录
    :param material_id: 素材 id
    :returns: 路径
    :raises CandidateError: 素材 id 不合法时
    """
    try:
        root = material_dir(workspace_root, material_id)
    except (InvalidIdentifierError, PathEscapeError) as exc:
        raise _reject(REASON_MATERIAL_NOT_FOUND, str(exc), status_code=404) from exc
    return root / CANDIDATES_FILENAME


def _empty_store() -> dict[str, Any]:
    """**空候选记录**（**结构**与管线产物一致 · 另加两个决策列表）。

    :returns: 记录字典
    """
    return {
        "status": CANDIDATE_STATUS,
        "count": 0,
        "candidates": [],
        "accepted": [],
        "rejected": [],
    }


def read_store(workspace_root: Path, material_id: str) -> dict[str, Any]:
    """**读这条素材的候选记录**（**没有就当空** —— 不报错）。

    ⚠️ **为什么「没有就当空」**：素材可能是**没有跑过候选那一格**的
    → 抽屉显示「暂无候选」比 404 更贴近事实（**前端据此渲染**）。

    :param workspace_root: 工作区根目录
    :param material_id: 素材 id
    :returns: 候选记录（**结构化**）
    :raises CandidateError: 素材 id 不合法 / 文件读不出时
    """
    path = _store_path(workspace_root, material_id)
    if not path.is_file():
        return _empty_store()
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise _reject(REASON_NOT_FOUND, f"候选记录读不出来：{exc}", status_code=404) from exc
    try:
        parsed = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise _reject(REASON_NOT_FOUND, f"候选记录不是合法 JSON：{exc}", status_code=404) from exc
    if not isinstance(parsed, dict):
        raise _reject(REASON_NOT_FOUND, "候选记录不是 JSON 对象", status_code=404)
    store = _empty_store()
    for key in ("status", "count"):
        if key in parsed:
            store[key] = parsed[key]
    for key in ("candidates", "accepted", "rejected"):
        value = parsed.get(key)
        if isinstance(value, list):
            store[key] = [item for item in value if isinstance(item, dict)]
    return store


def _as_float(value: Any) -> float | None:
    """把一个值收成 **float**（**不是**数字就当「没有」）。

    ⚠️ **为什么单独抽一个函数**：读侧**不许**把「字段缺失」与「字段是 0」混成一样
    → 布尔值也不算数（`bool` 是 `int` 的子类）。

    :param value: 原值
    :returns: 数值 / `None`
    """
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


def _record_view(record: Mapping[str, Any], *, decision: str | None = None) -> dict[str, Any]:
    """把一条候选记录**整成界面用的形状**（**id 派生** · 标签从取值机取）。

    ⚠️ **留痕的字段不许在这里被丢掉**（审计 **CE1 · P2**）：原先这里**只投影十个字段**
    → `edits`（**人工备注**在里面）· `original_start` · `original_end` **全被静默丢掉**
    → 落盘里有 → **读接口里没有** → 界面上「已处理」那条**看不到人工备注**
    → 「改了什么」**事后查不出来**（且**不报错**）。
    → 现在**四个字段都带上**（**缺省不崩** · 老素材缺这些字段 → 读侧照常返回 `null`）。

    :param record: 候选记录
    :param decision: 决策（`accept` / `accept_edited` / `reject`；待处理 = `None`）
    :returns: 界面用的记录
    """
    labels = dict(candidate_kinds())
    kind = str(record.get("kind", ""))
    detail = record.get("detail")
    edits = record.get("edits")
    note = record.get("note")
    return {
        "id": candidate_id(record),
        "kind": kind,
        "label": labels.get(kind, kind),
        "start": float(record.get("start", 0.0)),
        "end": float(record.get("end", 0.0)),
        "reason": str(record.get("reason", "")),
        "detail": dict(detail) if isinstance(detail, Mapping) else {},
        "decision": decision,
        "decided_at": record.get("decided_at"),
        "elapsed_ms": record.get("elapsed_ms"),
        "written": record.get("written"),
        # ⚠️ **下面四个字段 = 留痕的「改了什么 / 为什么」**（审计 **CE1 · P2** / **CD5 · P2**）
        "edits": dict(edits) if isinstance(edits, Mapping) else None,
        "original_start": _as_float(record.get("original_start")),
        "original_end": _as_float(record.get("original_end")),
        "note": note if isinstance(note, str) else None,
    }


def list_candidates(workspace_root: Path, material_id: str) -> dict[str, Any]:
    """**列这条素材的候选**（**待处理 / 已接受 / 已拒绝** 三段）。

    ⚠️ **拒绝过的不许再冒出来**（计划 §10.2 第 5 条）→ 待处理段**不含**已拒绝的。

    :param workspace_root: 工作区根目录
    :param material_id: 素材 id
    :returns: 三段候选 + 待处理条数
    :raises CandidateError: 素材 id 不合法 / 记录读不出时
    """
    store = read_store(workspace_root, material_id)
    pending = [_record_view(record) for record in store["candidates"]]
    accepted = [
        _record_view(record, decision=str(record.get("decision", DECISION_ACCEPT)))
        for record in store["accepted"]
    ]
    rejected = [_record_view(record, decision=DECISION_REJECT) for record in store["rejected"]]
    return {
        "pending": pending,
        "accepted": accepted,
        "rejected": rejected,
        "count": len(pending),
    }


def _package_bytes(workspace_root: Path, material_id: str) -> dict[str, Any]:
    """**读素材包**（**原样** · 供写回时比对「到底改没改」）。

    :param workspace_root: 工作区根目录
    :param material_id: 素材 id
    :returns: 包字典
    :raises CandidateError: 包不在位 / 读不出时
    """
    from . import editor

    try:
        raw = editor.read_package_bytes(workspace_root, material_id)
    except editor.EditorReadError as exc:
        raise _reject(
            REASON_WRITE_FAILED,
            f"素材 {material_id} 的素材包读不出来：{exc.detail}",
            status_code=exc.status_code,
        ) from exc
    try:
        parsed = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise _reject(
            REASON_WRITE_FAILED, f"素材 {material_id} 的素材包不是合法 JSON：{exc}", status_code=422
        ) from exc
    if not isinstance(parsed, dict):
        raise _reject(
            REASON_WRITE_FAILED, f"素材 {material_id} 的素材包不是 JSON 对象", status_code=422
        )
    return parsed


def _number(value: Any, where: str) -> float:
    """把一个值读成**有限数**（**不是有限数就拒**）。

    :param value: 待读的值
    :param where: 字段路径（诊断用）
    :returns: 数值
    :raises CandidateError: 不是有限数时
    """
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise _reject(REASON_INVALID_PAYLOAD, f"{where} 必须是数值，实得 {value!r}")
    number = float(value)
    if not math.isfinite(number):
        raise _reject(REASON_INVALID_PAYLOAD, f"{where} 必须是有限数，实得 {value!r}")
    return number


def _edits_payload(edits: Mapping[str, Any] | None) -> dict[str, Any]:
    """**校一遍「改后接受」的改稿**（**只管值**）。

    ⚠️ **这里为什么不再查「不认识的键」**（审计 **BZ1 · P2**）：
    这一层收到的那份字典**只可能**是 `start` / `end` / `note` 三个具名字段
    （HTTP 层已把请求体摊平）→ 「不认识的键」这条检查在这一层**够不着**
    （**死代码**）→ 现在**由请求模型当场拒**（`extra="forbid"` → **422**
    + 拒因码 `candidate_unknown_field`）→ 本层只管**值的合法性**。

    ⚠️ **「这个落点支不支持这个键」**由 {@link _assert_edits_supported} 管
    （审计 **BZ2 · P2**）。

    :param edits: 改稿（可空）
    :returns: 归一后的改稿
    :raises CandidateError: 值不合法时
    """
    if edits is None:
        return {}
    if not isinstance(edits, Mapping):
        raise _reject(REASON_INVALID_PAYLOAD, "改稿必须是 JSON 对象")
    payload: dict[str, Any] = {}
    if "start" in edits:
        start = _number(edits["start"], "start")
        if start < 0:
            raise _reject(REASON_INVALID_PAYLOAD, f"start 不得为负，实得 {start}")
        payload["start"] = start
    if "end" in edits:
        end = _number(edits["end"], "end")
        if end < 0:
            raise _reject(REASON_INVALID_PAYLOAD, f"end 不得为负，实得 {end}")
        payload["end"] = end
    if "note" in edits:
        note = edits["note"]
        if not isinstance(note, str):
            raise _reject(REASON_INVALID_PAYLOAD, f"note 必须是字符串，实得 {note!r}")
        payload["note"] = note
    if "start" in payload and "end" in payload and payload["end"] <= payload["start"]:
        raise _reject(
            REASON_INVALID_PAYLOAD,
            f"end 必须大于 start（实得 start={payload['start']} / end={payload['end']}）",
        )
    return payload


#: **每个落点支持的改稿键**（**改错了当场拒** · 审计 **BZ2 · P2**）。
#:
#: ⚠️ **为什么不一刀切**：`cues` / `formation_events` **只有 `t`**（没有 `end`）
#: → 改了 `end` **无处安放** → **当场拒**（带拒因码），而不是**默默丢掉**
#: → 「用户以为改了、其实没改」是本项目最贵的那类洞（**且不报错**）。
#: · `eight_count` 的组**有** `start` / `end` → 两者都支持（**写回用改稿后的值**）；
#: · `low_confidence` **没有写回落点** → **不许**带改稿。
_EDIT_KEYS_BY_KIND: Final[dict[str, frozenset[str]]] = {
    CANDIDATE_FORMATION_CHANGE: frozenset({"start", "note"}),
    CANDIDATE_FACING_BLOCK: frozenset({"start", "note"}),
    CANDIDATE_EIGHT_COUNT: frozenset({"start", "end"}),
    CANDIDATE_LOW_CONFIDENCE: frozenset(),
}


def candidate_edit_keys() -> tuple[tuple[str, tuple[str, ...]], ...]:
    """**每个候选类别支持哪些改稿键**（**唯一真相源** · 审计 **CA1 · P3**）。

    ⚠️ **为什么要有这个出口**：后端**按类别限制**可改的键（`_EDIT_KEYS_BY_KIND`
    + `_assert_edits_supported`）→ 前端如果**不知道**这件事 → 界面上给出的操作
    **必被 422 拒**（例：给 8 拍组填「备注」→ `candidate_edit_not_supported`），
    另一头「8 拍组改 `end`」在界面上**根本不可达**（只有 API 能走到）。
    → 现在把**这份清单交给前端** → 前端**从它派生**要渲染哪些字段
    → **前端不许自带一份**（自带 = 两处各说各话 = 界面能填、后端不认 · **不报错**）。

    ⚠️ **取值直接从 `_EDIT_KEYS_BY_KIND` 派生**（**不是另抄一份**）
    → 改那一处 → 端点与守卫**同时**变 → 不会分叉。

    :returns: （类别 · 支持的改稿键（元组 · 有序））元组
    """
    return tuple((kind, tuple(sorted(keys))) for kind, keys in _EDIT_KEYS_BY_KIND.items())


def _assert_edits_supported(kind: str, edits: Mapping[str, Any]) -> None:
    """**这个落点支持这些改稿键吗**（不支持 → **当场拒** · 不许静默丢掉）。

    ⚠️ **审计 BZ2 · P2**：`end` 改稿在 `cues` / `formation_events` 上**无处安放**
    → 旧写法**默默丢掉**（用户以为改了、其实没改 · **不报错**）
    → 现在**当场拒**（**422** + 拒因码 `candidate_edit_not_supported`）。

    :param kind: 候选类别
    :param edits: 归一后的改稿
    :raises CandidateError: 有这个落点不支持的键时
    """
    supported = _EDIT_KEYS_BY_KIND.get(kind, frozenset())
    unsupported = sorted(set(edits) - supported)
    if unsupported:
        raise _reject(
            REASON_EDIT_NOT_SUPPORTED,
            f"{kind} 这个落点不支持改稿键 {unsupported}（支持的键：{sorted(supported)}）",
            status_code=422,
        )


def _beat_grid(package: Mapping[str, Any]) -> list[float]:
    """**素材包里的拍网格**（`beats.beats[]`）。

    ⚠️ **为什么必须读它**（审计 **BZ3 · P2**）：8 拍组的时刻与拍序号的关系
    **由 `beats[]` 蕴含**（`start = beats[beat_start]` · `end = beats[beat_end + 1]`）
    → 不读它就没法判断「改稿的时刻落在网格上吗」。

    :param package: 当前素材包
    :returns: 拍点时间（秒）
    :raises CandidateError: 包里没有拍网格时
    """
    beats = package.get("beats")
    raw = beats.get("beats") if isinstance(beats, Mapping) else None
    if not isinstance(raw, list) or not raw:
        raise _reject(
            REASON_EIGHT_COUNT_OFF_GRID,
            "素材包里没有 beats[]（8 拍组的时刻无从校准）",
            status_code=422,
        )
    return [_number(item, "beats[]") for item in raw]


def _beat_index_of(grid: list[float], moment: float) -> int | None:
    """**某个时刻落在拍网格的哪一拍**（**落不上就返回 `None`**）。

    ⚠️ **为什么用「精确命中」**：组的时刻**必须**是某个拍点（否则与拍序号脱节）
    → 「差不多落在附近」= **脱节** → **不许**吸附（吸附 = 静默改写用户的意图）。

    :param grid: 拍点时间（秒）
    :param moment: 要找的时刻（秒）
    :returns: 拍序号（**落不上就是 `None`**）
    """
    for index, value in enumerate(grid):
        if value == moment:
            return index
    return None


def _write_back(
    package: Mapping[str, Any],
    kind: str,
    record: Mapping[str, Any],
    edits: Mapping[str, Any],
) -> tuple[dict[str, Any], str, bool, dict[str, float]]:
    """**按类别**算出写回载荷（**patch 文档 · 说明 · 到底改没改 · 写进去的值**）。

    ⚠️ **不许一刀切**（见模块 docstring 的那张表）：每类的**写回落点不同**
    → 有的**没有**写回落点（`low_confidence`）→ 那就**只标记已处理**（**不写包**）。

    ⚠️ **第四个返回值 = 实际写进包里的值**（审计 **BZ4 · P2**）
    → 决策留痕必须记它 → 留痕与包**逐字一致**（事后查得出「到底写进去了什么」）。

    :param package: 当前素材包（**原样** · 用来读当前的数组）
    :param kind: 候选类别
    :param record: 候选记录
    :param edits: 归一后的改稿
    :returns: （patch 文档 · 说明 · 包内容是否真的变了 · 写进包里的值）
    """
    detail = record.get("detail")
    detail_map: Mapping[str, Any] = detail if isinstance(detail, Mapping) else {}
    start = float(edits.get("start", record.get("start", 0.0)))

    if kind == CANDIDATE_FORMATION_CHANGE:
        existing = package.get("choreo")
        events = list(existing.get("formation_events", [])) if isinstance(existing, Mapping) else []
        note = edits.get("note") or f"队形变化点（候选判据 {record.get('reason', '')}）"
        event: dict[str, Any] = {"t": start, "type": "formation_change", "note": note}
        changed = event not in events
        return (
            {"formation_events": [*events, event]},
            "写进 **choreo.formation_events[]**（包内唯一合法位置）",
            changed,
            {"start": start},
        )

    if kind == CANDIDATE_FACING_BLOCK:
        annotations = package.get("annotations")
        cues = list(annotations.get("cues", [])) if isinstance(annotations, Mapping) else []
        from_label = detail_map.get("from_label")
        to_label = detail_map.get("to_label")
        default_note = (
            f"朝向：{from_label} → {to_label}"
            if from_label and to_label
            else "朝向分段（8 点方位）"
        )
        note = edits.get("note") or default_note
        cue: dict[str, Any] = {"t": start, "type": "cue", "note": note}
        changed = cue not in cues
        return (
            {"cues": [*cues, cue]},
            "写进 **annotations.cues[]**（⚠️ 不是 sections —— facing_block 只说 8 点方位）",
            changed,
            {"start": start},
        )

    if kind == CANDIDATE_EIGHT_COUNT:
        # ⚠️ **存在性守卫查的是「这一格真正用的那个键」**（`eight_counts`）
        #   —— 审计 **BZ6 · P3**：原来查的是 `beats` → 而 `beats` 恒在允许集里
        #   → 这条守卫**永远不会触发**（死代码）→「不含 → 只标记已处理、
        #   **不写包**」这条规格**根本没有分支** → 行为与规格**分叉且不报错**。
        if "eight_counts" not in annotation_write.ALLOWED_PATCH_FIELDS:
            return (
                {},
                "eight_counts **不在**写回允许集里 → 只标记已处理（**不写包**）",
                False,
                {},
            )
        beats = package.get("beats")
        groups = list(beats.get("eight_counts", [])) if isinstance(beats, Mapping) else []
        index = detail_map.get("index")
        beat_start = detail_map.get("beat_start")
        beat_end = detail_map.get("beat_end")
        group_end = detail_map.get("group_end", record.get("end"))
        if (
            not isinstance(index, int)
            or not isinstance(beat_start, int)
            or not isinstance(beat_end, int)
        ):
            return (
                {},
                "候选里没有 8 拍组的序号信息 → 只标记已处理（**不写包**）",
                False,
                {},
            )
        # ⚠️ **时刻由拍网格说了算**（审计 **BZ3 · P2** · `实施方案.md` §3.2）：
        #   `start = beats[beat_start]` · `end = beats[beat_end + 1]`
        #   → 组的时刻与拍序号**不许脱节**（schema **不单独校验** → 脱节了**不报错**
        #   → 8 拍编号整体错位）。
        grid = _beat_grid(package)
        if "start" in edits:
            found = _beat_index_of(grid, float(edits["start"]))
            if found is None:
                raise _reject(
                    REASON_EIGHT_COUNT_OFF_GRID,
                    f"改稿的起始 {edits['start']} 不落在拍网格上"
                    "（8 拍组的时刻必须是某个 beats[i] · 否则与拍序号脱节）",
                    status_code=422,
                )
            beat_start = found
        if "end" in edits:
            found = _beat_index_of(grid, float(edits["end"]))
            if found is None:
                raise _reject(
                    REASON_EIGHT_COUNT_OFF_GRID,
                    f"改稿的结束 {edits['end']} 不落在拍网格上"
                    "（8 拍组的时刻必须是某个 beats[i] · 否则与拍序号脱节）",
                    status_code=422,
                )
            if found - 1 < beat_start:
                raise _reject(
                    REASON_EIGHT_COUNT_RANGE,
                    f"改稿的结束 {edits['end']} 落在第 {found} 拍"
                    f" → 拍的区间 [{beat_start}, {found - 1}] 是空的",
                    status_code=422,
                )
            beat_end = found - 1
        if beat_start < 0 or beat_end < beat_start or beat_start >= len(grid):
            raise _reject(
                REASON_EIGHT_COUNT_RANGE,
                f"8 拍组的拍序号区间非法：[{beat_start}, {beat_end}]（拍点共 {len(grid)} 项）",
                status_code=422,
            )
        start_value = grid[beat_start]
        if beat_end + 1 < len(grid):
            end_value = grid[beat_end + 1]
        else:
            # ⚠️ **网格末端**：下一拍不存在 → 用候选带来的组终点（**不推导**）。
            if isinstance(group_end, bool) or not isinstance(group_end, (int, float)):
                raise _reject(
                    REASON_EIGHT_COUNT_RANGE,
                    "8 拍组的结束时刻推不出来（网格末端没有下一拍 · 候选也没带组终点）",
                    status_code=422,
                )
            end_value = float(group_end)
        if end_value <= start_value:
            raise _reject(
                REASON_EIGHT_COUNT_RANGE,
                f"8 拍组的区间非法：start={start_value} / end={end_value}（结束必须大于开始）",
                status_code=422,
            )
        group: dict[str, Any] = {
            "index": index,
            "start": start_value,
            "end": end_value,
            "beat_start": beat_start,
            "beat_end": beat_end,
        }
        replaced = [
            item
            for item in groups
            if not (isinstance(item, Mapping) and item.get("index") == index)
        ]
        replaced.append(group)
        replaced.sort(key=lambda item: int(item["index"]))
        changed = replaced != groups
        return (
            {"eight_counts": replaced},
            "写进 **beats.eight_counts[]**（beats 块的写回通道）",
            changed,
            {"start": start_value, "end": end_value},
        )

    if kind == CANDIDATE_LOW_CONFIDENCE:
        return (
            {},
            "低置信度段 = 「去修」的提示 → **没有写回落点**（接受 = 标记已处理）",
            False,
            {},
        )

    return (
        {},
        f"未知的候选类别 {kind!r} → 只标记已处理（**不写包**）",
        False,
        {},
    )


def _write_store(workspace_root: Path, material_id: str, store: Mapping[str, Any]) -> None:
    """**把候选记录落盘**（**原子写** · 临时文件**不在**素材目录内）。

    :param workspace_root: 工作区根目录
    :param material_id: 素材 id
    :param store: 候选记录
    :raises CandidateError: 写盘失败时
    """
    from pipeline.store import atomic_write_bytes, tmp_dir

    payload = (json.dumps(store, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    path = _store_path(workspace_root, material_id)
    try:
        atomic_write_bytes(path, payload, tmp_dir=tmp_dir(workspace_root))
    except OSError as exc:
        raise _reject(
            REASON_WRITE_FAILED,
            f"候选记录写盘失败：{exc}",
            status_code=500,
        ) from exc


#: **决策的串行化锁**（审计 **BZ5 · P2**）。
#:
#: ⚠️ **为什么需要它**：决策是「**读候选记录 → 改 → 写盘**」的**读-改-写**
#: → 两步之间**没有锁** → 并发下**丢更新**（后写者覆盖先写者）
#: → 「拒绝过的不许再冒出来」在并发下**不成立**（且**不报错**）
#: → 另一条决策**整条消失**（连耗时与决策时刻都没了）。
#: → 现在**整段读-改-写都在这把锁里** → 同时只有一条决策在改候选记录。
#:
#: ⚠️ **进程内**的锁（工具端是**单进程**服务 · `AGENTS.md` R16 不做多用户）。
_DECISION_LOCK = threading.Lock()

#: **并发判据的接缝**（**只在测试里被替换** · 默认 `None` = 不起作用）。
#:
#: ⚠️ **为什么需要它**：判据要能**确定性地**复现「读-改-写之间被插队」的丢更新
#: → 靠运气（线程切换时机）→ 判据可能**假绿** → 接缝让测试**精确控制**插队时机。
_READ_BEFORE_WRITE_HOOK: Callable[[], None] | None = None


def decide_candidate(
    workspace_root: Path,
    material_id: str,
    target_id: str,
    *,
    decision: str,
    elapsed_ms: int,
    start: float | None = None,
    end: float | None = None,
    note: str | None = None,
    now: str,
) -> dict[str, Any]:
    """**对一条候选做决策**（**接受 / 改后接受 / 拒绝**）。

    ⚠️ **顺序**：**先写包 → 再改候选记录** → 写包失败时候选**仍是待处理**
    （不会「标记成已处理、其实没写进包」）。

    ⚠️ **拒绝 → 只改候选记录**（**不写包**）→ 并且这条候选**不许**再冒出来。

    :param workspace_root: 工作区根目录
    :param material_id: 素材 id
    :param target_id: 候选 id（**由后端派生** · 见 {@link candidate_id}）
    :param decision: 决策（`accept` / `accept_edited` / `reject`）
    :param elapsed_ms: **人工耗时**（毫秒 · 非负整数）
    :param start: 改稿的起始（秒；`None` = 用候选原值）
    :param end: 改稿的结束（秒；`None` = 用候选原值）
    :param note: 改稿的备注（`None` = 用本模块生成的备注）
    :param now: 决策时刻（**ISO 时间戳** · 由**注入的时钟**给）
    :returns: 决策结果
    :raises CandidateError: 决策非法 / 候选不存在 / 写回失败时
    """
    if decision not in DECISIONS:
        raise _reject(
            REASON_INVALID_PAYLOAD,
            f"决策值不合法：{decision!r}（取值机：{list(DECISIONS)}）",
        )
    if isinstance(elapsed_ms, bool) or not isinstance(elapsed_ms, int):
        raise _reject(REASON_INVALID_PAYLOAD, f"elapsed_ms 必须是整数毫秒，实得 {elapsed_ms!r}")
    if elapsed_ms < 0:
        raise _reject(REASON_INVALID_PAYLOAD, f"elapsed_ms 不得为负，实得 {elapsed_ms}")
    payload_edits = _edits_payload(
        {
            key: value
            for key, value in (("start", start), ("end", end), ("note", note))
            if value is not None
        }
    )
    if decision == DECISION_ACCEPT and payload_edits:
        raise _reject(
            REASON_INVALID_PAYLOAD,
            "「接受」不许带改稿（要改就用「改后接受」）",
        )

    # ⚠️ **读-改-写必须串行化**（审计 **BZ5 · P2**）→ 整段都在锁里。
    with _DECISION_LOCK:
        store = read_store(workspace_root, material_id)
        pending: list[dict[str, Any]] = list(store["candidates"])
        index = next(
            (position for position, item in enumerate(pending) if candidate_id(item) == target_id),
            None,
        )
        if index is None:
            raise _reject(
                REASON_NOT_FOUND,
                f"素材 {material_id} 没有这条候选：{target_id}（已处理过或不存在）",
                status_code=404,
            )
        record = dict(pending.pop(index))
        kind = str(record.get("kind", ""))
        # ⚠️ **这个落点支不支持这些改稿键**（审计 **BZ2 · P2**）→ 不支持**当场拒**
        #   （**一个字节都不写**）→ 改稿**不许**被静默丢掉。
        _assert_edits_supported(kind, payload_edits)
        # ⚠️ **并发判据的接缝**（读完之后、写之前）—— 测试用它**精确**制造插队。
        if _READ_BEFORE_WRITE_HOOK is not None:
            _READ_BEFORE_WRITE_HOOK()

        if decision == DECISION_REJECT:
            reject_note = "拒绝 → 记进 rejected 列表（**不许**下次又冒出来）"
            decided = {
                **record,
                "decision": DECISION_REJECT,
                "decided_at": now,
                "elapsed_ms": elapsed_ms,
                "written": False,
                # ⚠️ **说明也要落进留痕**（审计 **CD5 · P2**）：留痕里查得到「为什么」
                "note": reject_note,
            }
            store["candidates"] = pending
            store["rejected"] = [*store["rejected"], decided]
            store["count"] = len(pending)
            _write_store(workspace_root, material_id, store)
            return {
                "candidate_id": target_id,
                "kind": kind,
                "decision": DECISION_REJECT,
                "written": False,
                "package_updated": False,
                "decided_at": now,
                "elapsed_ms": elapsed_ms,
                "note": reject_note,
            }

        package = _package_bytes(workspace_root, material_id)
        patch, note, changed, written = _write_back(package, kind, record, payload_edits)
        package_updated = False
        if patch and changed:
            try:
                annotation_write.write_annotations(workspace_root, material_id, patch)
            except annotation_write.AnnotationWriteError as exc:
                raise _reject(
                    REASON_WRITE_FAILED,
                    f"写回素材包失败（**没有落盘**）：{exc.detail}",
                    status_code=exc.status_code,
                ) from exc
            package_updated = True
        elif patch and not changed:
            note = note + "（**包里已经是这个值** → 包未变）"

        # ⚠️ **留痕记的是「实际写回的那份值」**（审计 **BZ4 · P2**）
        #   → 留痕与包**逐字一致** → 事后查得出「这条到底写进去了什么」
        #   → 「改前 / 改后」两份都留着（复核要看得见改了什么）。
        decided = {
            **record,
            "decision": decision,
            "decided_at": now,
            "elapsed_ms": elapsed_ms,
            "written": package_updated,
            "start": written.get("start", record.get("start")),
            "end": written.get("end", record.get("end")),
            "original_start": record.get("start"),
            "original_end": record.get("end"),
            "edits": dict(payload_edits),
            # ⚠️⚠️ **说明必须落进留痕**（审计 **CD5 · P2**）：
            #   「接受但没写回」时后端**已经**给了 `note`（为什么没写进包）
            #   → 但**留痕里没有** → 事后查这条决策**只看到「已处理」**
            #   → 「为什么没写」**查不出来**（且**不报错**）。
            #   → 现在留痕与响应**带同一句说明**（读侧照原样投影出去）。
            "note": note,
        }
        store["candidates"] = pending
        store["accepted"] = [*store["accepted"], decided]
        store["count"] = len(pending)
        _write_store(workspace_root, material_id, store)
        return {
            "candidate_id": target_id,
            "kind": kind,
            "decision": decision,
            "written": package_updated,
            "package_updated": package_updated,
            "decided_at": now,
            "elapsed_ms": elapsed_ms,
            "note": note,
        }
