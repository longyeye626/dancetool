"""**状态机与取值机**（实施计划 §6.1 · 方案 §5.4）。

**取值机（枚举）**—— 四张表的受控列：

* `jobs.queue`：`inference` / `export`（**两条轨**，方案 §5.2 → 没有它两个 worker 会抢对方的活）；
* `jobs.status`：`queued` / `running` / `done` / `failed` / `canceled`；
* `jobs.stage`：`imported` → `decoded` → `beats_done` → `pose_done` →
  `candidates_done` → `reviewed` → `exported`；
* `materials.status`：`draft` / `reviewed` / `exported` / `published` / `taken_down`
  （**`published` 与 `taken_down` 必须存在** → 法务要求的下架能力依赖它们，`AGENTS.md` §5 规则 5）。

**stage 机（不许跳级 / 不许回退）**：一条素材分多阶段，崩溃后要知道从哪继续
→ **阶段只能一格一格往前挪**。跳级 = 假装做完没做的事；回退 = 状态标签与事实不符
（审计 **AF3 / Y8** 同族）→ 两者都**拒绝**（抛错，不静默改写）。

⚠️ **并发下同样成立**（审计 **BA4** · TOCTOU）：**单次调用内**由 `assert_stage_transition`
守着；**并发**下的保护靠**比较并交换**（`repository.update_job` 的
`UPDATE … WHERE id = ? AND stage = ?` + **检查受影响行数**）→ 并发回退**当场被拒**
（**影响 0 行** → 抛 `StageTransitionError`），**不许静默覆盖**。

**status 机（单调状态机 · 审计 **BD1** · P2）**：`jobs.status` 只许沿**合法方向**迁移
→ `done` / `failed` / `canceled` 是**终态**（**一旦写入就不许被后来的回写覆盖**）
→ 并发的「取消」不许被 worker 的终态回写静默改成 `done`。
⚠️ **`running → queued` 是唯一被例外的迁移**（计划 §6.2 的**崩溃恢复**合法地要退回 `queued`）
→ 它**只许**走**显式的独立入口**（`repository.recover_stale_jobs`）
→ 「status 一律不许倒退」是**错的守卫**（审计 BD1 的提醒）→ 所以这里放行那一条、其余全拒。
"""

from __future__ import annotations

from typing import Any, Final

__all__ = [
    "CLEAR_ERROR_SOURCES",
    "CONFLICT_REASON_STAGE_CONFLICT",
    "CONFLICT_REASON_STAGE_TRANSITION_INVALID",
    "CONFLICT_REASON_STATUS_TRANSITION_INVALID",
    "EXPORTABLE_MATERIAL_STATUSES",
    "JOB_LOG_LEVELS",
    "JOB_STATUSES",
    "JOB_STATUS_TRANSITIONS",
    "MATERIAL_STATUSES",
    "QUEUES",
    "REQUEUE_SOURCES",
    "REVIEW_FIELDS",
    "REVIEW_FIELD_KINDS",
    "REVIEW_FIELD_LABELS",
    "STAGES",
    "JobStatusTransitionError",
    "StageTransitionError",
    "UnknownLicenseError",
    "assert_publishable",
    "assert_stage_transition",
    "assert_status_transition",
    "next_stage",
    "stage_index",
]

#: **stage 类冲突的机器可读拒因码**（审计 **BI2** · P3 · **守门断言的锚点**）。
#:
#: ⚠️ **为什么 stage 类也要有码**：冲突有两类，**语义不同** → 前端必须能**分流**：
#: · `stage_conflict` = **别人改过这条作业的 stage**（并发写者的冲突）；
#: · `stage_transition_invalid` = **你写错了阶段**（跳级 / 回退）。
#: → 两类都曾是「409 + 一句中文」→ 前端只能按**措辞**分流（措辞不进断言 → 守门脆）。
#:
#: ⚠️ **码与状态码必须一一对应**：stage 族的码**不许**与 status 族的码重合
#: → 否则「这是别人改过」与「这是你写错了」在前端**分不开**
#: （守门见 `tests/test_conflict_codes.py`）。
CONFLICT_REASON_STAGE_CONFLICT: Final[str] = "stage_conflict"
#: **stage 的迁移不合法**（跳级 / 回退）—— **调用方自己写错了**。
CONFLICT_REASON_STAGE_TRANSITION_INVALID: Final[str] = "stage_transition_invalid"
#: **`jobs.status` 的迁移不合法**（把终态覆盖成别的状态）—— 与 stage 族**分开**。
CONFLICT_REASON_STATUS_TRANSITION_INVALID: Final[str] = "status_transition_invalid"

