"""**worker 的测试夹具**（时钟注入 · 处理器可注入）。

⚠️ **时钟是注入的**（`tool_api.clock.FixedClock`）→ 时间字段**可断言**
（业务逻辑不读系统时间 → 守卫见 `test_determinism.py`）。

⚠️ **处理器可注入** → 断点续跑 / 崩溃恢复的用例**不依赖**真视频、不依赖 MediaPipe 权重
→ **快**且**确定**。
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from pipeline.store import Workspace
from tool_api import db
from tool_api.clock import FixedClock
from tool_api.repository import create_job
from tool_worker.contracts import JobContext, StageHandler
from tool_worker.runner import Worker, WorkerConfig

#: 固定时间戳。
NOW: str = "2026-12-27T12:00:00+00:00"
#: 稍晚的时刻（模拟「另一个进程在稍后启动」）。
LATER: str = "2026-12-27T12:10:00+00:00"


@pytest.fixture
def db_path(tmp_path: Path) -> Path:
    """**库文件**（落在临时工作区里 → 不碰真实工作区）。

    :param tmp_path: pytest 的临时目录
    :returns: 库文件路径
    """
    path = tmp_path / "workspace" / "tool.db"
    db.init_db(path)
    return path


@pytest.fixture
def workspace(tmp_path: Path) -> Workspace:
    """**工作区**（临时目录）。

    :param tmp_path: pytest 的临时目录
    :returns: 工作区
    """
    resolved = Workspace(root=tmp_path / "workspace")
    resolved.ensure_layout()
    return resolved


@pytest.fixture
def clock() -> FixedClock:
    """**固定时钟**。

    :returns: 固定时钟
    """
    return FixedClock(datetime(2026, 12, 27, 12, 0, 0, tzinfo=UTC))


def seed_job(
    db_path: Path,
    *,
    job_id: str = "job_w",
    queue: str = "inference",
    stage: str = "imported",
    now: str = NOW,
    material_id: str | None = None,
) -> None:
    """建一条作业。

    :param db_path: 库文件
    :param job_id: 作业 id
    :param queue: 队列
    :param stage: 起始 stage
    :param now: 创建时间戳
    :param material_id: 关联的素材 id（**导入 / 导出**作业带上它）
    """
    with db.session(db_path) as conn:
        create_job(
            conn,
            job_id=job_id,
            title="样例作业",
            source_kind="local",
            source="https://example.com/clip",
            queue=queue,
            out_dir=f"jobs/{job_id}",
            stage=stage,
            material_id=material_id,
            now=now,
        )


def recording_handlers(
    ran: list[str],
    *,
    products: Mapping[str, str] | None = None,
    crash_at: str | None = None,
) -> dict[str, StageHandler]:
    """**记录型的假处理器**（**注入** → 不依赖真视频 / 真权重）。

    :param ran: 记录「跑过哪些处理器」的列表（**就地追加**）
    :param products: 处理器 → 产物文件名（跑完就写一个空文件）
    :param crash_at: 在这个处理器上**模拟崩溃**（抛 `KeyboardInterrupt`
      → **不是** `Exception` → worker 的 `except Exception` **抓不到** → 模拟「进程死了」）
    :returns: 处理器映射
    """

    def make(name: str) -> StageHandler:
        def handler(context: JobContext) -> None:
            ran.append(name)
            if crash_at == name:
                raise KeyboardInterrupt(f"模拟崩溃：{name}")
            filename = (products or {}).get(name)
            if filename is not None:
                (context.job_dir / filename).write_text(
                    f'{{"stage": "{context.stage}"}}\n',
                    encoding="utf-8",
                    newline="\n",
                )

        return handler

    return {
        "ingest": make("ingest"),
        "beats": make("beats"),
        "pose": make("pose"),
        "candidates": make("candidates"),
        # ⚠️ **组包那一格**（**T21-B1**）：推理轨的**最后一格**
        # （`candidates_done` → `reviewed`）→ 少了它，推理轨的作业**跑不完**。
        "assemble": make("assemble"),
        "export": make("export"),
    }


def make_worker(
    *,
    db_path: Path,
    workspace: Workspace,
    clock: FixedClock,
    queue: str = "inference",
    handlers: Mapping[str, StageHandler] | None = None,
    max_jobs: int | None = 1,
    stale_after: float = 300.0,
    sleeper: Callable[[float], None] | None = None,
    claim: Callable[..., dict[str, Any] | None] | None = None,
    write_back: Callable[..., dict[str, Any]] | None = None,
    recover: Callable[..., list[str]] | None = None,
) -> Worker:
    """造一个 worker（**注入**时钟 / 处理器 / 领取 / 回写 / 恢复）。

    :param db_path: 库文件
    :param workspace: 工作区
    :param clock: 固定时钟
    :param queue: 队列
    :param handlers: 处理器映射（`None` = 真管线那套）
    :param max_jobs: 最多处理几条
    :param stale_after: 僵死判据（秒）
    :param sleeper: 空闲时的等待
    :param claim: 领取函数（`None` = 真函数）
    :param write_back: 回写函数（`None` = 真函数）
    :param recover: 恢复函数（`None` = 真函数）
    :returns: worker
    """
    return Worker(
        config=WorkerConfig(
            queue=queue,
            poll_interval=0.0,
            stale_after=stale_after,
            max_jobs=max_jobs,
        ),
        db_path=db_path,
        workspace=workspace,
        clock=clock,
        handlers=handlers,
        sleeper=sleeper if sleeper is not None else (lambda _seconds: None),
        claim=claim,
        write_back=write_back,
        recover=recover,
    )
