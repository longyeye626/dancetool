"""**数据访问层**（四张表的读写 + **原子队列领取**）。

**这一层是「运行期有牙」的那一层**（审计 **AM1 · P2** 的同款口径）：
此前 `pipeline.store.attach_license()` **只有测试在调** → 红线在**生产路径上没有牙**
→ 本棒把**素材登记**（`app.py` 的路由）接到它上面 → 它**有真实的生产调用方**。

**原子队列领取**（实施计划 §6.2 写死的写法）：

```sql
UPDATE jobs SET status='running', updated_at=?
 WHERE id = (SELECT id FROM jobs WHERE status='queued' AND queue=?
             ORDER BY created_at, rowid LIMIT 1)
 RETURNING id;
```

⚠️ **为什么必须是「一条 UPDATE … RETURNING」而不是「先 SELECT 再 UPDATE」**：
后者是**竞态**（两个 worker 都 SELECT 到同一条 → 都去 UPDATE → 同一条被领两次）
→ 必须**一条语句**完成「选中 + 占住」。
⚠️ **`BEGIN IMMEDIATE` 是「额外的加锁保险」，不是原子性的必要条件**（审计 **BA7** · P3）：
**单语句**（一条 `UPDATE … RETURNING`）本身就是原子的 → 去掉 `BEGIN IMMEDIATE` **仍然是原子的**
（审计方实测：去掉后变异**存活** → 「**必须**先 `BEGIN IMMEDIATE`」那句**措辞过强**）。
→ 本实现**照用**它（读与写都在写锁内 → 更稳），但**不依赖**它 → 文档不许写成「必须」。
⚠️ **领取顺序 = FIFO**（`ORDER BY created_at, rowid`）：`created_at` 只到**秒**
→ 同秒内的次序靠 **`rowid`**（SQLite 的**单调插入序**）→ **不许**用 `id` 当次序
（`id` 的尾段是**短随机** · 审计 **BA3** / **BA8** → 按 id 排 = 同秒内**随机**）。
"""

from __future__ import annotations

import base64
import binascii
import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Final

from pipeline.assemble import AssembleError, assert_material_artifacts
from pipeline.store import (
    InvalidIdentifierError,
    NonAsciiFilenameError,
    Workspace,
    attach_license,
    validate_material_id,
)

from .stages import (
    CLEAR_ERROR_SOURCES,
    CONFLICT_REASON_DUPLICATE_MATERIAL,
    CONFLICT_REASON_LEASE_GENERATION_MISMATCH,
    CONFLICT_REASON_MATERIAL_STATE_CONFLICT,
    CONFLICT_REASON_MISSING_CREDENTIAL,
    CONFLICT_REASON_STAGE_CONFLICT,
    CONFLICT_REASON_STAGE_TRANSITION_INVALID,
    CONFLICT_REASON_STATUS_CONFLICT,
    CONFLICT_REASON_STATUS_TRANSITION_INVALID,
    CONFLICT_REASON_WRITE_CONFLICT,
    CONTENT_KINDS,
    EXPORTABLE_MATERIAL_STATUSES,
    JOB_LOG_LEVELS,
    JOB_STATUSES,
    MATERIAL_STATUS_TAKEDOWN,
    QUEUES,
    REQUEUE_SOURCES,
    REVIEW_FIELDS,
    SOURCE_KINDS,
    STAGES,
    JobStatusTransitionError,
    MaterialStatusTransitionError,
    StageTransitionError,
    assert_material_status_transition,
    assert_publishable,
    assert_stage_transition,
    assert_status_transition,
    resolve_source_kind,
)

__all__ = [
    "CONFLICT_REASON_LEASE_GENERATION_MISMATCH",
    "CONFLICT_REASON_MISSING_CREDENTIAL",
    "CONFLICT_REASON_STAGE_CONFLICT",
    "CONFLICT_REASON_STAGE_TRANSITION_INVALID",
    "CONFLICT_REASON_STATUS_CONFLICT",
    "CONFLICT_REASON_STATUS_TRANSITION_INVALID",
    "CONFLICT_REASON_WRITE_CONFLICT",
    "DuplicateMaterialError",
    "ImportMaterial",
    "JobConflictError",
    "JobNotFoundError",
    "JobStatusTransitionError",
    "MaterialNotFoundError",
    "MaterialStateConflictError",
    "MaterialStatusTransitionError",
    "ReviewFieldMissingError",
    "claim_next_job",
    "clear_job_error",
    "compare_and_set_material_status",
    "compare_and_set_material_status_to_exported",
    "create_export_job",
    "create_import",
    "create_job",
    "create_request",
    "get_job",
    "get_material",
    "get_setting",
    "list_job_logs",
    "list_jobs",
    "list_materials",
    "list_requests",
    "list_settings",
    "recover_stale_jobs",
    "register_material",
    "requeue_job",
    "set_material_content_kind",
    "set_material_status",
    "set_setting",
    "takedown_materials",
    "update_job",
    "update_request",
    "write_job_log",
]

# ⚠️ **审核字段必填清单住在 `stages.REVIEW_FIELDS`**（审计 **BD2** · P3）：
# 登记层（`register_material`）与发布层（`assert_publishable`）**用同一份**
# → 「登记时必填」与「发布前必查」不许各写一份（各写一份 = 几层各说各话、都不报错）。
# → 这里**重新导出**，方便调用方 `from tool_api.repository import REVIEW_FIELDS`。


class _Unset:
    """**「未提供」的哨兵**（区分「未提供」与「显式 null」 · 审计 **BA5**）。

    ⚠️ **为什么需要**：\`None\` 同时表示「不修改」与「清空」→ **失败原因永远擦不掉**
    （重试成功后作业仍然显示「失败：boom」→ **状态标签与事实不符**）。
    """

    __slots__ = ()

    def __repr__(self) -> str:
        """哨兵的 repr。

        :returns: 文本
        """
        return "UNSET"

    def __bool__(self) -> bool:
        """恒为假（像 \`None\` 一样「什么都不是」）。

        :returns: \`False\`
        """
        return False


#: 「未提供」的哨兵实例（**唯一的那个**）。
UNSET: Final[_Unset] = _Unset()

#: **凭据要求的作用域**（审计 **BF1** · P2）：**写这几列都要带「本次领用的凭据」**。
#:
#: ⚠️ **必须是「任何写 `jobs` 行的路径」**：曾经只守 `status` / `stage`
#: → `progress` / `error` **裸奔** → **陈旧持有者能改写别人的作业**
#: （`error` 尤其危险：它是**失败原因** → 失败原因**擦得掉**
#: → **界面显示与事实不符** · **不报错**）。
#: ⚠️ **一列都不写**（只刷 `updated_at`）**也算写这一行** → 同样要凭据。
#: ⚠️ **改这一份 = 改口径** → 必须**同批**改守门断言（`tests/test_job_lease.py` 的三条）。
_CREDENTIAL_SCOPE: Final[frozenset[str]] = frozenset({"stage", "status", "progress", "error"})


class JobNotFoundError(RuntimeError):
    """作业不存在。"""


#: **并发冲突的机器可读拒因码**（审计 **BH2** · P3 · **守门断言的锚点**）。
#:
#: ⚠️ **为什么要有它**：守门断言若写成「诊断必须**逐字**长这样」
#: → 将来做**正常的措辞打磨**会被守门拦住 → 实施方要么不改措辞、要么**改断言**
#: → 后者就是「**守门被静默收窄**」那条路的入口（审计 **BG2 / BG5** 同族）。
#: → 所以拒因必须有**机器可读的一份**（`reason`）→ 断言打**它**，**不打措辞**。
#:
#: ⚠️ **这些码的**定义**已经搬到 `stages`**（审计 **BK3** · P3）——
#: 「码 → 类别」的映射要**唯一真相源** → 本模块**直接 import**（调用方的
#: `repository.CONFLICT_REASON_*` 访问路径**不变** → 既有调用方与守门**不用改**）。


class JobConflictError(RuntimeError):
    """**并发冲突**：回写时旧值已被别的写者改动 → **当场拒绝**（不许静默覆盖）。

    ⚠️ **谁抛它**：`repository.update_job` 的**比较并交换**落空时（审计 **BC1** · P2）——
    典型场景 = 「拿旧 `status` 回写」→ **影响 0 行** → **当场拒绝**，
    **不许**把别人的推进成果（`running`）写回旧值（`queued`）。

    ⚠️ **`reason` = 拒因的机器可读码**（审计 **BH2** · P3）：它让「两种拒因**可区分**」
    这条判据**不依赖中文措辞** → 守门断言打**它**（`tests/test_job_lease.py`）。
    """

    def __init__(self, message: str, *, reason: str = CONFLICT_REASON_WRITE_CONFLICT) -> None:
        """建一条并发冲突。

        :param message: 诊断正文（**给人看** · 措辞可以改）
        :param reason: **拒因码**（**给机器看** · 守门断言打它）
        """
        super().__init__(message)
        self.reason = reason


class MaterialNotFoundError(RuntimeError):
    """素材不存在。"""


class DuplicateMaterialError(RuntimeError):
    """素材 id 已存在（登记不允许覆盖既有记录）。

    ⚠️ **拒因码 = `CONFLICT_REASON_DUPLICATE_MATERIAL`**（审计 **BK3** · P3）→
    409 的响应体里**带结构化的 `reason`** → 前端**读字段**、**不解析字符串**。
    """

    #: **拒因码**（409 的结构化字段）。
    reason: str = CONFLICT_REASON_DUPLICATE_MATERIAL


class MaterialStateConflictError(RuntimeError):
    """**素材的状态位**不允许做这件事（如：没审核过就导出）。

    ⚠️ **拒因码 = `CONFLICT_REASON_MATERIAL_STATE_CONFLICT`**（审计 **BK3** · P3）。
    """

    #: **拒因码**（409 的结构化字段）。
    reason: str = CONFLICT_REASON_MATERIAL_STATE_CONFLICT