#: `jobs.queue` 的取值机（**两条轨**）。
QUEUES: Final[tuple[str, ...]] = ("inference", "export")

#: `jobs.status` 的取值机。
JOB_STATUSES: Final[tuple[str, ...]] = ("queued", "running", "done", "failed", "canceled")

#: `jobs.status` 的**合法迁移**（**单调状态机** · 审计 **BD1** · P2）。
#:
#: 📌 **为什么要有这一层**：`status` 的「比较并交换」若只用**函数自己现读的旧值**当基准
#: → 对「**调用方跨调用间隙持有的陈旧 `status`」**零防护
#: → `status` 从 `running` **倒退**到 `queued` → **同一条作业被两个 worker 同时持有**
#: → 并发的**取消**被 worker 的回写**静默覆盖**成 `done`（**都不报错**）。
#:
#: ⚠️ **`running → queued` 不在这里**：它是**崩溃恢复**（计划 §6.2）合法要的迁移
#: → **只许**走**显式的独立入口**（`repository.recover_stale_jobs`）。
JOB_STATUS_TRANSITIONS: Final[dict[str, tuple[str, ...]]] = {
    "queued": ("running", "failed", "canceled"),
    "running": ("done", "failed", "canceled"),
    "done": (),
    "failed": (),
    "canceled": (),
}

#: **「人工清错」的合法起点**（清空 `error` 的**显式入口** · 审计 **BG1** · P3）。
#:
#: ⚠️ **不是状态机的边** —— 它**不改 `status`**（作业仍是 `failed`）
#: → **终态出边保持为空**（不触状态机 → 不会变成第二个绕过点）。
#: ⚠️ **只许从 `failed` 出发**：「清错」= 清掉**失败原因**→ 只对**失败作业**有意义。
CLEAR_ERROR_SOURCES: Final[tuple[str, ...]] = ("failed",)

#: **「重试」的合法起点**（终态 → `queued` 的**显式入口** · 审计 **BE3** · P3）。
#:
#: ⚠️ **不是状态机的边** —— `JOB_STATUS_TRANSITIONS` 的**终态出边保持为空**。
#: 重试是**第二个「绕过状态机」的入口**（与崩溃恢复同款）→ 落在
#: `repository.requeue_job` 里。
REQUEUE_SOURCES: Final[tuple[str, ...]] = ("failed", "canceled")

#: **`job_logs.level` 的取值机**（作业日志的严重程度 · 方案 §5.4）。
JOB_LOG_LEVELS: Final[tuple[str, ...]] = ("info", "warn", "error")

#: **审核字段必填**（`AGENTS.md` §5 规则 4 的落库位置；**缺一不许登记**）。
#:
#: 📌 **这一份是唯一真相源**（登记层与发布层都按它逐条检查 → 规格改了立刻要改这里）。
#: ⚠️ **`AGENTS.md` §5 规则 4 的六项**逐项在列（审计 **BC2** / **BD2**）：
#: 来源 URL `source_url` / 获取日期 `source_captured_at` / 授权凭证位置 `license_evidence`
#: / 审核人 `reviewer` / 审核日期 `reviewed_at` / **版本类型 `version_type`**。
#: ⚠️ `license`（许可）**不在**那六项里 → 它是**额外**的一项（许可未知不许登记 → 单独拒）。
REVIEW_FIELDS: Final[tuple[str, ...]] = (
    "source_url",
    "source_captured_at",
    "license_evidence",
    "reviewer",
    "reviewed_at",
    "version_type",
    "license",
)


