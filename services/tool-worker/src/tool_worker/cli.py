"""**worker 的命令行入口**（两个独立进程 · 方案 §5.2）。

用法::

    python -m tool_worker --queue inference
    python -m tool_worker --queue export

⚠️ **必须是两个进程**（方案 §5.2「Worker 必须独立进程」）：
「同一进程内串行 + 分队列」**不是分轨** → 一次几分钟的导出照样堵住推理。

⚠️ **本棒不做**：真实素材推理（**没有 MediaPipe 权重** → 姿态阶段会**明确失败**
并把原因写进 `jobs.error`）· 导出（属 **T27**）· 任何发布动作。
"""

from __future__ import annotations

import argparse
import logging
import sys
from collections.abc import Sequence
from pathlib import Path

from pipeline.store import Workspace
from tool_api import Settings, db
from tool_api.stages import QUEUES

from .runner import (
    DEFAULT_POLL_INTERVAL_SECONDS,
    DEFAULT_STALE_AFTER_SECONDS,
    Worker,
    WorkerConfig,
)

__all__ = ["build_parser", "main"]


def build_parser() -> argparse.ArgumentParser:
    """建命令行解析器。

    :returns: 解析器
    """
    parser = argparse.ArgumentParser(
        prog="tool-worker",
        description="DanceTool 工具端 worker（一条队列一个进程）",
    )
    parser.add_argument(
        "--queue",
        choices=list(QUEUES),
        required=True,
        help="领哪条队列（inference = 推理 · export = 导出）",
    )
    parser.add_argument(
        "--workspace",
        type=Path,
        default=Path("workspace"),
        help="工作区根目录（默认 workspace/）",
    )
    parser.add_argument(
        "--poll-interval",
        type=float,
        default=DEFAULT_POLL_INTERVAL_SECONDS,
        help="空闲时的轮询间隔（秒；默认 1）",
    )
    parser.add_argument(
        "--stale-after",
        type=float,
        default=DEFAULT_STALE_AFTER_SECONDS,
        help="僵死判据（秒；默认 300 —— **只是启发式**，权威防线是租约世代）",
    )
    parser.add_argument(
        "--max-jobs",
        type=int,
        default=None,
        help="最多处理几条作业就退出（默认 = 一直跑）",
    )
    parser.add_argument(
        "--log-level",
        default="INFO",
        help="日志级别（默认 INFO）",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """**worker 的入口**。

    :param argv: 命令行参数（`None` = 取 `sys.argv`）
    :returns: 退出码（0 = 正常退出）
    """
    args = build_parser().parse_args(argv)
    logging.basicConfig(
        level=str(args.log_level).upper(),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    logger = logging.getLogger("tool_worker")

    settings = Settings(workspace_root=args.workspace)
    db.init_db(settings.db_path)
    workspace = Workspace(root=settings.workspace_root)
    workspace.ensure_layout()

    config = WorkerConfig(
        queue=args.queue,
        poll_interval=args.poll_interval,
        stale_after=args.stale_after,
        max_jobs=args.max_jobs,
    )
    worker = Worker(
        config=config,
        db_path=settings.db_path,
        workspace=workspace,
        logger=logger,
    )
    logger.info(
        "worker 启动：队列 = %s · 工作区 = %s · 库 = %s",
        config.queue,
        settings.workspace_root,
        settings.db_path,
    )
    try:
        processed = worker.run()
    except KeyboardInterrupt:
        logger.info("收到中断信号 → 退出")
        return 0
    logger.info("worker 退出：处理了 %s 条作业", processed)
    return 0


if __name__ == "__main__":
    sys.exit(main())