class ReviewFieldMissingError(ValueError):
    """**审核字段缺失** → **拒绝登记**（不是警告）。"""


def _row_to_dict(row: sqlite3.Row | None) -> dict[str, Any] | None:
    """把一行转成字典。

    :param row: 数据库行
    :returns: 字典（无行时为 `None`）
    """
    return dict(row) if row is not None else None


def create_job(
    conn: sqlite3.Connection,
    *,
    job_id: str,
    title: str,
    source_kind: str,
    source: str,
    queue: str,
    out_dir: str,
    now: str,
    stage: str = "imported",
    material_id: str | None = None,
) -> dict[str, Any]:
    """建一条作业（**入队即 `queued`** · 起始 stage 可指定）。

    ⚠️ **起始 stage = 「这条作业从哪一格开始」**（不是「跳级」）：
    · **推理轨**的作业从 `imported` 起（默认）→ 跑完整条推理链；
    · **导出轨**的作业从 `reviewed` 起（它的素材**已经过人工审核**）
      → 导出货 worker 直接接在 `reviewed → exported` 这一格上
      （方案 §5.2 的两条轨 · 导出轨的创建入口属 **T21**）。
    → **stage 机管的是「迁移」**（不许跳级 / 不许回退），**创建时的起点不算迁移**。

    :param conn: 数据库连接
    :param job_id: 作业 id
    :param title: 标题（工具前端显示用）
    :param source_kind: `url` / `local`
    :param source: 来源（URL 或本地路径）
    :param queue: 队列（`inference` / `export`）
    :param out_dir: 作业输出目录（**工作区相对路径**）
    :param now: 创建时间戳（**由调用方注入**）
    :param stage: 起始 stage（**默认** `imported`）
    :param material_id: 关联的素材 id（**导入 / 导出**作业带上它 → 作业侧能读到机位）
    :returns: 作业行
    :raises ValueError: `queue` 或 `stage` 不合法时
    """
    if queue not in QUEUES:
        raise ValueError(f"queue 不合法：{queue!r}（取值机 = {QUEUES}）")
    if stage not in STAGES:
        raise ValueError(f"stage 不合法：{stage!r}（取值机 = {STAGES}）")
    conn.execute(
        "INSERT INTO jobs (id, title, source_kind, source, queue, status, stage, progress,"
        " error, out_dir, material_id, created_at, updated_at)"
        " VALUES (?, ?, ?, ?, ?, 'queued', ?, 0, NULL, ?, ?, ?, ?)",
        (job_id, title, source_kind, source, queue, stage, out_dir, material_id, now, now),
    )
    job = get_job(conn, job_id)
    assert job is not None
    return job


def get_job(conn: sqlite3.Connection, job_id: str) -> dict[str, Any] | None:
    """取一条作业。

    :param conn: 数据库连接
    :param job_id: 作业 id
    :returns: 作业行（不存在时为 `None`）
    """
    return _row_to_dict(conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone())


def list_jobs(
    conn: sqlite3.Connection,
    *,
    status: str | None = None,
    queue: str | None = None,
    limit: int = 50,
) -> list[dict[str, Any]]:
    """列作业（可按状态 / 队列筛选）。

    :param conn: 数据库连接
    :param status: 状态筛选（`None` = 不筛）
    :param queue: 队列筛选（`None` = 不筛）
    :param limit: 条数上限
    :returns: 作业行列表（按创建时间升序 → 先创建的在前）
    """
    clauses: list[str] = []
    params: list[Any] = []
    if status is not None:
        clauses.append("status = ?")
        params.append(status)
    if queue is not None:
        clauses.append("queue = ?")
        params.append(queue)
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    params.append(limit)
    # ⚠️ **次序 = FIFO**（审计 **BA8**）：同秒内按 `rowid`（**单调插入序**），
    # **不按 `id`**（`id` 尾段是短随机 → 按 id 排 = 同秒内随机）。
    rows = conn.execute(
        f"SELECT * FROM jobs{where} ORDER BY created_at, rowid LIMIT ?",
        params,
    ).fetchall()
    return [dict(row) for row in rows]


def find_latest_job_for_material(
    conn: sqlite3.Connection, material_id: str
) -> dict[str, Any] | None:
    """找出**最近一条**与该素材关联的作业（编辑台的代理视频端点用）。

    ⚠️ **为什么按 `material_id` 反查**：代理视频落在 `jobs/<job_id>/proxy.mp4`
    （**作业目录**，不是素材目录）→ 要拿到它就得先知道**哪条作业**做的这条素材
    → `jobs.material_id` 就是那条连接线（`AGENTS.md` §5 规则 2：源片不进素材库）。

    ⚠️ **次序**：`created_at` 倒序 → 取**最近**那条（同秒内按 `rowid` 倒序
    → 后插入的在前）→ 与 `list_jobs` 的 FIFO 口径相反是**故意的**（这里要「最新的那次」）。

    :param conn: 数据库连接
    :param material_id: 素材 id
    :returns: 作业行（没有关联作业时为 `None`）
    """
    row = conn.execute(
        "SELECT * FROM jobs WHERE material_id = ? ORDER BY created_at DESC, rowid DESC LIMIT 1",
        (material_id,),
    ).fetchone()
    return _row_to_dict(row)