#: **审核字段的中文标签**（前端显示用）。
#:
#: 📌 **为什么与 `REVIEW_FIELDS` 放在一起**：标签与字段名**必须一一对应**
#: → 放一处 → 由 `GET /api/import-fields` 暴露给前端 → **前端不自带清单**
#: → 「两处各说各话」**不可能**（审计 **BH2** 的同一族病灶：把措辞锁进断言 → 打磨即红）。
REVIEW_FIELD_LABELS: Final[dict[str, str]] = {
    "source_url": "来源 URL",
    "source_captured_at": "获取日期",
    "license_evidence": "授权凭证位置",
    "reviewer": "审核人",
    "reviewed_at": "审核日期",
    "version_type": "版本类型",
    "license": "许可",
}

#: **审核字段的录入方式**（`text` = 文本框 · `file` = 文件）。
#:
#: ⚠️ **为什么只有它是文件**：素材包里**只记**凭证的**相对路径**
#: （`license/<文件名>` · `AGENTS.md` §5 规则 4）→ 实体由**登记层**落盘
#: → 前端交的是**文件本体**（不是路径文本）。
REVIEW_FIELD_KINDS: Final[dict[str, str]] = {
    "license_evidence": "file",
}

#: **允许导出（建导出作业）的素材状态**（**已过人工审核** · 方案 §5.4）。
#:
#: ⚠️ **为什么不在「导入」那一刻就允许导出**：导入登记的是**来源记录**
#: → 素材的**内容**还没被审核 → 导出未经审核的数据 = 白干。
EXPORTABLE_MATERIAL_STATUSES: Final[tuple[str, ...]] = ("reviewed", "exported")

#: `jobs.stage` 的取值机（**有序**；索引 = 阶段序号）。
STAGES: Final[tuple[str, ...]] = (
    "imported",
    "decoded",
    "beats_done",
    "pose_done",
    "candidates_done",
    "reviewed",
    "exported",
)

#: `materials.status` 的取值机。
MATERIAL_STATUSES: Final[tuple[str, ...]] = (
    "draft",
    "reviewed",
    "exported",
    "published",
    "taken_down",
)


class StageTransitionError(ValueError):
    """**stage 跳级 / 回退 / 并发冲突** → 拒绝（不静默改写）。

    ⚠️ **`reason` = 拒因的机器可读码**（审计 **BI2** · P3）：它让「**别人改过**这条作业」
    与「**你写错了阶段**」这两类拒因**可区分** → 守门断言与前端都**按码判**
    （**不锁中文措辞**）→ 与 `JobConflictError.reason` **同款**。
    """

    def __init__(
        self,
        message: str,
        *,
        reason: str = CONFLICT_REASON_STAGE_TRANSITION_INVALID,
    ) -> None:
        """建一条 stage 拒因。

        :param message: 诊断正文（**给人看** · 措辞可以改）
        :param reason: **拒因码**（**给机器看** · 守门断言打它）
        """
        super().__init__(message)
        self.reason = reason


class JobStatusTransitionError(RuntimeError):
    """**`jobs.status` 的迁移不合法** → 拒绝（不静默改写 · 审计 **BD1** · P2）。

    ⚠️ **谁抛它**：`repository.update_job` 的**单调状态机**（`assert_status_transition`）。
    典型场景 = 把**终态**（`done` / `failed` / `canceled`）覆盖成别的状态
    → **取消被静默改写** = 用户点的是「取消」、界面上却显示「已完成」（**不报错**）。

    ⚠️ **`reason` = 拒因的机器可读码**（审计 **BI2** · P3）：它让 status 族的拒因
    **可区分**（陈旧回写 / 迁移非法 / 租约易主 / 缺凭据）→ 前端据此**分流**。
    """

    def __init__(
        self,
        message: str,
        *,
        reason: str = CONFLICT_REASON_STATUS_TRANSITION_INVALID,
    ) -> None:
        """建一条 status 拒因。

        :param message: 诊断正文（**给人看** · 措辞可以改）
        :param reason: **拒因码**（**给机器看** · 守门断言打它）
        """
        super().__init__(message)
        self.reason = reason


class UnknownLicenseError(ValueError):
    """许可**未知**（`unknown`）→ **不许**进入可发布状态（`AGENTS.md` §5.4）。"""


def stage_index(stage: str) -> int:
    """某个 stage 的序号。

    :param stage: stage 名
    :returns: 序号（0 起）
    :raises ValueError: stage 不在取值机里时
    """
    try:
        return STAGES.index(stage)
    except ValueError as exc:
        raise ValueError(f"stage 不合法：{stage!r}（取值机 = {STAGES}）") from exc


