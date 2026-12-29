"""**SQLite 的库结构与连接**（方案 §5.4 · 实施计划 §6.1）。

**六张表**（字段**逐条**按方案 §5.4；实施计划 §6.1 的额外字段一并落库）：

⚠️ **张数不许与下面的清单脱节**（审计 **CA4 · P3**）：`job_files` 是 **T20-B1** 新增的
→ 清单里已经有六张 → 抬头写「五张」= **旧口径** → 照着它改代码会漏掉一张表。

* **`jobs`**：id · source · queue · status · stage · progress · error ·
  created_at · updated_at · out_dir（+ §6.1 的 title / source_kind / material_id）
* **`materials`**：id · song · version_type · status · path · source_url · license ·
  license_evidence · reviewer · reviewed_at · created_at · published_at
  （+ §6.1 的 source_kind / source_captured_at / stage_rotation
  + **BV1 的 content_kind**：素材内容类型 = 包内 `source.kind` 的**登记真值**
  （取值机 = `stages.CONTENT_KINDS` = **schema 生成物**；**可空** → 旧库的行
  没有真值 → 组包时**明确报错**，**不许推导**））
* **`requests`**：song · requester · source_channel · status · material_id ·
  created_at · notified_at（+ §6.1 的自增 id）
* **`settings`**：key · value
* **`job_logs`**：id · job_id · stage · level · message · created_at
  （**作业日志** · 方案 §5.4 · **T20 起有写入端**）
* **`job_files`**：job_id · kind · path（**产物附件登记** · 方案 §5.4 · **T20-B1**）
  （主键 = `(job_id, kind)` → **一条作业的同一类产物只有一份登记**；
  写入端 = `tool_api.repository.write_job_file` · 消费者 = worker 的
  **断点续跑判据**（计划 §5.2））

（字段以**方案 §5.4** 为准；§6.1 的额外字段以「+」标出。）

⚠️ **受控列的取值机写进库里的 CHECK 约束** → **不可能**存进非法值（不止靠应用层自觉）。
（审计 **BC3** · P3：**受控列 = 应用层有取值机的列** → 每一列都要有 CHECK
→ `jobs.source_kind` 与 `materials.stage_rotation` 原来**漏了** → 本版补上。）

⚠️ **`source_kind` 的取值机 = `stages.SOURCE_KINDS`**（审计 **BK1** · **P2**）：
`jobs.source_kind` 与 `materials.source_kind` **共用同一份** → 不许各写一份
（各写一份 = 「几层各说各话」：一列受约束、另一列落**任意字符串** → 来源记录被静默改写）。
⚠️ **`materials.source_kind` 可空**（登记时来源类型**可以还没定** → NULL）→ CHECK 对 NULL 放行。
⚠️ **建表语句里不许在「带 CHECK 的列」**前面**插 `--` 注释行** —— 那会让列名解析成 `--`
（守门 `test_plan_contract.py` 按列名读 CHECK）→ 注释写在**建表语句之外**。
⚠️ **stage 机的并发保护**（审计 **BA4**）：`jobs.stage` 的回写走**比较并交换**
（`UPDATE … WHERE id = ? AND stage = ?` + **检查受影响行数**）→ 并发回退**影响 0 行**
→ **当场拒绝**（不是静默覆盖）。
⚠️ **次序 tie-breaker = `rowid`**（审计 **BA8**）：`created_at` 只到**秒** → 同秒内的次序
靠 SQLite 的**单调插入序** `rowid` → **不许**用 `id`（尾段是**短随机**）。
⚠️ **不用网络盘 / 同步盘**（实施计划 §6.6「坑」）。
⚠️ **BV1 的幂等加列**（审计 **BV1** · **P2**）：`materials.content_kind` 是**本批新增**的列
→ 旧库（先于这一列存在）**缺它** → 现在**幂等补上**（`ALTER TABLE … ADD COLUMN`）
→ **不破坏已有库**（**不是**通用迁移机制：只有这一列走这条路）
→ 其余缺列**照旧**按「库结构过旧 → 请重建」处理（审计 **BI6**）。
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Final

from .stages import CONTENT_KINDS, SOURCE_KINDS

__all__ = ["SCHEMA", "connect", "init_db", "session"]


class OutdatedDatabaseError(RuntimeError):
    """**库结构过旧**（缺列）→ **当场拒**并说清怎么办（审计 **BI6** · P3）。

    ⚠️ **为什么要有它**：本项目**没有迁移机制**（加列 = 旧库必须重建）→
    旧写法让 `sqlite3.OperationalError` **未捕获** → HTTP **500** + 一句
    「table materials has no column named artist」（**用户看不懂**）。
    → 现在在**建库时**就发现「这个库是旧的」→ **明确报错 + 明确出路**。
    """


#: **每张表应有的列**（**缺一列 = 库结构过旧** → 重建）。
#:
#: ⚠️ **为什么显式写一份**：本项目**没有迁移机制** → 「库够不够新」只能靠
#: 「列齐不齐」判断 → 而**列的清单**必须是**可核对**的一份。
#: ⚠️ **不许与 `SCHEMA` 漂移**：守门断言拿**新建的库**逐表比对（少一列 / 多一列都红）
#: → 有人给 `SCHEMA` 加了列却忘了改这里 → **守门立刻红**。
_EXPECTED_COLUMNS: Final[dict[str, tuple[str, ...]]] = {
    "jobs": (
        "id",
        "title",
        "source_kind",
        "source",
        "queue",
        "status",
        "stage",
        "progress",
        "error",
        "out_dir",
        "material_id",
        "created_at",
        "updated_at",
        "lease_epoch",
    ),
    "materials": (
        "id",
        "song",
        "artist",
        "version_type",
        "status",
        "path",
        "source_url",
        "license",
        "license_evidence",
        "reviewer",
        "reviewed_at",
        "source_kind",
        "source_captured_at",
        "content_kind",
        "stage_rotation",
        "created_at",
        "updated_at",
        "published_at",
    ),
    "requests": (
        "id",
        "song",
        "requester",
        "source_channel",
        "status",
        "material_id",
        "created_at",
        "notified_at",
    ),
    "settings": ("key", "value"),
    "job_logs": ("id", "job_id", "stage", "level", "message", "created_at"),
    "job_files": ("job_id", "kind", "path"),
}


def _assert_columns_are_current(connection: sqlite3.Connection, db_path: Path) -> None:
    """断言库里的**列**与当前版本一致（缺列 = **库结构过旧** → 重建）。

    :param connection: 数据库连接
    :param db_path: 库文件路径（写进报错里 → 用户知道该删哪个文件）
    :raises OutdatedDatabaseError: 某张表**缺列**时
    """
    for table, expected in _EXPECTED_COLUMNS.items():
        rows = connection.execute(f"PRAGMA table_info({table})").fetchall()
        if not rows:
            # ⚠️ **表还不存在** → 这是**新库**（或旧库**少了一整张表**）
            # → 建表脚本会把它建出来 → **不算「过旧」**（缺一列才是）。
            continue
        actual = {str(row["name"]) for row in rows}
        missing = [column for column in expected if column not in actual]
        if missing:
            raise OutdatedDatabaseError(
                f"库结构过旧：{db_path} 的表 {table} **缺列** {missing}"
                "（本项目**没有迁移机制** → 加列即要求重建）"
                f"→ 请**重建库**：删掉 {db_path} 后重启服务"
                "（旧库里的素材**需要重新登记**）"
            )


def _in_clause(column: str, values: tuple[str, ...]) -> str:
    """生成一段 CHECK 约束的取值列表。

    :param column: 列名
    :param values: 允许的取值
    :returns: `IN ('a', 'b')` 形式的片段
    """
    joined = ", ".join(f"'{value}'" for value in values)
    return f"{column} IN ({joined})"


#: **幂等加列**（**只针对登记在这里的列** · 审计 **BV1** · **P2**）。
#:
#: ⚠️ **为什么需要它**：`materials.content_kind` 是**新增**的列 → 旧库**没有它**
#: → 而 `CREATE TABLE IF NOT EXISTS` 对**已存在的表**是**空操作** → 旧库**永远**缺它
#: → 现在**幂等补上这一列** → **不破坏已有库**（已有素材**不必**重新登记）。
#:
#: ⚠️ **不是通用迁移机制**：**只有这里登记的列**走这条路
#: → 其余缺列**照旧**按「库结构过旧 → 请重建」处理（审计 **BI6** 的失败形态不变）。
_ADDED_COLUMNS: Final[tuple[tuple[str, str, str], ...]] = (
    (
        "materials",
        "content_kind",
        f"content_kind TEXT CHECK ({_in_clause('content_kind', CONTENT_KINDS)})",
    ),
)


def _add_missing_columns(connection: sqlite3.Connection) -> None:
    """**幂等补上**登记在 `_ADDED_COLUMNS` 里的列（**旧库不破坏**）。

    ⚠️ **为什么补列要带 CHECK**：补出来的列**同样**受取值机约束
    → 旧库里**不可能**落进一个非法值（不许「补列时放松约束」）。

    :param connection: 数据库连接
    """
    for table, column, definition in _ADDED_COLUMNS:
        rows = connection.execute(f"PRAGMA table_info({table})").fetchall()
        if not rows:
            # ⚠️ **表还不存在** → 建表脚本会把它建出来（**含这一列**）→ 这里不用管。
            continue
        if column in {str(row["name"]) for row in rows}:
            continue
        connection.execute(f"ALTER TABLE {table} ADD COLUMN {definition}")


#: **一整圈**（弧度）—— `materials.stage_rotation` 的取值域是 ±2π。
_TWO_PI: Final[float] = 6.283185307179586

#: `jobs.stage` 的取值机（**有序**；与 `tool_api.stages.STAGES` 同值 —— 库里写死一份，
#: 免得 CHECK 约束与 Python 侧的取值机各写一遍）。
_STAGES: Final[tuple[str, ...]] = (
    "imported",
    "decoded",
    "beats_done",
    "pose_done",
    "candidates_done",
    "reviewed",
    "exported",
)

#: **库结构**（幂等：`CREATE TABLE IF NOT EXISTS`）。
SCHEMA: Final[str] = f"""
CREATE TABLE IF NOT EXISTS jobs (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL DEFAULT '',
    source_kind TEXT NOT NULL CHECK ({_in_clause("source_kind", SOURCE_KINDS)}),
    source TEXT NOT NULL,
    queue TEXT NOT NULL CHECK ({_in_clause("queue", ("inference", "export"))}),
    status TEXT NOT NULL CHECK (
        {_in_clause("status", ("queued", "running", "done", "failed", "canceled"))}
    ),
    stage TEXT NOT NULL CHECK ({_in_clause("stage", _STAGES)}),
    progress REAL NOT NULL DEFAULT 0 CHECK (progress >= 0 AND progress <= 1),
    error TEXT,
    out_dir TEXT NOT NULL,
    material_id TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    -- ★ 租约世代（方案 §5.4 · 审计 BE2）：领取 / 崩溃恢复各自 +1
    -- → 回写必须带「本次领用的凭据」→ 陈旧持有者被拒
    lease_epoch INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS materials (
    id TEXT PRIMARY KEY,
    song TEXT NOT NULL,
    -- ⚠️ **艺人**（素材包 `song.artist` · 可选）：导入弹窗采集 → 组包时进包。
    artist TEXT,
    version_type TEXT NOT NULL,
    status TEXT NOT NULL CHECK (
        {_in_clause("status", ("draft", "reviewed", "exported", "published", "taken_down"))}
    ),
    path TEXT NOT NULL,
    source_url TEXT NOT NULL,
    license TEXT NOT NULL,
    license_evidence TEXT NOT NULL,
    reviewer TEXT NOT NULL,
    reviewed_at TEXT NOT NULL,
    source_kind TEXT CHECK ({_in_clause("source_kind", SOURCE_KINDS)}),
    source_captured_at TEXT NOT NULL,
    content_kind TEXT CHECK ({_in_clause("content_kind", CONTENT_KINDS)}),
    stage_rotation REAL NOT NULL DEFAULT 0 CHECK (
        stage_rotation >= -{_TWO_PI} AND stage_rotation <= {_TWO_PI}
    ),
    created_at TEXT NOT NULL,
    -- ⚠️ **更新时间**（实施计划 §6.4 的素材库列表列 + 「最近更新」排序）：
    -- 登记时 = created_at；状态位一变就刷新 → 列表里的「更新时间」是真的。
    updated_at TEXT NOT NULL,
    published_at TEXT
);

CREATE TABLE IF NOT EXISTS requests (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    song TEXT NOT NULL,
    requester TEXT NOT NULL,
    source_channel TEXT NOT NULL,
    status TEXT NOT NULL CHECK (
        {_in_clause("status", ("open", "planned", "fulfilled", "declined"))}
    ),
    material_id TEXT,
    created_at TEXT NOT NULL,
    notified_at TEXT
);

CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

-- ★ 作业日志（方案 §5.4 · T20）：worker 每一次「领取 / 阶段开始 / 阶段完成 /
-- 失败 / 恢复」都留痕。写入端 = `services/tool-worker`（`repository.write_job_log`）。
CREATE TABLE IF NOT EXISTS job_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id TEXT NOT NULL,
    stage TEXT,
    level TEXT NOT NULL CHECK ({_in_clause("level", ("info", "warn", "error"))}),
    message TEXT NOT NULL,
    created_at TEXT NOT NULL
);