def update_job(
    conn: sqlite3.Connection,
    job_id: str,
    *,
    stage: str | None = None,
    progress: float | None = None,
    status: str | None = None,
    expected_status: str | None = None,
    expected_lease_epoch: int | None = None,
    error: _Unset | str | None = UNSET,
    now: str,
) -> dict[str, Any]:
    """回写作业的**状态与进度**（**stage 机在这里生效**）。

    ⚠️ **不许跳级 / 不许回退** → 抛 `StageTransitionError`（由 API 层转成 409）。

    ⚠️ **「只写调用方明确提供的列」**（审计 **BC1** · P2 · TOCTOU）：
    旧写法把「函数开头那次 SELECT 读到的**陈旧值**」**无条件写回**（`status` / `progress` /
    `error` 三列）→ 并发下 `status` 可从 `running` **倒退**到 `queued`
    → **同一条作业可被两个 worker 重复领取**（**不报错**）→ 本版改成**动态 SET 子句**：

    | 参数 | 未提供 | 显式提供 |
    |---|---|---|
    | `stage` | **不写 stage 列** | 写 + **比较并交换**（`WHERE … AND stage = <旧值>`） |
    | `status` | **不写 status 列** | 写 + **比较并交换**（`WHERE … AND status = <期望旧值>`） |
    | `progress` | **不写 progress 列** | 写（取值域 `0..1`） |
    | `error` | **不写 error 列**（哨兵 `UNSET`） | 写（**显式 `None` = 清空** · 审计 **BA5**） |
    | `updated_at` | —— | **总是**写（= 本次写入的时刻，**不是**读出来的旧值） |

    ⚠️ **凭据要求的作用域 = 「任何写 `jobs` 行的路径」**（审计 **BF1** · P2）：
    | 写入了 | 作业**已被领用**时 | 作业**从未被领用**时 |
    |---|---|---|
    | `stage` / `status` / `progress` / `error` | **必须**带 `expected_lease_epoch`
    （否则**当场拒** · 409） | **不要求**（没有持有者） |
    | 一列都不写（只刷 `updated_at`） | 同上（**也写这一行**） | 不要求 |

    ⚠️ **「已被领用了吗」由**写的那一刻**判**（审计 **BF2** · P2）：
    判定在 **WHERE 的 `lease_epoch` 条件**里 → 影响 0 行 → **当场拒**；
    **不许**拿函数自己那一刻的读当前提（那是**窄窗 CAS** · 审计 **BD1** 揭过的坑）。

    ⚠️ **比较并交换的落点**（审计 **BA4** / **BC1** / **BD1**）：
    `stage` 与 `status` 是**会被并发改动**的状态列 → 写它们时 WHERE **带旧值条件**
    + **检查受影响行数** → 并发下影响 **0 行**
    → **当场拒绝**（`stage` → `StageTransitionError`；`status` → `JobConflictError`），
    **不许静默覆盖**、**不许把别人的推进成果写回旧值**。

    ⚠️ **`status` 的比较基准 =「调用方读到的旧值」**（审计 **BD1** · P2 · **本版的要害**）：
    旧写法的 WHERE 里的旧值取自**函数自己那一刻的读** → 那是**函数内窄窗**的 CAS
    → 对「**调用方跨调用间隙持有的陈旧 `status`」**零防护
    → `status` 从 `running` **倒退**到 `queued` → **同一条作业被两个 worker 同时持有**；
    并发的**取消**被 worker 的回写**静默覆盖**成 `done`（**都不报错**）。
    → 本版要求调用方**带上它读到的旧值** `expected_status`（**没带就不许写 `status`**）
    → WHERE 用**调用方的旧值** → **陈旧的回写当场被拒**（影响 0 行 → `JobConflictError`）。
    ⚠️ **不许用函数现读值兜底**（那就是旧写法）→ 缺 `expected_status` = **当场拒**（`ValueError`）。
    ⚠️ **再叠一层单调状态机**（`assert_status_transition` · 审计 **BD1** 的推荐）：
    「**哪些迁移合法**」与「**谁在什么时候看到的什么**」是两件事 → 两层都守。
    （终态 `done` / `failed` / `canceled` **一旦写入就不许被覆盖**。）

    :param conn: 数据库连接
    :param job_id: 作业 id
    :param stage: 目标 stage（`None` = **不写 stage 列**）
    :param progress: 进度（0 ~ 1 · `None` = **不写 progress 列**）
    :param status: 目标状态（`None` = **不写 status 列**）
    :param expected_status: **调用方读到的旧 `status`**（写 `status` 时**必填** · 审计 **BD1**）
    :param expected_lease_epoch: **本次领用的租约世代号**（**写 `jobs` 行时必填**
      · 审计 **BE2** / **BF1**）——“同一作业永不被两个 worker 同时持有”的**权威**线防
      （**没带** → 作业已被领用时**当场拒** · **409**）
    :param error: 错误信息（**未提供** = 不改 · **显式 \`None\`** = 清空 · 审计 **BA5**）
    :param now: 更新时间戳（**由调用方注入**）
    :returns: 更新后的作业行
    :raises JobNotFoundError: 作业不存在时
    :raises StageTransitionError: stage 跳级 / 回退 / **并发冲突**时
    :raises JobConflictError: `status` 的**陈旧回写**被拒时（审计 **BC1** / **BD1**）
    :raises JobStatusTransitionError: `status` 的**迁移不合法**时（审计 **BD1**）
    """
    current = get_job(conn, job_id)
    if current is None:
        raise JobNotFoundError(f"作业不存在：{job_id}")

    set_clauses: list[str] = []
    set_params: list[Any] = []
    # ⚠️ **本次写了哪几列**（审计 **BF1** · P2）→ 凭据要求的作用域由它算出来。
    written_columns: list[str] = []
    where_clauses: list[str] = ["id = ?"]
    where_params: list[Any] = [job_id]

    if stage is not None:
        if stage not in STAGES:
            raise ValueError(f"stage 不合法：{stage!r}")
        if stage != current["stage"]:
            assert_stage_transition(str(current["stage"]), stage)
        set_clauses.append("stage = ?")
        set_params.append(stage)
        written_columns.append("stage")
        # ⚠️ **比较并交换**（审计 **BA4**）：WHERE 带**旧 stage** → 并发下影响 0 行 → 当场拒绝。
        where_clauses.append("stage = ?")
        where_params.append(current["stage"])

    if status is not None:
        if status not in JOB_STATUSES:
            raise ValueError(f"status 不合法：{status!r}")
        # ⚠️ **比较基准必须是「调用方读到的旧值」**（审计 **BD1** · P2）：
        # 旧写法拿**函数自己那一刻的读**当基准 → 只挡住「函数内那一瞬」的并发
        # → 跨调用间隙的陈旧回写**照样被接受** → `status` 倒退 → 同一个作业被两个 worker 持有。
        if expected_status is None:
            raise ValueError(
                "写 status 必须带 expected_status（调用方读到的旧值）"
                "（审计 BD1：比较的基准必须是调用方看到的旧值，"
                "不许用函数现读值兜底 —— 那是窄窗 CAS）"
            )
        if expected_status not in JOB_STATUSES:
            raise ValueError(f"expected_status 不合法：{expected_status!r}")
        # ⚠️ **单调状态机**（审计 **BD1** 的推荐 · 与 CAS 叠加）：
        # 「哪些迁移合法」与「谁在什么时候看到的什么」是两件事 → 两层都守。
        # （终态一旦写入就不许被覆盖；`running → queued` 只许走显式的崩溃恢复入口。）
        assert_status_transition(expected_status, status)
        set_clauses.append("status = ?")
        set_params.append(status)
        written_columns.append("status")
        # ⚠️ **比较并交换**（审计 **BC1** / **BD1**）：WHERE 带**调用方的期望旧 status**
        # → 「拿陈旧旧值回写」的写者**影响 0 行** → **当场拒绝**（不许把状态写回旧值）。
        where_clauses.append("status = ?")
        where_params.append(expected_status)

    # ⚠️ **租约世代（`lease_epoch`）的校验**（审计 **BE2** · P3）：
    # 「同一条作业永不被两个 worker 同时持有」**只比 `status` 是不够的** ——
    # 「崩溃恢复 → 重新领取」之后，库里的 `status` 又回到**同一个值**（`running`）
    # → **恢复前**那个持有者（陈旧持有者）拿手里的旧值回写**照样被接受**（BD1 的标题后果仍可达）。
    # → 写 `jobs` 行时**必须**带上「**本次领用的凭据**」（`expected_lease_epoch`）。
    # ⚠️ **校验顺序 = 在状态机之后**：先判「这次迁移**语义上**合不合法」
    #   （`JobStatusTransitionError`），再判「你**是不是持有者**」（`JobConflictError`）
    #   → 两类错的**语义**不混（审计 BD1 / BE2 各守一条）。
    if expected_lease_epoch is not None:
        if isinstance(expected_lease_epoch, bool) or not isinstance(expected_lease_epoch, int):
            raise ValueError(f"expected_lease_epoch 不合法：{expected_lease_epoch!r}（必须是整数）")
        if expected_lease_epoch < 0:
            raise ValueError(f"expected_lease_epoch 不合法：{expected_lease_epoch!r}（不许为负）")

    if progress is not None:
        # ⚠️ **取值域 = 0..1**（计划 §6.2「进度写库：progress 0..1」）→ 仓储层**当场拒**。
        if not 0.0 <= progress <= 1.0:
            raise ValueError(f"progress 越界：{progress!r}（取值域 = 0..1 · 计划 §6.2）")
        set_clauses.append("progress = ?")
        set_params.append(progress)
        written_columns.append("progress")

    if not isinstance(error, _Unset):
        # ⚠️ **「未提供」≠「显式 null」**（审计 **BA5**）：`error=None` 是**清空**，
        # 「没传 error」才是**不改** → 失败原因**擦得掉**。
        set_clauses.append("error = ?")
        set_params.append(error)
        written_columns.append("error")

    # ⚠️ **凭据要求的作用域 = 「任何写 `jobs` 行的路径」**（审计 **BF1** · P2）：
    #   曾经只守 `status` / `stage` → `progress` / `error` **裸奔**
    #   → **陈旧持有者能改写别人的作业**（`error` = **失败原因** → **擦得掉**
    #   → **界面显示与事实不符** · **不报错**）。
    #   → 作用域由 `_CREDENTIAL_SCOPE` **写死**（改它 = 改口径 → 必须同批改守门断言）。
    # ⚠️ **一列都不写**（只刷 `updated_at`）**也算写这一行** → 同样要凭据
    #   （否则「非持有者刷新 `updated_at`」能把**崩溃恢复的僵死判据**顶掉）。
    needs_credential = bool(_CREDENTIAL_SCOPE.intersection(written_columns)) or not written_columns
    if needs_credential:
        # ⚠️ **「这条作业已被领用了吗」由「写的那一刻」判**（审计 **BF2** · P2）：
        #   **不许**拿**函数自己那一刻的读**（`current["lease_epoch"]`）当前提
        #   → 那就是**窄窗 CAS**（审计 **BD1** 揭过的那个坑）：
        #   「读」与「写」之间别的 worker 领取了它（世代 +1）→ 前提**仍按旧读值**走
        #   → 缺凭据那条拒**不触发** → 回写**被接受** → **两个持有者同时推进同一条作业**。
        #   → 判定交给 **WHERE 的 `lease_epoch` 条件**（影响 0 行 → **当场拒**）：
        #     · **给了世代** → `lease_epoch = <调用方领到的号>`（比世代 · 审计 BE2）
        #     · **没给世代** → `lease_epoch = 0`（**只许**「此刻确实未被领用」这一分支
        #       → 一旦已被领用 → 影响 0 行 → **当场拒**）
        where_clauses.append("lease_epoch = ?")
        where_params.append(0 if expected_lease_epoch is None else expected_lease_epoch)

    # ⚠️ `updated_at` **总是**写 —— 它记的是**本次写入的时刻**（调用方注入），
    # **不是**读出来的旧值 → 不属于「陈旧写回」那一族。
    set_clauses.append("updated_at = ?")
    set_params.append(now)

    cursor = conn.execute(
        "UPDATE jobs SET " + ", ".join(set_clauses) + " WHERE " + " AND ".join(where_clauses),
        (*set_params, *where_params),
    )
    if cursor.rowcount == 0:
        _raise_write_conflict(
            conn,
            job_id,
            current,
            stage=stage,
            status=status,
            expected_status=expected_status,
            expected_lease_epoch=expected_lease_epoch,
            written_columns=written_columns,
        )

    updated = get_job(conn, job_id)
    assert updated is not None
    return updated


