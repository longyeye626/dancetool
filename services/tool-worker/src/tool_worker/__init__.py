"""工具端 worker。

红线（`AGENTS.md` §9 工具清单）：推理与导出是**两个独立进程**
（`--queue inference` / `--queue export`），不是同进程内串行 + 分队列。
"""

from __future__ import annotations

from .contracts import (
    JobContext,
    JobOutcome,
    StageConflictError,
    StageHandler,
    StageInputMissingError,
    StageNotImplementedError,
)
from .handlers import build_default_handlers
from .runner import Worker, WorkerConfig
from .stages import EXPORT_STEPS, INFERENCE_STEPS, QUEUE_STEPS, StageStep, steps_for

__all__ = [
    "EXPORT_STEPS",
    "INFERENCE_STEPS",
    "QUEUE_STEPS",
    "JobContext",
    "JobOutcome",
    "StageConflictError",
    "StageHandler",
    "StageInputMissingError",
    "StageNotImplementedError",
    "StageStep",
    "Worker",
    "WorkerConfig",
    "build_default_handlers",
    "steps_for",
]