def next_stage(stage: str) -> str:
    """某个 stage 的**下一格**。

    :param stage: stage 名
    :returns: 下一格的 stage 名
    :raises ValueError: 已在最后一格 / stage 不合法时
    """
    index = stage_index(stage)
    if index + 1 >= len(STAGES):
        raise ValueError(f"stage 已是最后一格：{stage!r}")
    return STAGES[index + 1]


def assert_stage_transition(current: str, target: str) -> None:
    """断言 stage 的迁移**只许前进一格**（**不许跳级 / 不许回退**）。

    :param current: 当前 stage
    :param target: 目标 stage
    :raises StageTransitionError: 跳级（跨过一格以上）或回退时
    """
    current_index = stage_index(current)
    target_index = stage_index(target)
    if target_index == current_index + 1:
        return
    if target_index <= current_index:
        raise StageTransitionError(
            f"stage 不许回退：{current!r} → {target!r}"
            "（回退 = 状态标签与事实不符 → 审计 AF3 / Y8 同族）"
        )
    raise StageTransitionError(
        f"stage 不许跳级：{current!r} → {target!r}"
        f"（必须一格一格走：{current!r} → {next_stage(current)!r}）"
    )


def assert_status_transition(current: str, target: str) -> None:
    """断言 `jobs.status` 的迁移**合法**（**单调状态机** · 审计 **BD1** · P2）。

    ⚠️ **它守的是「哪些迁移合法」**，不是「谁在什么时候看到的什么」
    → 后者由 `repository.update_job` 的**比较并交换**（基准 = **调用方读到的旧值**）守。
    两者**叠加**：CAS 挡住「基于陈旧前提的写」，状态机挡住「语义上非法的迁移」。

    ⚠️ **同状态 = 允许**（幂等重写不算非法迁移）。

    :param current: **当前**状态（调用方读到的旧值）
    :param target: 目标状态
    :raises JobStatusTransitionError: 迁移不合法时（**终态被覆盖** / `running → queued` 等）
    :raises ValueError: `current` 不在取值机里时
    """
    if current == target:
        return
    if current not in JOB_STATUS_TRANSITIONS:
        raise ValueError(f"status 不合法：{current!r}（取值机 = {JOB_STATUSES}）")
    allowed = JOB_STATUS_TRANSITIONS[current]
    if target in allowed:
        return
    legal = "、".join(allowed) if allowed else "（终态 · 不许再改）"
    raise JobStatusTransitionError(
        f"status 不许迁移：{current!r} → {target!r}（合法迁移 = {legal}）"
        "（审计 BD1：状态只许沿合法方向走；"
        "『running → queued』只许走显式的崩溃恢复入口 repository.recover_stale_jobs）"
    )


def assert_publishable(material: dict[str, Any]) -> None:
    """断言这条素材**可以发布**（审核字段齐全 + 许可**已知**）。

    ⚠️ **`license == "unknown"` 不许进可发布状态**（`AGENTS.md` §5.4「今天不记两年后补不上」）：
    许可未知就发布 → 权属链断了才发现 → **必须当场拒绝**。
    ⚠️ **必查字段 = `REVIEW_FIELDS`**（与登记层**同一份** · 审计 **BD2**）。

    :param material: 素材行（字典）
    :raises UnknownLicenseError: 许可未知 / 审核字段缺失时
    """
    license_value = str(material.get("license") or "").strip()
    if license_value.lower() == "unknown":
        raise UnknownLicenseError(
            "许可未知（license = unknown）→ 不许进入可发布状态"
            "（AGENTS.md §5.4：来源与授权必须今天记清）"
        )
    # ⚠️ **与登记层同一份清单**（审计 **BD2** · P3）：`REVIEW_FIELDS` = 红线六项 + `license`
    # → 「登记时必填」与「发布前必查」**不许**各写一份（各写一份 = 几层各说各话、都不报错）。
    for field in REVIEW_FIELDS:
        if not str(material.get(field) or "").strip():
            raise UnknownLicenseError(f"审核字段缺失：{field} → 不许发布")
