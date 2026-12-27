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
"""

from __future__ import annotations

from typing import Any, Final

__all__ = [
    "JOB_STATUSES",
    "MATERIAL_STATUSES",
    "QUEUES",
    "STAGES",
    "StageTransitionError",
    "UnknownLicenseError",
    "assert_publishable",
    "assert_stage_transition",
    "next_stage",
    "stage_index",
]

#: `jobs.queue` 的取值机（**两条轨**）。
QUEUES: Final[tuple[str, ...]] = ("inference", "export")

#: `jobs.status` 的取值机。
JOB_STATUSES: Final[tuple[str, ...]] = ("queued", "running", "done", "failed", "canceled")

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
    """**stage 跳级 / 回退** → 拒绝（不静默改写）。"""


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


def assert_publishable(material: dict[str, Any]) -> None:
    """断言这条素材**可以发布**（审核字段齐全 + 许可**已知**）。

    ⚠️ **`license == "unknown"` 不许进可发布状态**（`AGENTS.md` §5.4「今天不记两年后补不上」）：
    许可未知就发布 → 权属链断了才发现 → **必须当场拒绝**。

    :param material: 素材行（字典）
    :raises UnknownLicenseError: 许可未知 / 审核字段缺失时
    """
    license_value = str(material.get("license") or "").strip()
    if license_value.lower() == "unknown":
        raise UnknownLicenseError(
            "许可未知（license = unknown）→ 不许进入可发布状态"
            "（AGENTS.md §5.4：来源与授权必须今天记清）"
        )
    for field in ("source_url", "license", "license_evidence", "reviewer", "reviewed_at"):
        if not str(material.get(field) or "").strip():
            raise UnknownLicenseError(f"审核字段缺失：{field} → 不许发布")