def _raise_write_conflict(
    conn: sqlite3.Connection,
    job_id: str,
    current: dict[str, Any],
    *,
    stage: str | None,
    status: str | None,
    expected_status: str | None,
    expected_lease_epoch: int | None = None,
    written_columns: Sequence[str] = (),
) -> None:
    """**回写影响 0 行** → 判定原因并抛错（**不许静默覆盖**）。

    ⚠️ **为什么要有这一层**：`UPDATE … WHERE id = ? AND <旧值> = ?` 影响 0 行有**两种**原因
    （**作业没了** / **旧值已被别人改掉**）→ 两者**语义不同** → 不许都报同一个错。

    ⚠️ **`status` 的比较基准 = 调用方的 `expected_status`**（审计 **BD1**）：
    **不是**函数自己那一刻读到的 `current["status"]` → 否则报出来的信息会**掩盖**真正的成因
    （调用方拿着的是**更早**的旧值 → 它才是那个被拒的前提）。

    :param conn: 数据库连接
    :param job_id: 作业 id
    :param current: 回写**前**读到的那一行
    :param stage: 本次回写指定的 stage（`None` = 未提供）
    :param status: 本次回写指定的状态（`None` = 未提供）
    :param expected_status: **调用方读到的旧状态**（写 `status` 时必填 · 审计 **BD1**）
    :param expected_lease_epoch: **调用方领用时拿到的租约世代号**（审计 **BE2**）
    :param written_columns: 本次回写**动了哪几列**（审计 **BF1** · 凭据要求的作用域）
    :raises JobNotFoundError: 作业不存在时
    :raises StageTransitionError: `stage` 已被别的写者改动时
    :raises JobConflictError: `status` 或**租约世代**已被别的写者改动时 · **缺凭据**时
    """
    latest = get_job(conn, job_id)
    if latest is None:
        raise JobNotFoundError(f"作业不存在：{job_id}")
    if expected_lease_epoch is not None and int(latest["lease_epoch"]) != expected_lease_epoch:
        # ⚠️ **租约世代变了 = 持有权易主了**（审计 **BE2**）→ 这是**首要**成因。
        raise JobConflictError(
            f"并发冲突：作业 {job_id} 的租约世代已变"
            f"（本次期望的旧 lease_epoch = {expected_lease_epoch}，"
            f"库里现在是 {latest['lease_epoch']}）"
            "→ 本次回写被拒（审计 BE2：陈旧持有者的回写必须被拒）",
            reason=CONFLICT_REASON_LEASE_GENERATION_MISMATCH,
        )
    needs_credential = bool(_CREDENTIAL_SCOPE.intersection(written_columns)) or not written_columns
    if needs_credential and expected_lease_epoch is None and int(latest["lease_epoch"]) > 0:
        # ⚠️ **缺凭据 = 你不是持有者 = 并发冲突**（**不是** 400）→ **409**：
        # 「这条作业已经被别人领走」→ **审计 BD1「同类冲突要有语义 → 409」**。
        # ⚠️ **这里读的是「写失败之后」的库状态**（诊断用）→ **判定本身在 WHERE 里**
        #   （审计 **BF2**：前提判定不许用函数现读值兜底）→ 本分支只负责**把原因说清楚**。
        written = " / ".join(written_columns) or "（只刷 updated_at）"
        raise JobConflictError(
            f"并发冲突：作业 {job_id} 已被领用（lease_epoch = {int(latest['lease_epoch'])}）"
            f"→ 写 {written} 必须带 expected_lease_epoch"
            "（本次领用的凭据）"
            "（审计 BE2 / BF1：同一作业永不被两个 worker 同时持有，要靠租约世代；"
            "BF1：凭据要求覆盖任何写 jobs 行的路径 —— progress / error 也不许裸奔）",
            reason=CONFLICT_REASON_MISSING_CREDENTIAL,
        )
    if stage is not None and latest["stage"] != current["stage"]:
        # ⚠️ **拒因码 = `stage_conflict`**（审计 **BI2** · P3）：stage 类的 409
        # 以前**一个码都没有** → 前端只能按**中文措辞**分流「别人改过」与「你写错了」
        # → 措辞打磨还会让守门变脆 → 现在**机器可读**（与 status 族的码**分开**）。
        raise StageTransitionError(
            f"并发冲突：作业 {job_id} 的 stage 已被别的写者改动"
            f"（本次期望的旧 stage = {current['stage']!r}）→ 本次回写被拒"
            "（审计 BA4：并发回退必须被拒，不许静默覆盖）",
            reason=CONFLICT_REASON_STAGE_CONFLICT,
        )
    if status is not None and expected_status is not None and latest["status"] != expected_status:
        raise JobConflictError(
            f"并发冲突：作业 {job_id} 的 status 已被别的写者改动"
            f"（本次期望的旧 status = {expected_status!r}，库里现在是 {latest['status']!r}）"
            "→ 本次回写被拒（审计 BD1：陈旧回写必须被拒，不许把状态写回旧值）",
            reason=CONFLICT_REASON_STATUS_CONFLICT,
        )
    raise JobConflictError(f"并发冲突：作业 {job_id} 的回写影响 0 行 → 本次回写被拒")


def claim_next_job(
    conn: sqlite3.Connection,
    *,
    queue: str,
    now: str,
) -> dict[str, Any] | None:
    """**原子**领取一条该队列的作业（`queued` → `running`）。

    ⚠️ **同时递增 `lease_epoch`（租约世代）**（审计 **BE2** · P3）→ 返回的行里带
    `lease_epoch` → 它就是「**本次领用的凭据**」→ **回写时必须带上它**
    → 「恢复 → 重新领取」之后的**陈旧持有者**的回写**当场被拒**。

    ⚠️ **原子性的关键是「一条 `UPDATE … RETURNING`」**（**不许**改写成「先 SELECT 再 UPDATE」
    —— 那是竞态 · 审计方实测会红）。
    ⚠️ **`BEGIN IMMEDIATE` 是额外的加锁保险**（**不是**原子性的必要条件 · 审计 **BA7**）：
    单语句本身就是原子的 → 本实现照用它（读与写都在写锁内），但**不依赖**它。
    ⚠️ **领取顺序 = FIFO**：`ORDER BY created_at, rowid`（同秒内按**插入序**；
    **不许**用 `id` 当次序 —— `id` 尾段是短随机 · 审计 **BA8**）。

    :param conn: 数据库连接
    :param queue: 要领的队列（`inference` / `export`）
    :param now: 更新时间戳（**由调用方注入**）
    :returns: 领到的作业行（**没有可领的**时为 `None`）
    """
    if queue not in QUEUES:
        raise ValueError(f"queue 不合法：{queue!r}（取值机 = {QUEUES}）")
    conn.execute("BEGIN IMMEDIATE")
    try:
        row = conn.execute(
            "UPDATE jobs SET status = 'running', updated_at = ?, lease_epoch = lease_epoch + 1"
            " WHERE id = (SELECT id FROM jobs WHERE status = 'queued' AND queue = ?"
            "             ORDER BY created_at, rowid LIMIT 1)"
            " RETURNING id, title, source_kind, source, queue, status, stage, progress, error,"
            "           out_dir, material_id, created_at, updated_at, lease_epoch",
            (now, queue),
        ).fetchone()
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    conn.execute("COMMIT")
    return _row_to_dict(row)


def recover_stale_jobs(
    conn: sqlite3.Connection,
    *,
    queue: str,
    stale_before: str,
    now: str,
) -> list[str]:
    """**崩溃恢复**：把「僵死」的 `running` 作业重置为 `queued`（计划 §6.2）。

    ⚠️ **同时递增 `lease_epoch`（租约世代）**（审计 **BE2** · P3）→ **恢复前**那个持有者
    （陈旧持有者）手里的世代号**立刻作废** → 它的回写**影响 0 行** → **当场被拒**
    → **同一作业永不被两个 worker 同时持有可提交权**。
    ⚠️ **「僵死判据」只是启发式**（计划 §6.2）：即便判据**误判**、即便两个 worker
    **同时**在跑同一条作业，**能提交回写的只有持最新世代号的那一个**。

    ⚠️ **这是 `running → queued` 的唯一合法入口**（审计 **BD1** · P2）：
    「`status` 一律不许倒退」是**错的守卫** —— 崩溃恢复**合法地**要退回 `queued`
    （保留 `stage`，从该 stage 续跑）→ 所以把它**显式化成独立入口**
    → 普通回写（`update_job`）**永远不许**把 `running` 写回 `queued`。
    ⚠️ **判据 = 计划 §6.2 的那一句**：「进程启动时把 `status='running'` 且
    `updated_at` 超过 5 分钟的 job 重置为 `queued`」→ 这里用**调用方算好的**
    `stale_before`（时刻**字符串** · ISO 8601 · 同一时区口径下字典序 = 时间序）。

    :param conn: 数据库连接
    :param queue: 要恢复的队列（`inference` / `export`）
    :param stale_before: **僵死判据**（`updated_at` 早于它的 `running` 作业算僵死）
    :param now: 更新时间戳（**由调用方注入**）
    :returns: 被重置的作业 id 列表
    """
    if queue not in QUEUES:
        raise ValueError(f"queue 不合法：{queue!r}（取值机 = {QUEUES}）")
    rows = conn.execute(
        "UPDATE jobs SET status = 'queued', updated_at = ?, lease_epoch = lease_epoch + 1"
        " WHERE status = 'running' AND queue = ? AND updated_at <= ?"
        " RETURNING id",
        (now, queue, stale_before),
    ).fetchall()
    return [str(row["id"]) for row in rows]


def requeue_job(
    conn: sqlite3.Connection,
    job_id: str,
    *,
    expected_status: str,
    now: str,
) -> dict[str, Any]:
    """**重试**：把**终态**作业搬回 `queued`（**显式入口** · 审计 **BE3** · P3）。

    ⚠️ **为什么要有它**：单调状态机的**终态出边为空**（`done` / `failed` / `canceled`）
    → 「重试」在普通回写里**没有合法迁移** → 实现者只可能**绕过状态机**（像
    `recover_stale_jobs` 那样直接写库）→ **第二个绕过点** → 「终态一旦写入就不许被覆盖」
    这条承诺被破掉 → 又回到「几层各说各话」。
    → 所以把它**显式化**（与崩溃恢复**同款**）：**只有这一个入口**能把终态搬回 `queued`。

    ⚠️ **比较基准 = 调用方读到的旧值**（`expected_status`）→ 别人刚改过状态 → **当场拒**。

    ⚠️ **递增 `lease_epoch`**：终态的持有者**陈旧回写**（若它还活着）**也会被拒**
    （审计 **BE2**）→ 与「崩溃恢复」**同一道防线**。

    ⚠️ **为什么这里**不**要求租约凭据**（审计 **BF1** 的「核对是否需要凭据并给出结论」）：
    ① 它是**显式入口**——它的**全部目的**就是让**工具前端**把终态作业搬回队列
    （前端**没有**租约凭据：那条作业的持有者已经结束工作）；
    ② 它的比较基准 = **调用方读到的旧 `status`**（CAS）→ 别人刚改过状态 → **当场拒**；
    ③ 它**递增 `lease_epoch`** → **所有陈旧持有者的凭据立刻作废** → 谁也抢不走这条作业。
    → 三条合起来 = 「不许两个 worker 同时持有它」**照样成立**，
    而**不要求凭据**才不会把「重试」这个入口**堵死**（那会让失败作业**永远排不上队**）。

    ⚠️ **顺带清空 `error`**（审计 **BA5** 口径）：否则重试中的作业仍然显示
    「失败：boom」→ **状态标签与事实不符**。

    :param conn: 数据库连接
    :param job_id: 作业 id
    :param expected_status: **调用方读到的旧状态**（**只许** `failed` / `canceled`）
    :param now: 更新时间戳（**由调用方注入**）
    :returns: 更新后的作业行
    :raises ValueError: `expected_status` 不在允许的起点里时
    :raises JobNotFoundError: 作业不存在时
    :raises JobConflictError: 状态已被别的写者改动时
    """
    if expected_status not in REQUEUE_SOURCES:
        raise ValueError(
            f"重试只许从 {REQUEUE_SOURCES} 出发：{expected_status!r}"
            "（审计 BE3：终态出边保持为空 → 重试是显式入口，不许走普通回写）"
        )
    cursor = conn.execute(
        "UPDATE jobs SET status = 'queued', error = NULL, updated_at = ?,"
        " lease_epoch = lease_epoch + 1"
        " WHERE id = ? AND status = ?",
        (now, job_id, expected_status),
    )
    if cursor.rowcount == 0:
        current = get_job(conn, job_id)
        if current is None:
            raise JobNotFoundError(f"作业不存在：{job_id}")
        raise JobConflictError(
            f"并发冲突：作业 {job_id} 的 status 已被别的写者改动"
            f"（本次期望的旧 status = {expected_status!r}，库里现在是 {current['status']!r}）"
            "→ 本次重试被拒（审计 BE3：重试的比较基准也必须是调用方读到的旧值）",
            reason=CONFLICT_REASON_STATUS_CONFLICT,
        )
    updated = get_job(conn, job_id)
    assert updated is not None
    return updated


