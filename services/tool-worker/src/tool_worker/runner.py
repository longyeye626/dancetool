"""**worker 的主循环**（领取 → 调度 → 回写 → 崩溃恢复）。

⚠️ **这一层只做「编排」**：领哪条、跑到哪一格、把状态写回去 —— **具体做什么**
在 `handlers` 里（管线的事）→ 两者**解耦** → 循环**可注入**（时钟 / 领取函数 /
处理函数）→ 单测不依赖真视频、不依赖 MediaPipe 权重。

**领取**：复用 `tool_api.repository.claim_next_job`（**一条 `UPDATE … RETURNING`**
→ 原子）→ **不许**另写一套领取逻辑。

**回写**：复用 `tool_api.repository.update_job`，**必须**带上
① `expected_status`（调用方读到的旧值 · 审计 **BD1**）与
② `expected_lease_epoch`（**本次领用的凭据** · 审计 **BE2**）
→ **陈旧持有者**的回写**当场被拒** → 「同一作业永不被两个 worker 同时持有可提交权」。

**崩溃恢复**：`recover_stale_jobs` 是**唯一**的「`running → queued`」入口
（审计 **BD1**）→ 它**同时递增租约世代** → 恢复前的持有者**立刻作废**。
"""

from __future__ import annotations

import logging
import sqlite3
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path
from typing import Any

from pipeline.store import Workspace
from tool_api import db, repository
from tool_api.clock import Clock, SystemClock, iso_timestamp

from .contracts import JobContext, JobOutcome, StageHandler
from .handlers import (
    ARTIFACT_HANDLERS,
    artifact_base_dir,
    build_default_handlers,
    stage_artifacts,
)
from .stages import StageStep, step_index_for_stage, steps_for

__all__ = ["Worker", "WorkerConfig"]

#: 默认的**僵死判据**（秒）—— 计划 §6.2 的「5 分钟」。
#:
#: ⚠️ **它只是启发式**（审计 **BE2**）：真正的防线是**租约世代**
#: → 即便判据**误判**（长阶段被当成僵死），**能提交回写的也只有持最新世代号的那一个**。
DEFAULT_STALE_AFTER_SECONDS: float = 300.0

#: 默认的**轮询间隔**（秒）—— 计划 §6.2「每个 worker 轮询间隔 1s；空闲时 sleep，不做忙等」。
DEFAULT_POLL_INTERVAL_SECONDS: float = 1.0


@dataclass(frozen=True)
class WorkerConfig:
    """**worker 的运行配置**。

    :param queue: 领哪条队列（`inference` / `export`）
    :param poll_interval: 空闲时的轮询间隔（秒）
    :param stale_after: 僵死判据（秒）；**只是启发式**（审计 **BE2**）
    :param max_jobs: 最多处理几条作业（`None` = 一直跑）
    """

    queue: str
    poll_interval: float = DEFAULT_POLL_INTERVAL_SECONDS
    stale_after: float = DEFAULT_STALE_AFTER_SECONDS
    max_jobs: int | None = None


