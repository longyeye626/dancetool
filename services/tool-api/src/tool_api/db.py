"""**SQLite 的库结构与连接**（方案 §5.4 · 实施计划 §6.1）。

**五张表**（字段**逐条**按方案 §5.4；实施计划 §6.1 的额外字段一并落库）：

* **`jobs`**：id · source · queue · status · stage · progress · error ·
  created_at · updated_at · out_dir（+ §6.1 的 title / source_kind / material_id）
* **`materials`**：id · song · version_type · status · path · source_url · license ·
  license_evidence · reviewer · reviewed_at · created_at · published_at
  （+ §6.1 的 source_kind / source_captured_at / stage_rotation）
* **`requests`**：song · requester · source_channel · status · material_id ·
  created_at · notified_at（+ §6.1 的自增 id）
* **`settings`**：key · value
* **`job_logs`**：id · job_id · stage · level · message · created_at
  （**作业日志** · 方案 §5.4 · **T20 起有写入端**；`job_files` 仍属 **T20-B1**）

（字段以**方案 §5.4** 为准；§6.1 的额外字段以「+」标出。）

⚠️ **受控列的取值机写进库里的 CHECK 约束** → **不可能**存进非法值（不止靠应用层自觉）。
（审计 **BC3** · P3：**受控列 = 应用层有取值机的列** → 每一列都要有 CHECK
→ `jobs.source_kind` 与 `materials.stage_rotation` 原来**漏了** → 本版补上。）
⚠️ **stage 机的并发保护**（审计 **BA4**）：`jobs.stage` 的回写走**比较并交换**
（`UPDATE … WHERE id = ? AND stage = ?` + **检查受影响行数**）→ 并发回退**影响 0 行**
→ **当场拒绝**（不是静默覆盖）。
⚠️ **次序 tie-breaker = `rowid`**（审计 **BA8**）：`created_at` 只到**秒** → 同秒内的次序
靠 SQLite 的**单调插入序** `rowid` → **不许**用 `id`（尾段是**短随机**）。
⚠️ **不用网络盘 / 同步盘**（实施计划 §6.6「坑」）。
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Final

__all__ = ["SCHEMA", "connect", "init_db", "session"]


def _in_clause(column: str, values: tuple[str, ...]) -> str:
    """生成一段 CHECK 约束的取值列表。

    :param column: 列名
    :param values: 允许的取值
    :returns: `IN ('a', 'b')` 形式的片段
    """
    joined = ", ".join(f"'{value}'" for value in values)
    return f"{column} IN ({joined})"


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
    source_kind TEXT NOT NULL CHECK ({_in_clause("source_kind", ("url", "local"))}),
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
    source_kind TEXT,
    source_captured_at TEXT NOT NULL,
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
    """建库 / 建表（**幂等**）。

    :param db_path: 库文件路径
    """
    connection = connect(db_path)
    try:
        connection.executescript(SCHEMA)
    finally:
        connection.close()
