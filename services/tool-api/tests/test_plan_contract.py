"""**计划 §6.1 与代码的字段双向守卫**（审计 **BA9** · P3）。

⚠️ **这一条守的是什么**：实施计划 §6.1 列了**额外字段**（`jobs.title` / `jobs.source_kind` /
`jobs.material_id` / `materials.source_kind` / `materials.source_captured_at` /
`materials.stage_rotation` / `requests.id`）→ 审计方实测「把 `materials.stage_rotation`
写成 π → **存活**」→ **规格与代码可能各说各话**（且 `stage_rotation` 写坏 = **8 点方位
系统性错位且不报错** · `AGENTS.md` §3.1）。

本文件把 §6.1 的字段清单**从计划里读**（**不抄一份**）→ **双向**核对：

* **规格有 → 代码必须有**（§6.1 的每一列都在库里）；
* **代码有 → 规格必须列**（库里的每一列都在 §6.1 里）；
* **规格改了 → 立刻变红**。

另有一条**前向指针守卫**（第五十四轮审计 §0.72.10）：计划里提到但**尚未建**的表
（`job_logs` / `job_files`）→ **必须**标着「尚未实现」+ **指向附录 B 里一个未完成的任务号**
→ **不许**默默留着「指向不存在的东西」。
"""

from __future__ import annotations

import re
import sqlite3
from pathlib import Path

from fastapi.testclient import TestClient
from helpers import REPO_ROOT
from tool_api import db

#: 实施计划（§6.1 的表结构 · 附录 B 的任务号）。
PLAN_PATH: Path = REPO_ROOT / "后台工具实施计划.md"

#: 本棒已落地的四张表（`job_logs` / `job_files` **尚未实现** · 见附录 B T20-B1）。
IMPLEMENTED_TABLES: tuple[str, ...] = ("jobs", "materials", "requests", "settings")


def _plan_text() -> str:
    """读实施计划全文。

    :returns: 文本
    """
    return PLAN_PATH.read_text(encoding="utf-8")


def _split_top_level(body: str) -> list[str]:
    """按**顶层逗号**切分一段 SQL 片段。

    :param body: 片段
    :returns: 切分结果
    """
    parts: list[str] = []
    depth = 0
    current: list[str] = []
    for char in body:
        if char == "(":
            depth += 1
        elif char == ")":
            depth -= 1
        if char == "," and depth == 0:
            parts.append("".join(current))
            current = []
            continue
        current.append(char)
    parts.append("".join(current))
    return parts


def _plan_tables() -> dict[str, tuple[list[str], bool, str]]:
    """从计划 §6.1 的 SQL 块里读出**表 → （列 · 是否尚未实现 · 表后面的说明）**。

    :returns: 表名 → （列名列表 · 是否尚未实现 · 尾部说明）
    """
    text = _plan_text()
    section = text.split("### 6.1 SQLite 表", 1)[1].split("### 6.2", 1)[0]
    block = section.split("~~~sql", 1)[1].split("~~~", 1)[0]
    tables: dict[str, tuple[list[str], bool, str]] = {}
    index = 0
    while True:
        match = re.search(r"([A-Za-z_][A-Za-z0-9_]*)\s*\(", block[index:])
        if match is None:
            break
        name = match.group(1)
        open_paren = index + match.end() - 1
        depth = 0
        end = open_paren
        for position in range(open_paren, len(block)):
            char = block[position]
            if char == "(":
                depth += 1
            elif char == ")":
                depth -= 1
                if depth == 0:
                    end = position
                    break
        body = block[open_paren + 1 : end]
        # ⚠️ **列名解析前必须先剥掉 `--` 行注释**（计划里的注释写在列后面 →
        # 不剥的话，注释会粘到**下一列**的名字上 → 解析出根本不存在的列）。
        body = "\n".join(
            line if line.find("--") == -1 else line[: line.find("--")] for line in body.splitlines()
        )
        line_end = block.find("\n", end)
        tail = block[end + 1 : line_end if line_end != -1 else len(block)]
        columns: list[str] = []
        for part in _split_top_level(body):
            tokens = part.strip().split()
            if not tokens:
                continue
            if tokens[0].upper() in {"PRIMARY", "FOREIGN", "UNIQUE", "CHECK", "CONSTRAINT"}:
                continue
            columns.append(tokens[0])
        tables[name] = (columns, "尚未实现" in tail, tail.strip())
        index = end + 1
    return tables