def clear_job_error(
    conn: sqlite3.Connection,
    job_id: str,
    *,
    expected_status: str,
    now: str,
) -> dict[str, Any]:
    """**人工清错**：清空一条**失败**作业的 `error`（**显式入口** · 审计 **BG1** · P3）。

    ⚠️ **为什么要有它**（审计 **BG1** 的要害）：**BF1** 之后，「已被领用」的作业上
    **任何写 `jobs` 行的路径**都要带「本次领用的凭据」（`expected_lease_epoch`）
    → **人工**（工具前端的使用者）**拿不出凭据** → 「人工清错」**无路可走**
    → 「失败原因擦不掉」这条需求被**堵死**。
    → 所以把它**显式化**（与 `requeue_job` **同款**）：**独立入口 + 独立端点**。

    ⚠️ **它与「普通回写」的区别**（**不许**混成一条路）：
    · 普通回写（`update_job`）= **持有者**的回写 → 要**凭据**；
    · 本函数 = **人工**的动作 → **不要凭据**（人没有）→ 改用**自己的三道防线**。

    ⚠️ **三道防线**（照 `requeue_job` 的口径来 · **审计 BG1**）：
    ① **`expected_status` CAS**（比较基准 = **调用方读到的旧值**）→ 别人刚改过状态
       → **当场拒**（`JobConflictError` → **409**）；
    ② **只许从 `failed` 出发**（`CLEAR_ERROR_SOURCES`）→ 别的状态**当场拒**（422）；
    ③ **递增 `lease_epoch`** → **所有陈旧持有者的凭据立刻作废** → 谁也抢不走这条作业
       （与「崩溃恢复」/「重试」**同一道防线**）。

    ⚠️ **它**不改 `status`** → **不碰状态机** → **终态出边保持为空**
    （单调状态机的 `done` / `failed` / `canceled` **出边皆空**）
    → **不是**「第二个绕过状态机的入口」（审计 **BG1** 的硬要求）。

    ⚠️ **为什么 `status` 保持 `failed`**：作业**确实**失败了 → 状态标签**必须**与事实相符；
    本函数擦的是**失败原因**（那句可能已经过时的报错），**不是**「假装它没失败」。
    → 想让它重新跑 → 走**另一个**显式入口（`requeue_job` · 审计 **BE3**）。

    :param conn: 数据库连接
    :param job_id: 作业 id
    :param expected_status: **调用方读到的旧状态**（**只许** `failed`）
    :param now: 更新时间戳（**由调用方注入**）
    :returns: 更新后的作业行
    :raises ValueError: `expected_status` 不在允许的起点里时
    :raises JobNotFoundError: 作业不存在时
    :raises JobConflictError: 状态已被别的写者改动时
    """
    if expected_status not in CLEAR_ERROR_SOURCES:
        raise ValueError(
            f"人工清错只许从 {CLEAR_ERROR_SOURCES} 出发：{expected_status!r}"
            "（审计 BG1：清错是显式入口，有自己的起点白名单，不许裸写 error）"
        )
    cursor = conn.execute(
        "UPDATE jobs SET error = NULL, updated_at = ?, lease_epoch = lease_epoch + 1"
        " WHERE id = ? AND status = ?",
        (now, job_id, expected_status),
    )
    if cursor.rowcount == 0:
        current = get_job(conn, job_id)
        if current is None:
            raise JobNotFoundError(f"作业不存在：{job_id}")
        raise JobConflictError(
            f"并发冲突：作业 {job_id} 的 status 已被别的写者改动"
            f"（本次期望的旧 status = {expected_status!r}，库里现在是 {current['status']!r}）"
            "→ 本次清错被拒（审计 BG1：比较基准必须是调用方读到的旧值）",
            reason=CONFLICT_REASON_STATUS_CONFLICT,
        )
    updated = get_job(conn, job_id)
    assert updated is not None
    return updated


def write_job_log(
    conn: sqlite3.Connection,
    *,
    job_id: str,
    stage: str | None,
    level: str,
    message: str,
    now: str,
) -> dict[str, Any]:
    """**写一条作业日志**（`job_logs` 表 · 方案 §5.4 · T20 起有写入端）。

    ⚠️ **为什么要有它**：作业的**处理过程**（领了哪条 / 跑到哪一步 / 为什么失败）
    **只存在于 worker 的输出里** → 进程一死就**查不到**「它到底做到哪一步」。
    → 「崩溃后从上次继续」需要**留痕**才说得清。

    :param conn: 数据库连接
    :param job_id: 作业 id
    :param stage: 当时的 stage（可空）
    :param level: 日志级别（`info` / `warn` / `error`）
    :param message: 日志正文
    :param now: 时间戳（**由调用方注入**）
    :returns: 写入的那一行
    :raises ValueError: `level` 不在取值机里时
    """
    if level not in JOB_LOG_LEVELS:
        raise ValueError(f"level 不合法：{level!r}（取值机 = {JOB_LOG_LEVELS}）")
    cursor = conn.execute(
        "INSERT INTO job_logs (job_id, stage, level, message, created_at) VALUES (?, ?, ?, ?, ?)",
        (job_id, stage, level, message, now),
    )
    row = conn.execute("SELECT * FROM job_logs WHERE id = ?", (cursor.lastrowid,)).fetchone()
    assert row is not None
    return dict(row)


def list_job_logs(conn: sqlite3.Connection, job_id: str) -> list[dict[str, Any]]:
    """列一条作业的日志（**按写入次序**）。

    :param conn: 数据库连接
    :param job_id: 作业 id
    :returns: 日志行列表
    """
    rows = conn.execute(
        "SELECT * FROM job_logs WHERE job_id = ? ORDER BY id",
        (job_id,),
    ).fetchall()
    return [dict(row) for row in rows]


def write_job_file(
    conn: sqlite3.Connection,
    *,
    job_id: str,
    kind: str,
    path: str,
) -> dict[str, Any]:
    """**登记一件作业产物**（`job_files` 表 · 方案 §5.4 · **T20-B1**）。

    ⚠️ **为什么要有它**：作业产出在 `jobs/<job_id>/` 里 → **`jobs/` 用完即删**
    → 「这条作业到底产出过什么」**事后查不到**
    → 断点续跑也**只能看 `jobs.stage`**（那只是「走到哪一格」· 那一格的产物
    **可能已经不在**）→ 现在把产物清单**登记**下来
    → 判据 = 「`jobs.stage` + 登记的产物是否齐全；缺一即从那一格重跑」（计划 §5.2）。

    ⚠️ **主键 = `(job_id, kind)`** → **一条作业的同一类产物只有一份登记**
    → 重复登记 = **覆盖**（幂等 · 不许攒出一堆重复行）。

    :param conn: 数据库连接
    :param job_id: 作业 id
    :param kind: 产物类别（`proxy` / `audio` / `beats` / `pose` / `candidates` / `package` …）
    :param path: 产物路径（**相对工作区根目录** · 便于搬运与比对）
    :returns: 登记的那一行
    """
    conn.execute(
        "INSERT INTO job_files (job_id, kind, path) VALUES (?, ?, ?)"
        " ON CONFLICT(job_id, kind) DO UPDATE SET path = excluded.path",
        (job_id, kind, path),
    )
    row = conn.execute(
        "SELECT * FROM job_files WHERE job_id = ? AND kind = ?",
        (job_id, kind),
    ).fetchone()
    assert row is not None
    return dict(row)


def list_job_files(conn: sqlite3.Connection, job_id: str) -> list[dict[str, Any]]:
    """列一条作业登记的产物（**按类别**排序）。

    :param conn: 数据库连接
    :param job_id: 作业 id
    :returns: 登记行列表
    """
    rows = conn.execute(
        "SELECT * FROM job_files WHERE job_id = ? ORDER BY kind",
        (job_id,),
    ).fetchall()
    return [dict(row) for row in rows]


