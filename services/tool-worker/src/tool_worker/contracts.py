"""**worker 的契约**（上下文 / 处理器签名 / 结果）。

⚠️ **为什么要单独一个模块**：worker 的**循环**（领取 → 调度 → 回写）与**具体做什么**
（跑管线）必须**解耦** → 循环要**可注入**（时钟 / 领取函数 / 处理函数）→ 才可单测
（计划 §6.2「不要在 API 进程里跑推理」· T20 的可测性要求）。

⚠️ **时间量一律是秒**、**角度一律是弧度**（`AGENTS.md` §8）。
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pipeline.store import Workspace

__all__ = [
    "JobContext",
    "JobOutcome",
    "StageConflictError",
    "StageHandler",
    "StageInputMissingError",
    "StageNotImplementedError",
]


class StageNotImplementedError(RuntimeError):
    """**这个阶段还没实现**（明确失败，**不许**假装做完）。

    ⚠️ **为什么要有它**：导出轨的「渲染 / ffmpeg 合成 / 队形图 / 封面」属 **T27**
    → 本棒只交**领取与调度骨架** → 撞上没实现的阶段时**明确失败并留痕**
    → **不许**把作业标成「完成」（那是**撒谎**，且**不报错**）。
    """


class StageInputMissingError(RuntimeError):
    """**上一阶段的产物不在**（例如没跑过导入却要跑节拍）→ 明确失败。"""


class StageConflictError(RuntimeError):
    """**状态位已被别人改过**（并发写）→ **明确失败**（审计 **BW4** · **P3**）。

    ⚠️ **为什么单独一个类型**：旧写法「先读快照校验 → 落盘 → 再读一次写状态」= **TOCTOU**
    → 并发窗口内状态被别人改掉 → **原病灶仍可复现**（包已写 · 状态未动 · 作业报失败）。
    → 现在状态推进是**条件更新**（CAS）→ **受影响行数为 0** = 状态**已被别人改过**
    → 抛这一条 → 作业**明确失败** + **回滚本次写过的文件**（不留新旧混合的目录）。
    """


@dataclass(frozen=True)
class JobContext:
    """**一次阶段处理**所需的全部上下文（**全部注入** → 可测）。

    :param job: 库里的作业行（**调用方读到的旧值**的来源）
    :param job_id: 作业 id
    :param queue: 队列（`inference` / `export`）
    :param stage: **这一步的起点** stage
    :param lease_epoch: **本次领用的凭据**（租约世代号 · 审计 **BE2**）
    :param workspace: 工作区（产物落 `jobs/<job_id>/`）
    :param job_dir: 作业目录
    :param db_path: 库文件路径（**要改素材行**的那一格用它 · 组包那一格）
    :param now: 当前时间戳（**由调用方注入** → 处理器里不许读系统时间）
    :param stage_rotation: **机位角**（弧度 · 来自**素材行** · 方案 §5.4）
    """

    job: Mapping[str, Any]
    job_id: str
    queue: str
    stage: str
    lease_epoch: int
    workspace: Workspace
    job_dir: Path
    db_path: Path
    now: str
    stage_rotation: float = 0.0


#: **阶段处理器**的签名：吃一个上下文，**要么把产物做出来，要么抛错**。
#:
#: ⚠️ **不许**在处理器里回写状态（那是 worker 循环的活）→ 处理器的成败**只由
#: 「抛不抛错」表达 → 状态机的推进**只有一处**。
StageHandler = Callable[[JobContext], None]


@dataclass(frozen=True)
class JobOutcome:
    """**一条作业的处理结果**。

    :param job_id: 作业 id
    :param result: `done`（跑完）· `failed`（失败）· `lost_lease`（**租约丢了**）
    :param stage: 处理到哪一格
    :param error: 失败原因（`None` = 没有失败）
    """

    job_id: str
    result: str
    stage: str
    error: str | None = None