-- ★ 产物附件登记（方案 §5.4 · T20-B1）：作业产出**哪些文件（`kind` = 产物类别）
-- → 消费者 = worker 的**断点续跑判据**（计划 §5.2：「jobs.stage + job_files 表
-- 登记的产物是否齐全；缺一即从该 stage 重跑」）。
-- ⚠️ 主键 = (job_id, kind) → **一条作业的同一类产物只有一份登记**（重复登记 = 覆盖）。
CREATE TABLE IF NOT EXISTS job_files (
    job_id TEXT NOT NULL,
    kind TEXT NOT NULL,
    path TEXT NOT NULL,
    PRIMARY KEY (job_id, kind)
);

CREATE INDEX IF NOT EXISTS jobs_queue_status_idx ON jobs (queue, status, created_at);
CREATE INDEX IF NOT EXISTS job_logs_job_idx ON job_logs (job_id, id);
CREATE INDEX IF NOT EXISTS materials_status_idx ON materials (status, created_at);
"""


def connect(db_path: Path) -> sqlite3.Connection:
    """打开一个 SQLite 连接（**自动提交模式** + 行字典 + 忙等超时）。

    ⚠️ **`isolation_level=None`** = **自动提交** → 多语句操作由调用方**显式**开事务
    （本实现**照用** `BEGIN IMMEDIATE` 作**额外的加锁保险** —— 原子性的关键是那一条
    `UPDATE … RETURNING` → 见 `repository.claim_next_job`）。

    :param db_path: 库文件路径
    :returns: 连接
    """
    db_path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(db_path, isolation_level=None, timeout=30.0)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA busy_timeout = 30000")
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


@contextmanager
def session(db_path: Path) -> Iterator[sqlite3.Connection]:
    """连接上下文（**用完即关**；不自动提交 → 调用方显式控制事务）。

    :param db_path: 库文件路径
    :returns: 连接
    """
    connection = connect(db_path)
    try:
        yield connection
    finally:
        connection.close()


def init_db(db_path: Path) -> None:
    """建库 / 建表（**幂等**）+ **检查列齐不齐**（审计 **BI6** · P3）。

    ⚠️ **为什么要检查**：`CREATE TABLE IF NOT EXISTS` 对**已存在的表**是**空操作**
    → 旧库**永远**缺新加的列 → 写库时抛**未捕获**的 `sqlite3.OperationalError`
    → HTTP **500** + 一句用户看不懂的 sqlite 原文 → 现在**建库时**就**明确报错**
    （「库结构过旧 → 请重建」）→ **响亮**且**给出路**。

    :param db_path: 库文件路径
    :raises OutdatedDatabaseError: 库结构**过旧**（缺列）时
    """
    connection = connect(db_path)
    try:
        # ⚠️ **列核对必须在建表脚本**之前**（审计 **BK5** · P3）：
        # 旧次序（旧写法：先 `executescript`）→ 旧库缺「**被索引引用的列**」
        # （如 `materials.status` / `jobs.queue`）→ 建表脚本里的 `CREATE INDEX`
        # **先炸 sqlite 原文**（`no such column: status`）
        # → 那**不是** `OutdatedDatabaseError` → `run()` **接不住** → **裸 traceback**
        # （没有中文提示、没有出路）。
        # ⚠️ **幂等加列**（审计 BV1）：**先**补上本批新增的列 → **再**做列核对
        # → 旧库**只缺这一列**时**不必**重建（**不破坏已有库**）。
        _add_missing_columns(connection)
        _assert_columns_are_current(connection, db_path)
        try:
            connection.executescript(SCHEMA)
        except sqlite3.OperationalError as exc:
            # ⚠️ **兜底**：万一建表脚本还是撞上 sqlite 原文 → **重抛成同一个可读的错误**
            # → 启动路径**只有一种**失败形态（中文提示 + 出路）。
            raise OutdatedDatabaseError(
                f"库结构过旧：{db_path}（{exc}）"
                "（本项目**没有迁移机制** → 改结构即要求重建）"
                f"→ 请**重建库**：删掉 {db_path} 后重启服务"
                "（旧库里的素材**需要重新登记**）"
            ) from exc
    finally:
        connection.close()