def register_material(
    conn: sqlite3.Connection,
    *,
    workspace: Workspace,
    material_id: str,
    song: str,
    version_type: str,
    source_url: str,
    license: str,
    license_evidence_filename: str,
    license_evidence_base64: str,
    reviewer: str,
    reviewed_at: str,
    source_captured_at: str,
    now: str,
    source_kind: str | None = None,
    content_kind: str,
    stage_rotation: float = 0.0,
    artist: str = "",
) -> dict[str, Any]:
    """**登记素材**（**审核字段必填** + **凭证落盘**）。

    ⚠️ **授权凭证落盘的执行点 = `pipeline.store.attach_license()`**（**唯一执行点**，
    审计 **AN5 · P3**）→ 凭证实体落 `workspace/materials/<material_id>/license/`
    → **不进包**、**不进 CDN** → 库里只记**包内相对路径**（`license/<文件名>`）。

    ⚠️ **审核字段缺失 → 拒绝登记**（**不是警告**）：`AGENTS.md` §5 规则 4「今天不记两年后补不上」
    （**含「获取日期」`source_captured_at`** · 审计 **BA2** · 缺了会一路做到发布才被拒）。

    :param conn: 数据库连接
    :param workspace: 工作区
    :param material_id: 素材 id（`song_slug__version_type__editNN`）
    :param song: 歌曲
    :param version_type: 版本类型
    :param source_url: 来源 URL
    :param license: 许可
    :param license_evidence_filename: 凭证文件名（**ASCII**）
    :param license_evidence_base64: 凭证内容（base64）
    :param reviewer: 审核人
    :param reviewed_at: 审核时间
    :param source_captured_at: 来源**获取日期**（`AGENTS.md` §5 规则 4 → **必填** · 审计 **BA2**）
    :param now: 创建时间戳（**由调用方注入**）
    :param source_kind: 来源类型（`url` / `local` · **取值机 = `SOURCE_KINDS`**）
    :param content_kind: **素材内容类型**（`editorial` / `ugc` · **取值机 = `CONTENT_KINDS`**
      · 审计 **BV1** · **P2**）—— **登记真值**（组包时**原样使用**，**不许推导**）
    :param stage_rotation: 镜头相对舞台前方的方位角（弧度）
    :param artist: 艺人（素材包 `song.artist` · **可选**）
    :returns: 素材行
    :raises ValueError: `source_kind` / `content_kind` 不在取值机里时
      （审计 **BK1** · **P2** / **BV1** · **P2**）
    :raises InvalidIdentifierError: 素材 id 不合法时
    :raises ReviewFieldMissingError: 审核字段缺失 / 许可未知时
    :raises DuplicateMaterialError: 素材已存在时
    """
    validate_material_id(material_id)
    # ⚠️ **代码层的取值机校验**（审计 **BK1** · **P2**）：**当场拒**，不许静默落库。
    # 库层的 CHECK 是**第二道**防线（绕过应用层直插才撞得到它）。
    if source_kind is not None and source_kind not in SOURCE_KINDS:
        raise ValueError(
            f"source_kind 不合法：{source_kind!r}（取值机 = {SOURCE_KINDS}）"
            "（审计 BK1：来源类型必须受取值机约束 → 非法值当场拒，不许静默落库）"
        )
    # ⚠️ **素材内容类型也当场拒**（审计 **BV1** · **P2**）：它是**权属记录字段**
    # → 非法值**不许**静默落库（否则组包时写出一个 schema 不认的值）。
    if content_kind not in CONTENT_KINDS:
        raise ValueError(
            f"content_kind 不合法：{content_kind!r}（取值机 = {CONTENT_KINDS}）"
            "（审计 BV1：素材内容类型必须受取值机约束 → 非法值当场拒，不许静默落库）"
        )
    review_values: dict[str, str] = {
        "source_url": source_url,
        "license": license,
        "license_evidence": license_evidence_base64,
        "source_captured_at": source_captured_at,
        "reviewer": reviewer,
        "reviewed_at": reviewed_at,
        # ⚠️ **版本类型也在必填之列**（`AGENTS.md` §5 规则 4 的六项之一 · 审计 **BC2**）：
        # 旧写法漏了它 → 空串登记成功 → 与素材 id 里的版本段**不一致**（**不报错**）。
        "version_type": version_type,
    }
    for field in REVIEW_FIELDS:
        if not str(review_values.get(field) or "").strip():
            raise ReviewFieldMissingError(
                f"审核字段缺失：{field}（AGENTS.md §5 规则 4 → 拒绝登记）"
            )
    if license.strip().lower() == "unknown":
        raise ReviewFieldMissingError("许可未知（license = unknown）→ 拒绝登记")
    try:
        content = base64.b64decode(license_evidence_base64, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ReviewFieldMissingError(f"凭证内容不是合法 base64：{exc}") from exc
    if not content:
        raise ReviewFieldMissingError("凭证内容为空 → 拒绝登记")

    existing = get_material(conn, material_id)
    if existing is not None:
        raise DuplicateMaterialError(f"素材已存在：{material_id}")

    workspace.ensure_material(material_id)
    try:
        attach_license(workspace, material_id, license_evidence_filename, content)
    except (InvalidIdentifierError, NonAsciiFilenameError) as exc:
        raise ReviewFieldMissingError(f"凭证文件名不合法：{exc}") from exc

    relative_evidence = f"license/{license_evidence_filename}"
    material_path = f"materials/{material_id}"
    conn.execute(
        "INSERT INTO materials (id, song, artist, version_type, status, path, source_url,"
        " license, license_evidence, reviewer, reviewed_at, source_kind, source_captured_at,"
        " content_kind, stage_rotation, created_at, updated_at, published_at)"
        " VALUES (?, ?, ?, ?, 'draft', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL)",
        (
            material_id,
            song,
            artist,
            version_type,
            material_path,
            source_url,
            license,
            relative_evidence,
            reviewer,
            reviewed_at,
            source_kind,
            source_captured_at,
            content_kind,
            stage_rotation,
            now,
            now,
        ),
    )
    material = get_material(conn, material_id)
    assert material is not None
    return material


@dataclass(frozen=True)
class ImportMaterial:
    """**导入**时那条素材的登记信息（一次导入里「素材那一半」）。

    ⚠️ **为什么单独一个类型**：素材登记的字段有十来个 → 打包成一个类型
    → 仓储层与 API 层**同一份字段** → 不必再抄一份参数表（抄一份 = 两处各说各话）。
    """

    material_id: str
    song: str
    version_type: str
    source_url: str
    license: str
    license_evidence_filename: str
    license_evidence_base64: str
    reviewer: str
    reviewed_at: str
    source_captured_at: str
    # ⚠️ **素材内容类型**（审计 **BV1** · **P2**）：**登记真值**（不许推导）。
    content_kind: str
    source_kind: str | None = None
    stage_rotation: float = 0.0
    artist: str = ""


def create_import(
    conn: sqlite3.Connection,
    *,
    workspace: Workspace,
    job_id: str,
    source_kind: str,
    source: str,
    title: str,
    queue: str,
    material: ImportMaterial,
    now: str,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """**一次导入 = 登记素材 + 建一条作业**（**一个事务** · **T21** · 方案 §5.4）。

    ⚠️ **为什么必须是一次**：素材登记与作业创建**要么都成立、要么都不成立**
    → 否则会出现「素材登记了、作业没建」（孤儿）或「作业建了、素材没登记」
    （作业跑到一半才发现来源记录不在）→ **两处各说各话**。

    ⚠️ **来源记录与机位落在素材行上**（不是作业行）：它们**是素材级字段**
    → 作业顺着 `material_id` 就能读到 → **一处落点**（方案 §5.4）。

    ⚠️ **原子性 = 一个事务**（`BEGIN IMMEDIATE` … `COMMIT`；异常 → `ROLLBACK`）
    → 与 `claim_next_job` **同款写法**。
    ⚠️ **凭证文件可能已经落盘**（登记层先写文件再写行）→ 事务回滚后**文件仍在**
    → 但**库状态干净**（没有半条素材）→ 下次导入会**覆盖**同一个文件（幂等）。

    :param conn: 数据库连接
    :param workspace: 工作区
    :param job_id: 作业 id
    :param source_kind: 来源类型（`url` / `local`）
    :param source: 来源（URL 或本地路径）
    :param title: 作业标题
    :param queue: 队列（`inference` / `export`）
    :param material: 素材那一半（登记信息）
    :param now: 创建时间戳（**由调用方注入**）
    :returns: (作业行, 素材行)
    :raises ValueError: `source_kind` 不在取值机里 / 素材自带的与请求级**不一致**时
      （审计 **BK1** · **P2**）
    :raises InvalidIdentifierError: 素材 id 不合法时
    :raises ReviewFieldMissingError: 审核字段缺失 / 许可未知时
    :raises DuplicateMaterialError: 素材已存在时
    """
    # ⚠️ **两行的 `source_kind` 必须一致**（审计 **BK1** · **P2**）：
    # 同一次导入里「作业行落 A、素材行落 B」= **来源记录各说各话**（**不报错**）。
    # → 口径**写死**在 `stages.resolve_source_kind`（**唯一一处**）→ 这里只调它。
    source_kind = resolve_source_kind(source_kind, material.source_kind)
    conn.execute("BEGIN IMMEDIATE")
    try:
        material_row = register_material(
            conn,
            workspace=workspace,
            material_id=material.material_id,
            song=material.song,
            artist=material.artist,
            version_type=material.version_type,
            source_url=material.source_url,
            license=material.license,
            license_evidence_filename=material.license_evidence_filename,
            license_evidence_base64=material.license_evidence_base64,
            reviewer=material.reviewer,
            reviewed_at=material.reviewed_at,
            source_captured_at=material.source_captured_at,
            # ⚠️ **素材内容类型**（审计 **BV1** · **P2**）：**登记真值**原样落库
            # → 组包时**原样使用**（**不许推导**）。
            content_kind=material.content_kind,
            # ⚠️ **两行落同一个值**（审计 **BK1** · **P2**）：传的是**已校验过**的那一份
            # → 不再是「素材那份 vs 请求级那份」各落各的。
            source_kind=source_kind,
            stage_rotation=material.stage_rotation,
            now=now,
        )
        job_row = create_job(
            conn,
            job_id=job_id,
            title=title,
            source_kind=source_kind,
            source=source,
            queue=queue,
            out_dir=f"jobs/{job_id}",
            material_id=str(material_row["id"]),
            now=now,
        )
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    conn.execute("COMMIT")
    return job_row, material_row


def create_export_job(
    conn: sqlite3.Connection,
    *,
    job_id: str,
    material_id: str,
    now: str,
) -> dict[str, Any]:
    """**为一条素材建导出作业**（`queue='export'` · `stage='reviewed'` · **T21**）。

    ⚠️ **为什么导出的作业从 `reviewed` 起**：它的素材**已经过人工审核**
    （方案 §5.4）→ 导出 worker 直接接在 `reviewed → exported` 这一格上。
    ⚠️ **前提 = 素材必须已过人工审核**（`status='reviewed'`）
    → 没审核过就导出 = **导出未经审核的数据** → **当场拒**（409）。

    :param conn: 数据库连接
    :param job_id: 作业 id
    :param material_id: 素材 id
    :param now: 创建时间戳（**由调用方注入**）
    :returns: 作业行
    :raises MaterialNotFoundError: 素材不存在时
    :raises MaterialStateConflictError: 素材**没过人工审核**时
    """
    material = get_material(conn, material_id)
    if material is None:
        raise MaterialNotFoundError(f"素材不存在：{material_id}")
    if str(material["status"]) not in EXPORTABLE_MATERIAL_STATUSES:
        raise MaterialStateConflictError(
            f"素材 {material_id} 的状态是 {material['status']!r} → 不许导出"
            f"（只许 {EXPORTABLE_MATERIAL_STATUSES} · 导出的是**已过人工审核**的数据）"
        )
    return create_job(
        conn,
        job_id=job_id,
        title=str(material["song"]),
        source_kind="local",
        source=f"materials/{material_id}",
        queue="export",
        out_dir=f"jobs/{job_id}",
        stage="reviewed",
        material_id=material_id,
        now=now,
    )


def get_material(conn: sqlite3.Connection, material_id: str) -> dict[str, Any] | None:
    """取一条素材。

    :param conn: 数据库连接
    :param material_id: 素材 id
    :returns: 素材行（不存在时为 `None`）
    """
    return _row_to_dict(
        conn.execute("SELECT * FROM materials WHERE id = ?", (material_id,)).fetchone()
    )


def list_materials(
    conn: sqlite3.Connection,
    *,
    status: str | None = None,
    version_type: str | None = None,
    query: str | None = None,
    limit: int = 100,
) -> list[dict[str, Any]]:
    """列素材（可按状态 / 版本类型 / 关键词筛选）。

    :param conn: 数据库连接
    :param status: 状态筛选
    :param version_type: 版本类型筛选
    :param query: 关键词（匹配 id / song）
    :param limit: 条数上限
    :returns: 素材行列表
    """
    clauses: list[str] = []
    params: list[Any] = []
    if status is not None:
        clauses.append("status = ?")
        params.append(status)
    if version_type is not None:
        clauses.append("version_type = ?")
        params.append(version_type)
    if query is not None and query.strip():
        clauses.append("(id LIKE ? OR song LIKE ?)")
        pattern = f"%{query.strip()}%"
        params.extend((pattern, pattern))
    where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
    params.append(limit)
    rows = conn.execute(
        f"SELECT * FROM materials{where} ORDER BY created_at, id LIMIT ?",
        params,
    ).fetchall()
    return [dict(row) for row in rows]


def set_material_status(
    conn: sqlite3.Connection,
    material_id: str,
    status: str,
    now: str,
    *,
    workspace: Workspace,
) -> dict[str, Any]:
    """改素材的状态位（**状态机** · 审计 **BM1** · P2）。

    ⚠️ **状态机**：合法迁移只有 `MATERIAL_STATUS_TRANSITIONS` 里的那些
    → **跳级**（`draft → published`）· **回退**（`published → draft`）· **复活**
    （`taken_down → published`）**一律当场拒**（`MaterialStatusTransitionError` → **409**）
    → 状态标签不许与事实不符（**不报错**就会静默发生）。

    ⚠️ **发布前置**（进入 `published` 时）：① 审核字段齐全 + 许可已知（`assert_publishable`）
    ② **组包产物在位**（`assert_material_artifacts`：`package.json` 在 +
    它声明的 `derived.*` 都落盘）→ 组包**未接线**（`T21-B1`）时**没有任何素材能发布**
    → **发布当前不可达**（诚实，不是「空发布」）。

    ⚠️ **`published_at` 的语义 = 「当前处于已发布状态的时间戳」**：进入时写、离开时**清空**
    → 恒有 `status == "published"` ⟺ `published_at` 非空。

    :param conn: 数据库连接
    :param material_id: 素材 id
    :param status: 目标状态
    :param now: 时间戳（**由调用方注入**）
    :param workspace: 工作区（**发布前置**要查产物在不在）
    :returns: 更新后的素材行
    :raises MaterialNotFoundError: 素材不存在时
    :raises MaterialStatusTransitionError: 状态迁移不合法时（跳级 / 回退 / 复活）
    :raises UnknownLicenseError: 许可未知 / 审核字段缺失时
    :raises MaterialStateConflictError: **组包产物不在位**时
    """
    material = get_material(conn, material_id)
    if material is None:
        raise MaterialNotFoundError(f"素材不存在：{material_id}")
    current = str(material["status"])
    assert_material_status_transition(current, status)
    if status == "published":
        assert_publishable(material)
        try:
            assert_material_artifacts(workspace, material_id)
        except AssembleError as exc:
            raise MaterialStateConflictError(str(exc)) from exc
    if status == "published":
        published_at: str | None = now
    elif current == "published":
        published_at = None
    else:
        published_at = material["published_at"]
    conn.execute(
        "UPDATE materials SET status = ?, published_at = ?, updated_at = ? WHERE id = ?",
        (status, published_at, now, material_id),
    )
    updated = get_material(conn, material_id)
    assert updated is not None
    return updated


def touch_material(
    conn: sqlite3.Connection,
    material_id: str,
    now: str,
) -> dict[str, Any]:
    """**刷新**素材的 `updated_at`（**只改这一列** · 审计 **BU5 · P3**）。

    ⚠️ **为什么要有它**：`materials.updated_at` 的列注释明写
    「状态位一变就刷新 → 列表里的『更新时间』是真的」
    → 但**编辑**（写回运动数据 / 写回标注）**不改它**
    → 被编辑过的素材在「最近更新」排序里**位置不变**
    → 用户**以为没改过**（素材库是按「最近更新」找活干的入口）→ **说谎**。

    ⚠️ **时间由调用方注入**（`now`）→ **不引入第二个时间源**（`AGENTS.md` §4 / §8）。

    ⚠️ **不许**用它改状态位 → 状态位**只**走 `set_material_status`（状态机那一条路）。

    :param conn: 数据库连接
    :param material_id: 素材 id
    :param now: 时间戳（**由调用方注入**）
    :returns: 更新后的素材行
    :raises MaterialNotFoundError: 素材不存在时
    """
    if get_material(conn, material_id) is None:
        raise MaterialNotFoundError(f"素材不存在：{material_id}")
    conn.execute("UPDATE materials SET updated_at = ? WHERE id = ?", (now, material_id))
    updated = get_material(conn, material_id)
    assert updated is not None
    return updated


def compare_and_set_material_status(
    conn: sqlite3.Connection,
    material_id: str,
    *,
    expected_status: str,
    new_status: str,
    now: str,
) -> bool:
    """**条件更新**素材的状态位（CAS · 审计 **BW4** · **P3**）。

    ⚠️ **为什么必须是条件更新**：旧写法是「先读快照校验 → 落盘 → **再读一次**写状态」
    → 两次读写之间**隔着整段落盘** → 并发窗口内状态被别人改掉（如
    `PATCH /api/materials/{id}/status` → `taken_down`）
    → **BV4 的原病灶仍可复现**（包已写 · 状态未动 · 作业报失败）。
    → 现在写成**一条带条件的 UPDATE**：`WHERE id = ? AND status = <期望值>`
    → **受影响行数为 0** = 状态**已被别人改过** → 调用方**明确失败**。

    ⚠️ **不许**用「再读一次状态」来代替条件更新（那还是 TOCTOU）。

    ⚠️ **范围**：这条只服务于「**推进到 `reviewed`**」这一条路（组包完成）。
    发布 / 下架走 `set_material_status`（它管 `published_at` 与发布前置）。

    :param conn: 数据库连接
    :param material_id: 素材 id
    :param expected_status: **期望的旧状态**（调用方读到的那个值）
    :param new_status: 目标状态（**只许 `reviewed`**）
    :param now: 时间戳（**由调用方注入** → 不引入第二个时间源）
    :returns: 是否真的改到了（**`False`** = 状态已被别人改过 → 调用方必须明确失败）
    :raises ValueError: 目标状态不是 `reviewed` 时
    """
    if new_status != "reviewed":
        raise ValueError(
            f"条件更新只用于推进到 'reviewed'（收到 {new_status!r}）"
            " —— 发布 / 下架走 set_material_status"
        )
    cursor = conn.execute(
        "UPDATE materials SET status = ?, updated_at = ? WHERE id = ? AND status = ?",
        (new_status, now, material_id, expected_status),
    )
    return cursor.rowcount > 0


def compare_and_set_material_status_to_exported(
    conn: sqlite3.Connection,
    material_id: str,
    *,
    expected_status: str,
    now: str,
) -> bool:
    """**条件更新**素材的状态位到 `exported`（CAS · 审计 **CC3 · P3**）。

    ⚠️ **为什么单独开一个入口**（而不是把 `compare_and_set_material_status` 放宽）：
    那一个入口的**范围**是「推进到 `reviewed`」（组包完成）→ 它的**契约**写死了
    「只许 `reviewed`」→ 放宽它 = 两件事混成一件。
    → 导出这一格**另开一条**：**目标状态写死 `exported`** · **期望状态必须逐字是 `reviewed`**。

    ⚠️ **为什么必须是条件更新**：导出要跑**几分钟**（渲染 + ffmpeg）→ 这段时间里
    素材的状态**可能被别人改掉**（例如 `PATCH /api/materials/{id}/status` → `taken_down`）
    → 旧写法「跑完再**无条件** UPDATE」= **TOCTOU** → 我们的写**把别人的决定盖回去**
    （**不报错**）。
    → 现在写成**一条带条件的 UPDATE**（`WHERE id = ? AND status = <期望值>`）
    → **受影响行数为 0** = 状态**已被别人改过** → 调用方**明确失败**（不许覆盖）。

    ⚠️ **不许**用「再读一次状态」来代替条件更新（那还是 TOCTOU）。

    :param conn: 数据库连接
    :param material_id: 素材 id
    :param expected_status: **期望的旧状态**（只许 `reviewed`）
    :param now: 时间戳（**由调用方注入** → 不引入第二个时间源）
    :returns: 是否真的改到了（`False` = 状态已被别人改过 → 调用方必须明确失败）
    :raises ValueError: 期望状态不是 `reviewed` 时
    """
    if expected_status != "reviewed":
        raise ValueError(
            f"导出这一格只许从 'reviewed' 推进（收到 {expected_status!r}） —— 状态机不许跳级 / 回退"
        )
    cursor = conn.execute(
        "UPDATE materials SET status = ?, updated_at = ? WHERE id = ? AND status = ?",
        ("exported", now, material_id, expected_status),
    )
    return cursor.rowcount > 0


def set_material_content_kind(
    conn: sqlite3.Connection,
    material_id: str,
    content_kind: str,
    now: str,
) -> dict[str, Any]:
    """**补录 / 改写素材的内容类型**（**只改这一列** · 审计 **BW3** · **P3**）。

    ⚠️ **为什么要有这个入口**：旧库的行**没有** `content_kind` 真值 → 组包**明确报错**
    （审计 **BV1**）→ 但**诚实报错 ≠ 可修复**（没有补录的路 → 旧素材的**权属记录**
    永久补不回来 · `AGENTS.md` §5 规则 4「今天不记两年后补不上」）。

    ⚠️ **只改这一列**（外加 `updated_at`）→ **不许**顺带改别的
    （顺手改别的 = 一次请求改两件事 → 出问题时**说不清**是哪一件改坏的）。

    ⚠️ **取值机 = `stages.CONTENT_KINDS`**（**逐字取自 schema 生成物** · 审计 **BV1**）
    → 非法值**当场拒**（API 层还有 `Literal` 那道）。

    :param conn: 数据库连接
    :param material_id: 素材 id
    :param content_kind: 内容类型（**必须在取值机内**）
    :param now: 时间戳（**由调用方注入**）
    :returns: 更新后的素材行
    :raises MaterialNotFoundError: 素材不存在时
    :raises ValueError: 内容类型不在取值机内时
    """
    if content_kind not in CONTENT_KINDS:
        raise ValueError(
            f"素材内容类型不合法：{content_kind!r}（取值机 = {CONTENT_KINDS}）"
            "（审计 BV1：内容类型必须落在取值机里 → 不许推导、不许写默认值）"
        )
    if get_material(conn, material_id) is None:
        raise MaterialNotFoundError(f"素材不存在：{material_id}")
    conn.execute(
        "UPDATE materials SET content_kind = ?, updated_at = ? WHERE id = ?",
        (content_kind, now, material_id),
    )
    updated = get_material(conn, material_id)
    assert updated is not None
    return updated


def takedown_materials(
    conn: sqlite3.Connection,
    material_ids: list[str],
    now: str,
) -> list[str]:
    """**批量下架**（`AGENTS.md` §5 规则 5「必须支持下架」+ 批量能力）。

    ⚠️ **整批原子**（审计 **BA1** · P2）：**要么全部成功，要么一条都不生效**（单事务）。
    ⚠️ **为什么**：批量下架是**法务应急动作**（`AGENTS.md` §5 规则 5）→ 一半下架一半没下架，
    而调用方看到 404 会以为「整批失败、什么都没变」→ **不去重试** → **没下架的那条继续对外可见**
    → **投诉素材没下架**。**库状态不许与报告不一致**。
    ⚠️ **失败语义**：任一 id 不存在 → **整批回滚** → 抛 `MaterialNotFoundError`
    → API 层转 **404**，**明细里逐条列出失败的 id**（**不是**「一条都没成功」这种空话）。
    ⚠️ **每条 UPDATE 都要查受影响行数**（审计 **BC5** · P3）：并发下另一连接在
    「查全部存在」与「逐条改」**之间**删掉了一条 → 那条 UPDATE **影响 0 行**
    → **当场抛错** → 整批回滚 → **`count` 不虚报**（库状态与报告一致）。

    :param conn: 数据库连接
    :param material_ids: 要下架的素材 id 列表
    :param now: 时间戳（**由调用方注入**）
    :returns: **实际**被下架的素材 id 列表
    :raises MaterialNotFoundError: 有一个 id 不存在时（**整批不生效**）
    """
    conn.execute("BEGIN IMMEDIATE")
    try:
        missing = [mid for mid in material_ids if get_material(conn, mid) is None]
        if missing:
            raise MaterialNotFoundError(
                "素材不存在：" + "、".join(missing) + "（**整批未生效** · 审计 BA1）"
            )
        for material_id in material_ids:
            # ⚠️ **状态机**：批量下架是**显式入口**（法务应急 · `AGENTS.md` §5 规则 5）
            # → 但它**走同一份迁移表**（「下架永远合法」这条口径**只有一处**）。
            row = get_material(conn, material_id)
            if row is None:
                raise MaterialNotFoundError(
                    f"素材不存在：{material_id}（**整批未生效** · 审计 BC5：并发下已被删掉）"
                )
            assert_material_status_transition(str(row["status"]), MATERIAL_STATUS_TAKEDOWN)
            # ⚠️ **`published_at` 一并清空**：它的语义 = 「当前处于已发布状态的时间戳」
            # → 下架之后**不许**留着旧时间戳（状态位与事实必须一致 · 审计 BM1）。
            cursor = conn.execute(
                "UPDATE materials SET status = ?, published_at = NULL, updated_at = ? WHERE id = ?",
                (MATERIAL_STATUS_TAKEDOWN, now, material_id),
            )
            # ⚠️ **检查受影响行数**（审计 **BC5** · P3）：并发下这一条可能已经被别的连接删掉
            # → UPDATE **影响 0 行** → **当场抛错** → 整批回滚 → **`count` 不虚报**。
            if cursor.rowcount == 0:
                raise MaterialNotFoundError(
                    f"素材不存在：{material_id}（**整批未生效** · 审计 BC5：并发下已被删掉）"
                )
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    conn.execute("COMMIT")
    return list(material_ids)


def create_request(
    conn: sqlite3.Connection,
    *,
    song: str,
    requester: str,
    source_channel: str,
    status: str,
    material_id: str | None,
    now: str,
) -> dict[str, Any]:
    """新建一条需求（**反馈闭环**的记录 · 方案 §5.4）。

    :param conn: 数据库连接
    :param song: 想要的歌曲
    :param requester: 需求方
    :param source_channel: 来源渠道
    :param status: 状态（`open` / `planned` / `fulfilled` / `declined`）
    :param material_id: 对应的素材（可空）
    :param now: 创建时间戳（**由调用方注入**）
    :returns: 需求行
    """
    cursor = conn.execute(
        "INSERT INTO requests (song, requester, source_channel, status, material_id,"
        " created_at, notified_at) VALUES (?, ?, ?, ?, ?, ?, NULL)",
        (song, requester, source_channel, status, material_id, now),
    )
    request_id = cursor.lastrowid
    row = conn.execute("SELECT * FROM requests WHERE id = ?", (request_id,)).fetchone()
    assert row is not None
    return dict(row)


def list_requests(
    conn: sqlite3.Connection,
    *,
    status: str | None = None,
) -> list[dict[str, Any]]:
    """列需求。

    :param conn: 数据库连接
    :param status: 状态筛选
    :returns: 需求行列表
    """
    if status is None:
        rows = conn.execute("SELECT * FROM requests ORDER BY id").fetchall()
    else:
        rows = conn.execute(
            "SELECT * FROM requests WHERE status = ? ORDER BY id", (status,)
        ).fetchall()
    return [dict(row) for row in rows]


def update_request(
    conn: sqlite3.Connection,
    request_id: int,
    *,
    status: str | None = None,
    material_id: _Unset | str | None = UNSET,
    notified_at: _Unset | str | None = UNSET,
) -> dict[str, Any]:
    """更新一条需求。

    :param conn: 数据库连接
    :param request_id: 需求 id
    :param status: 目标状态
    :param material_id: 关联素材（**未提供** = 不改 · **显式 `None`** = 清空 · 审计 **BA5**）
    :param notified_at: 通知时间（**未提供** = 不改 · **显式 `None`** = 清空 · 审计 **BA5**）
    :returns: 更新后的需求行
    """
    row = conn.execute("SELECT * FROM requests WHERE id = ?", (request_id,)).fetchone()
    if row is None:
        raise MaterialNotFoundError(f"需求不存在：{request_id}")
    next_status = row["status"] if status is None else status
    # ⚠️ **「未提供」≠「显式 null」**（审计 **BA5** · 同类字段）。
    next_material = row["material_id"] if isinstance(material_id, _Unset) else material_id
    next_notified = row["notified_at"] if isinstance(notified_at, _Unset) else notified_at
    conn.execute(
        "UPDATE requests SET status = ?, material_id = ?, notified_at = ? WHERE id = ?",
        (next_status, next_material, next_notified, request_id),
    )
    updated = conn.execute("SELECT * FROM requests WHERE id = ?", (request_id,)).fetchone()
    assert updated is not None
    return dict(updated)


def get_setting(conn: sqlite3.Connection, key: str) -> str | None:
    """取一条设置。

    :param conn: 数据库连接
    :param key: 设置键
    :returns: 设置值（不存在时为 `None`）
    """
    row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    return str(row["value"]) if row is not None else None


def set_setting(conn: sqlite3.Connection, key: str, value: str) -> None:
    """写一条设置（**upsert**）。

    :param conn: 数据库连接
    :param key: 设置键
    :param value: 设置值
    """
    conn.execute(
        "INSERT INTO settings (key, value) VALUES (?, ?)"
        " ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (key, value),
    )


def list_settings(conn: sqlite3.Connection) -> dict[str, str]:
    """列全部设置。

    :param conn: 数据库连接
    :returns: 设置字典
    """
    rows = conn.execute("SELECT key, value FROM settings ORDER BY key").fetchall()
    return {str(row["key"]): str(row["value"]) for row in rows}