class Worker:
    """**一个 worker 进程**（一条队列）。

    ⚠️ **两个 worker = 两个进程**（方案 §5.2「worker 必须独立进程」）→
    `--queue inference` 与 `--queue export` **各起一个** → 导出几分钟**不挡**推理。
    """

    def __init__(
        self,
        *,
        config: WorkerConfig,
        db_path: Path,
        workspace: Workspace,
        clock: Clock | None = None,
        handlers: Mapping[str, StageHandler] | None = None,
        claim: Callable[..., dict[str, Any] | None] | None = None,
        write_back: Callable[..., dict[str, Any]] | None = None,
        recover: Callable[..., list[str]] | None = None,
        sleeper: Callable[[float], None] | None = None,
        logger: logging.Logger | None = None,
    ) -> None:
        """建一个 worker。

        :param config: 运行配置
        :param db_path: 库文件路径
        :param workspace: 工作区
        :param clock: 注入的时钟（**默认**真实时钟；测试注入固定时钟）
        :param handlers: 阶段处理器映射（**默认** = 真管线那套）
        :param claim: 领取函数（**默认** = `repository.claim_next_job`）
        :param write_back: 回写函数（**默认** = `repository.update_job`）
        :param recover: 崩溃恢复函数（**默认** = `repository.recover_stale_jobs`）
        :param sleeper: 空闲时的等待（**默认** = `time.sleep`）
        :param logger: 日志器
        """
        self._config = config
        self._db_path = db_path
        self._workspace = workspace
        self._clock = clock if clock is not None else SystemClock()
        self._handlers = dict(handlers) if handlers is not None else build_default_handlers()
        self._claim = claim if claim is not None else repository.claim_next_job
        self._write_back = write_back if write_back is not None else repository.update_job
        self._recover = recover if recover is not None else repository.recover_stale_jobs
        self._sleeper = sleeper if sleeper is not None else time.sleep
        self._logger = logger if logger is not None else logging.getLogger("tool_worker")

    # ── 主循环 ────────────────────────────────────────────────────────

    def run(self) -> int:
        """**跑主循环**（先崩溃恢复 → 再领活）。

        :returns: 处理掉的作业条数
        """
        self.recover_stale_jobs()
        processed = 0
        while True:
            if self._config.max_jobs is not None and processed >= self._config.max_jobs:
                break
            outcome = self.run_once()
            if outcome is None:
                if self._config.max_jobs is not None:
                    # 「只跑 N 条」模式：**没活干就退出**（不空转）
                    break
                self._sleeper(self._config.poll_interval)
                continue
            processed += 1
        return processed

    def run_once(self) -> JobOutcome | None:
        """领一条作业并**跑到终态**。

        :returns: 处理结果（**没有可领的作业**时为 `None`）
        """
        now = self._now()
        with db.session(self._db_path) as conn:
            job = self._claim(conn, queue=self._config.queue, now=now)
        if job is None:
            return None
        return self.process(job)

    # ── 崩溃恢复 ──────────────────────────────────────────────────────

    def recover_stale_jobs(self) -> list[str]:
        """**崩溃恢复**：把僵死的 `running` 作业退回 `queued`（保留 `stage`）。

        ⚠️ **这是 `running → queued` 的唯一合法入口**（审计 **BD1** · P2）
        → 它**同时递增租约世代**（审计 **BE2**）→ 恢复前的持有者**立刻作废**。

        :returns: 被恢复的作业 id 列表
        """
        moment = self._clock.now()
        stale_before = iso_timestamp(moment - timedelta(seconds=self._config.stale_after))
        now = iso_timestamp(moment)
        with db.session(self._db_path) as conn:
            recovered = self._recover(
                conn,
                queue=self._config.queue,
                stale_before=stale_before,
                now=now,
            )
        for job_id in recovered:
            self._log(
                job_id,
                None,
                "warn",
                "崩溃恢复：僵死的 running 作业已退回 queued（租约世代 +1 → 旧持有者的回写会被拒）",
            )
        return list(recovered)

    # ── 处理一条作业 ──────────────────────────────────────────────────

    def process(self, job: Mapping[str, Any]) -> JobOutcome:
        """把一条**已领取**的作业跑到终态。

        :param job: 领取到的作业行
        :returns: 处理结果
        """
        job_id = str(job["id"])
        lease_epoch = int(job["lease_epoch"])
        stage = str(job["stage"])
        steps = steps_for(self._config.queue)
        index = step_index_for_stage(steps, stage)
        if index is None:
            return self._fail(
                job,
                f"阶段 {stage!r} 不在 {self._config.queue} 轨的处理范围内"
                f"（本轨的起点 = {[step.stage for step in steps]}）",
            )

        self._log(
            job_id,
            stage,
            "info",
            f"领到了作业（租约世代 = {lease_epoch} · 从 {stage!r} 继续）",
        )
        with db.session(self._db_path) as conn:
            stage_rotation = self._material_stage_rotation(conn, job)
            # ⚠️ **断点续跑判据**（计划 §5.2 · **T20-B1**）：`jobs.stage` **加上**
            #   `job_files` 登记的产物是否齐全 → **缺一即先补跑那一格**。
            #   ⚠️ **阶段机不许回退**（`jobs.stage` 单调）→ 补跑**不写** stage。
            resume_index, missing = self._resume_index(job, steps, index)
            if missing:
                self._log(
                    job_id,
                    stage,
                    "warn",
                    f"登记的产物缺失（{missing}）→ **先补跑**第 {resume_index} 格"
                    "（`jobs.stage` 不许回退 → 补跑不写 stage）",
                )
                for position in range(resume_index, index):
                    step = steps[position]
                    handler = self._handlers.get(step.handler)
                    if handler is None:
                        return self._fail(job, f"没有处理器：{step.handler!r}")
                    context = self._context(
                        job,
                        stage=step.stage,
                        lease_epoch=lease_epoch,
                        stage_rotation=stage_rotation,
                    )
                    try:
                        handler(context)
                    except Exception as exc:
                        return self._fail(job, f"{type(exc).__name__}: {exc}")
                    self._register_artifacts(job_id, step.handler, context.job_dir, job)
            for offset, step in enumerate(steps[index:], start=index):
                handler = self._handlers.get(step.handler)
                if handler is None:
                    return self._fail(job, f"没有处理器：{step.handler!r}")
                context = self._context(
                    job,
                    stage=step.stage,
                    lease_epoch=lease_epoch,
                    stage_rotation=stage_rotation,
                )
                self._log(job_id, step.stage, "info", f"开始阶段 {step.stage!r}")
                try:
                    handler(context)
                except Exception as exc:
                    return self._fail(job, f"{type(exc).__name__}: {exc}")
                # ⚠️ **登记这一格的产物**（`job_files` 表 · **T20-B1**）
                #   → 断点续跑判据（「`jobs.stage` + 产物是否齐全」）**有据可依**。
                self._register_artifacts(job_id, step.handler, context.job_dir, job)
                progress = (offset + 1) / len(steps)
                try:
                    self._write_back(
                        conn,
                        job_id,
                        stage=step.next_stage,
                        progress=progress,
                        expected_status="running",
                        expected_lease_epoch=lease_epoch,
                        now=self._now(),
                    )
                except repository.JobConflictError as exc:
                    # ⚠️ **租约丢了**（被恢复 / 被别人领走）→ **不许**再动这条作业
                    # （它现在是**别人的**）→ 只留痕，不改状态。
                    self._log(job_id, step.stage, "warn", f"租约已失效，放弃回写：{exc}")
                    return JobOutcome(job_id, "lost_lease", step.stage, str(exc))
                self._log(job_id, step.next_stage, "info", f"阶段 {step.stage!r} 完成")

            try:
                self._write_back(
                    conn,
                    job_id,
                    status="done",
                    expected_status="running",
                    expected_lease_epoch=lease_epoch,
                    now=self._now(),
                )
            except repository.JobConflictError as exc:
                self._log(job_id, steps[-1].next_stage, "warn", f"租约已失效，放弃回写：{exc}")
                return JobOutcome(job_id, "lost_lease", steps[-1].next_stage, str(exc))
        self._log(job_id, steps[-1].next_stage, "info", "全部阶段完成")
        return JobOutcome(job_id, "done", steps[-1].next_stage)

    # ── 内部 ──────────────────────────────────────────────────────────

    def _fail(self, job: Mapping[str, Any], message: str) -> JobOutcome:
        """**阶段失败** → `status = failed` + `error` 记录（**不许**吞异常）。

        :param job: 作业行
        :param message: 失败原因
        :returns: 处理结果
        """
        job_id = str(job["id"])
        stage = str(job["stage"])
        lease_epoch = int(job["lease_epoch"])
        self._log(job_id, stage, "error", message)
        try:
            with db.session(self._db_path) as conn:
                self._write_back(
                    conn,
                    job_id,
                    status="failed",
                    error=message,
                    expected_status="running",
                    expected_lease_epoch=lease_epoch,
                    now=self._now(),
                )
        except repository.JobConflictError as exc:
            # ⚠️ **租约丢了** → 这条作业**已经是别人的**了 → **不许**标成失败。
            self._log(job_id, stage, "warn", f"租约已失效，不改状态：{exc}")
            return JobOutcome(job_id, "lost_lease", stage, str(exc))
        return JobOutcome(job_id, "failed", stage, message)

    def _register_artifacts(
        self,
        job_id: str,
        handler: str,
        job_dir: Path,
        job: Mapping[str, Any],
    ) -> None:
        """**登记这一格的产物**（`job_files` 表 · 方案 §5.4 · **T20-B1**）。

        ⚠️ **为什么要有它**：作业产物在 `jobs/<job_id>/` 里 → **`jobs/` 用完即删**
        → 「这条作业产出过什么」**事后查不到** → 断点续跑**只能看 `jobs.stage`**
        （那一格的产物**可能已经不在**）→ 现在把产物清单**登记**下来。

        ⚠️ **路径存相对工作区根目录的** → 库里的行**不依赖本机绝对路径**
        → 搬运 / 比对都方便。

        :param job_id: 作业 id
        :param handler: 处理器键（这一格用的是哪个处理器）
        :param job_dir: 作业目录
        :param job: 作业行
        """
        material_id = job.get("material_id")
        material_key = material_id if isinstance(material_id, str) and material_id != "" else None
        # ⚠️ **产物目录由一处判定**（`artifact_base_dir`）：绝大多数格子落 `jobs/<job_id>/`；
        #   **导出那一格**落 `staging/<material_id>/`（`jobs/` 用完即删 → 登记会指向已删的文件）。
        base = artifact_base_dir(
            handler=handler,
            workspace=self._workspace,
            material_id=material_key,
            job_dir=job_dir,
        )
        artifacts = list(stage_artifacts(handler, base))
        if handler == "assemble" and material_key is not None:
            artifacts.append(
                ("package", self._workspace.materials_root / material_key / "package.json")
            )
        with db.session(self._db_path) as conn:
            for kind, path in artifacts:
                # ⚠️ **导出那一格：「该格应有却没有的产物」也登记**（审计 **CA3** 的导出侧）
                #   → 断点续跑判据**看得见**那一格缺了 → **先补跑那一格**
                #   （旧写法「文件不在就跳过」→ 那一格在 `job_files` 里**没有登记**
                #   → 续跑**分不开**「本来就没产物」与「产物被人删了」→ **白跑一遍** · 不报错）。
                if not path.is_file() and handler != "export":
                    continue
                repository.write_job_file(
                    conn,
                    job_id=job_id,
                    kind=kind,
                    path=path.relative_to(self._workspace.root).as_posix(),
                )

    def _resume_index(
        self,
        job: Mapping[str, Any],
        steps: tuple[StageStep, ...],
        index: int,
    ) -> tuple[int, list[str]]:
        """**断点续跑判据**（计划 §5.2 · **T20-B1**）。

        ⚠️ **为什么不能只看 `jobs.stage`**：那一格只说明「走到哪一格」
        → 那一格的产物**可能已经不在**（被人删了 / 目录被清过）
        → 续跑会**接着往下跑** → 后面每一格都**缺上游产物** → 白跑一遍。
        → 现在把 `job_files` 登记的产物**逐个核对** → 缺一即**从那一格补跑**。

        ⚠️ **阶段机不许回退**（`jobs.stage` 单调）→ 补跑**只重做那一格的活**
        → **不写** stage（否则回退会被状态机当场拒）。

        :param job: 作业行
        :param steps: 阶段计划
        :param index: 当前要跑的下标
        :returns: （缺产物的那一格的下标 · 缺了的产物清单）
        """
        job_id = str(job["id"])
        with db.session(self._db_path) as conn:
            registered = repository.list_job_files(conn, job_id)
        if not registered:
            return index, []
        missing: list[str] = []
        earliest = index
        for row in registered:
            relative = str(row["path"])
            if (self._workspace.root / relative).is_file():
                continue
            missing.append(relative)
            handler = ARTIFACT_HANDLERS.get(str(row["kind"]))
            if handler is None:
                continue
            for position, step in enumerate(steps):
                if step.handler == handler and position < earliest:
                    earliest = position
        return earliest, missing

    def _material_stage_rotation(
        self,
        conn: sqlite3.Connection,
        job: Mapping[str, Any],
    ) -> float:
        """这条作业的**机位角**（来自**素材行** · 方案 §5.4 · **T21**）。

        ⚠️ **为什么不在作业行上**：机位角是**素材级**字段（`AGENTS.md` §3.1）
        → 它的**唯一**落点是 `materials.stage_rotation` → 作业顺着 `material_id` 读它
        → **一处落点**（不是两处各说各话）。

        ⚠️ **没有关联素材**（别的入口建的作业 / 老作业）→ **0**（镜头正对舞台前方）
        → **不许猜**。

        :param conn: 数据库连接
        :param job: 作业行
        :returns: 机位角（弧度）
        """
        material_id = job.get("material_id")
        if not material_id:
            return 0.0
        material = repository.get_material(conn, str(material_id))
        if material is None:
            return 0.0
        return float(material["stage_rotation"])

    def _context(
        self,
        job: Mapping[str, Any],
        *,
        stage: str,
        lease_epoch: int,
        stage_rotation: float = 0.0,
    ) -> JobContext:
        """组装一个阶段处理的上下文。

        :param job: 作业行
        :param stage: 这一格的起点 stage
        :param lease_epoch: 租约世代号
        :param stage_rotation: 机位角（弧度 · 来自素材行）
        :returns: 上下文
        """
        job_id = str(job["id"])
        self._workspace.ensure_layout()
        job_dir = self._workspace.ensure_job(job_id)
        return JobContext(
            job=job,
            job_id=job_id,
            queue=self._config.queue,
            stage=stage,
            lease_epoch=lease_epoch,
            workspace=self._workspace,
            job_dir=job_dir,
            # ⚠️ **库文件路径也注入**（组包那一格要改**素材行**的状态位 · T21-B1）
            db_path=self._db_path,
            now=self._now(),
            stage_rotation=stage_rotation,
        )

    def _now(self) -> str:
        """当前时间戳（**由注入的时钟提供** → 可断言）。

        :returns: ISO 8601 时间戳
        """
        return iso_timestamp(self._clock.now())

    def _log(
        self,
        job_id: str,
        stage: str | None,
        level: str,
        message: str,
    ) -> None:
        """**留痕**：写 `job_logs`（方案 §5.4）+ 打到日志器。

        :param job_id: 作业 id
        :param stage: 当时的 stage（可空）
        :param level: 级别（`info` / `warn` / `error`）
        :param message: 正文
        """
        self._logger.log(
            {"info": logging.INFO, "warn": logging.WARNING, "error": logging.ERROR}[level],
            "[%s] %s",
            job_id,
            message,
        )
        with db.session(self._db_path) as conn:
            repository.write_job_log(
                conn,
                job_id=job_id,
                stage=stage,
                level=level,
                message=message,
                now=self._now(),
            )