def _db_columns(connection: sqlite3.Connection, table: str) -> list[str]:
    """库里某张表的列名。

    :param connection: 数据库连接
    :param table: 表名
    :returns: 列名列表
    """
    rows = connection.execute(f"PRAGMA table_info({table})").fetchall()
    return [str(row["name"]) for row in rows]


def test_the_plan_and_the_code_agree_on_every_column(tmp_path: Path) -> None:
    """**双向核对**：§6.1 的每一列都在库里 · 库里的每一列都在 §6.1 里。

    ⚠️ **反例**：把 §6.1 里的 `materials.source_kind` 删掉 → **代码有、规格没列** → **红**。
    """
    db_path = tmp_path / "tool.db"
    db.init_db(db_path)
    planned = _plan_tables()
    with db.session(db_path) as connection:
        for table in IMPLEMENTED_TABLES:
            assert table in planned, f"计划 §6.1 里找不到表 {table}"
            columns, pending, _ = planned[table]
            assert not pending, f"表 {table} 在计划里被标成「尚未实现」"
            actual = _db_columns(connection, table)
            missing = [column for column in columns if column not in actual]
            assert missing == [], f"计划 §6.1 列了、库里没有：{table}.{missing}"
            extra = [column for column in actual if column not in columns]
            assert extra == [], f"库里有、计划 §6.1 没列：{table}.{extra}"


def test_every_table_the_plan_mentions_is_either_built_or_registered_as_pending(
    tmp_path: Path,
) -> None:
    """**前向指针守卫**：计划里提到的表 → **要么已建**，**要么挂在未完成的任务号上**。

    ⚠️ **反例**：把 §6.1 里 `job_files` 那行的「尚未实现」标注删掉 → **红**。
    """
    db_path = tmp_path / "tool.db"
    db.init_db(db_path)
    planned = _plan_tables()
    unfinished = {
        match.group(1) for match in re.finditer(r"^\[ \] (T[0-9A-Za-z-]+)", _plan_text(), re.M)
    }
    finished = {
        match.group(1) for match in re.finditer(r"^\[x\] (T[0-9A-Za-z-]+)", _plan_text(), re.M)
    }
    with db.session(db_path) as connection:
        built = {
            str(row["name"])
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
            ).fetchall()
        }
    for table, (_columns, pending, tail) in planned.items():
        if table in built:
            assert not pending, f"表 {table} 已经建好，计划 §6.1 却还标着「尚未实现」"
            continue
        assert pending, f"计划 §6.1 提到表 {table}，但它既没建、也没标「尚未实现」"
        task_ids = re.findall(r"T[0-9]+(?:-B[0-9]+)?", tail)
        assert task_ids, f"表 {table} 标着「尚未实现」，却没指向任何任务号：{tail}"
        for task_id in task_ids:
            assert task_id in unfinished, f"表 {table} 指向的任务号 {task_id} 不是未完成的任务"
            assert task_id not in finished, f"表 {table} 指向的任务号 {task_id} 已经关闭"


def test_the_stage_rotation_stays_within_one_turn(
    client: TestClient, material_payload: dict[str, str]
) -> None:
    """**`stage_rotation` 的取值域** = ±2π（超界 → **拒绝登记**）。

    ⚠️ **为什么**：它是**机位角**（`AGENTS.md` §3.1）→ 施加错 = **8 点方位系统性错位且不报错**。
    """
    payload = dict(material_payload)
    payload["stage_rotation"] = 10.0
    response = client.post("/api/materials", json=payload)
    assert response.status_code == 422, response.text
    assert client.get(f"/api/materials/{material_payload['id']}").status_code == 404


def test_the_stage_rotation_defaults_to_zero(
    client: TestClient, material_payload: dict[str, str]
) -> None:
    """**`stage_rotation` 的默认值** = 0（不写就是「机位正对舞台前方」）。

    ⚠️ **反例**：把默认值改成别的数 → **红**。
    """
    response = client.post("/api/materials", json=material_payload)
    assert response.status_code == 201, response.text
    assert response.json()["stage_rotation"] == 0.0
