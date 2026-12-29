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

import ast
import re
import sqlite3
import tempfile
from pathlib import Path

from fastapi.testclient import TestClient
from helpers import REPO_ROOT
from tool_api import db

#: 实施计划（§6.1 的表结构 · 附录 B 的任务号）。
PLAN_PATH: Path = REPO_ROOT / "后台工具实施计划.md"

#: 本棒已落地的表（`job_logs` · **T20** 批内 · `job_files` · **T20-B1**）。
IMPLEMENTED_TABLES: tuple[str, ...] = (
    "jobs",
    "materials",
    "requests",
    "settings",
    "job_logs",
    "job_files",
)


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


def _plan_tables() -> dict[str, dict[str, object]]:
    """从计划 §6.1 的 SQL 块里读出**每张表的列规格**。

    📌 **每列三样东西**：列名 · **是否 NOT NULL** · **列后面的注释**（取值域写在那里）
    —— 审计 **BC4** · P3：守卫**只比列名** → 守不住「必填列被建成可空」。

    :returns: 表名 → {columns · notnull · comments · pending · tail}
    """
    text = _plan_text()
    section = text.split("### 6.1 SQLite 表", 1)[1].split("### 6.2", 1)[0]
    block = section.split("~~~sql", 1)[1].split("~~~", 1)[0]
    tables: dict[str, dict[str, object]] = {}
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
        line_end = block.find("\n", end)
        tail = block[end + 1 : line_end if line_end != -1 else len(block)]
        columns: list[str] = []
        notnull: dict[str, bool] = {}
        comments: dict[str, str] = {}
        # ⚠️ **逐行处理**：一行里可能有**多列**（`source_url TEXT NOT NULL, source_kind TEXT`）
        # → 注释挂在**那一行**上 → **先剥注释、再切顶层逗号**（不剥的话，
        # 注释会粘到**下一列**的名字上 → 解析出根本不存在的列）。
        for line in body.splitlines():
            code, _, comment = line.partition("--")
            for part in _split_top_level(code):
                tokens = part.strip().split()
                if not tokens:
                    continue
                if tokens[0].upper() in {"PRIMARY", "FOREIGN", "UNIQUE", "CHECK", "CONSTRAINT"}:
                    continue
                columns.append(tokens[0])
                notnull[tokens[0]] = "NOT NULL" in " ".join(tokens).upper()
                comments[tokens[0]] = comment.strip()
        tables[name] = {
            "columns": columns,
            "notnull": notnull,
            "comments": comments,
            "pending": "尚未实现" in tail,
            "tail": tail.strip(),
        }
        index = end + 1
    return tables


def _plan_domain(comment: str) -> set[str] | None:
    """从计划 §6.1 的**列注释**里读出**枚举取值域**。

    ⚠️ **只认「以 `|` 分隔的枚举」**（如 `queued|running|done|failed|canceled`）；
    其余注释（散文、取值域区间、中文说明）→ `None`（**不是**枚举）。

    :param comment: 列注释
    :returns: 取值集合（不是枚举时为 `None`）
    """
    tokens = comment.split()
    run: list[str] = []
    for token in tokens:
        if re.fullmatch(r"[A-Za-z0-9_|]+", token):
            run.append(token)
        else:
            break
    if not run:
        return None
    joined = " ".join(run)
    if "|" not in joined:
        return None
    values = {value.strip() for value in joined.split("|") if value.strip()}
    return values or None


def _table_body(sql: str) -> str:
    """取 `CREATE TABLE` 语句的**括号内**部分。

    :param sql: 建表语句
    :returns: 括号内的文本
    """
    open_paren = sql.index("(")
    depth = 0
    for position in range(open_paren, len(sql)):
        char = sql[position]
        if char == "(":
            depth += 1
        elif char == ")":
            depth -= 1
            if depth == 0:
                return sql[open_paren + 1 : position]
    return sql[open_paren + 1 :]


def _db_enum_domains(connection: sqlite3.Connection, table: str) -> dict[str, set[str]]:
    """库里某张表的**枚举型 CHECK**（列名 → 取值集合）。

    ⚠️ **只取 `IN (...)` 形式**：范围型 CHECK（`progress` / `stage_rotation`）
    **不是**枚举 → 由各自的取值域断言守（见 `test_value_domains.py`）。

    :param connection: 数据库连接
    :param table: 表名
    :returns: 列名 → 取值集合
    """
    row = connection.execute(
        "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = ?", (table,)
    ).fetchone()
    if row is None or row["sql"] is None:
        return {}
    domains: dict[str, set[str]] = {}
    for definition in _split_top_level(_table_body(str(row["sql"]))):
        tokens = definition.strip().split()
        if not tokens:
            continue
        match = re.search(r"IN \(([^)]*)\)", definition)
        if match is None:
            continue
        values = set(re.findall(r"'([^']*)'", match.group(1)))
        if values:
            domains[tokens[0]] = values
    return domains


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
            spec = planned[table]
            columns = spec["columns"]
            pending = spec["pending"]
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
    # ⚠️ **「未完成」= `[ ]`（未开工）**或**`[~]`（进行中）**——
    # 守卫的**本意**是「表不许指向**已关闭**的任务」（`[x]`）→ `[~]` **不算关闭**
    # （例：`T20-B1` 已建了 `job_logs`、还差 `job_files` → `[~]`）。
    unfinished = {
        match.group(1)
        for match in re.finditer(r"^\[(?: |~)\] (T[0-9A-Za-z-]+)", _plan_text(), re.M)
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
    for table, spec in planned.items():
        pending = spec["pending"]
        tail = spec["tail"]
        if table in built:
            assert not pending, f"表 {table} 已经建好，计划 §6.1 却还标着「尚未实现」"
            continue
        assert pending, f"计划 §6.1 提到表 {table}，但它既没建、也没标「尚未实现」"
        task_ids = re.findall(r"T[0-9]+(?:-B[0-9]+)?", tail)
        assert task_ids, f"表 {table} 标着「尚未实现」，却没指向任何任务号：{tail}"
        for task_id in task_ids:
            assert task_id in unfinished, f"表 {table} 指向的任务号 {task_id} 不是未完成的任务"
            assert task_id not in finished, f"表 {table} 指向的任务号 {task_id} 已经关闭"


def test_the_plan_and_the_code_agree_on_every_column_nullability(tmp_path: Path) -> None:
    """**可空性逐项一致**（审计 **BC4** · P3）：计划 §6.1 的 `NOT NULL` ↔ 库的 `notnull`。

    ⚠️ **为什么**：§6.1 自己写着「**审核字段必填** → 缺任一 → **拒绝登记**」，
    而同一节的 SQL 块却把**七个必填列**写成**可空** → 两层各说各话（**不报错**）
    → 照 §6.1 建表 → 「获取日期」的病灶（审计 **BA2**）**原地复活**。

    ⚠️ **反例**：把计划 §6.1 里的 `materials.source_captured_at` 改成可空
    → 本用例**红**（**规格改对**也会红 —— 这正是「只比列名」的守卫看不见的那一面）。
    """
    db_path = tmp_path / "tool.db"
    db.init_db(db_path)
    planned = _plan_tables()
    with db.session(db_path) as connection:
        for table in IMPLEMENTED_TABLES:
            spec = planned[table]
            planned_notnull = spec["notnull"]
            rows = connection.execute(f"PRAGMA table_info({table})").fetchall()
            for row in rows:
                column = str(row["name"])
                assert column in planned_notnull, f"计划 §6.1 里找不到列 {table}.{column}"
                assert bool(row["notnull"]) == planned_notnull[column], (
                    f"{table}.{column} 的可空性不一致：计划 NOT NULL = {planned_notnull[column]}"
                    f" · 代码 notnull = {bool(row['notnull'])}"
                )


def test_the_plan_and_the_code_agree_on_every_value_domain(tmp_path: Path) -> None:
    """**取值域逐项一致**（审计 **BC4** · P3）：计划 §6.1 的枚举注释 ↔ 库里的 CHECK。

    ⚠️ **双向**：计划里写了取值域 → 库里**必须**有对应的 CHECK；
    库里有枚举 CHECK → 计划里**必须**写同一个取值域。

    ⚠️ **反例 ①**：把 `jobs.source_kind` 的 CHECK 删掉 → 计划里的 `url | local` 变成**空头支票**
    → 本用例**红**。
    ⚠️ **反例 ②**：把计划里的取值域改错 → 本用例**红**。
    """
    db_path = tmp_path / "tool.db"
    db.init_db(db_path)
    planned = _plan_tables()
    with db.session(db_path) as connection:
        for table in IMPLEMENTED_TABLES:
            spec = planned[table]
            comments = spec["comments"]
            domains = _db_enum_domains(connection, table)
            for column, comment in comments.items():
                domain = _plan_domain(str(comment))
                if domain is None:
                    continue
                assert column in domains, (
                    f"{table}.{column} 在计划 §6.1 里写了取值域 {sorted(domain)}，库里却没有 CHECK"
                )
                assert domains[column] == domain, (
                    f"{table}.{column} 的取值域不一致："
                    f"计划 {sorted(domain)} vs 库 {sorted(domains[column])}"
                )
            for column, values in domains.items():
                domain = _plan_domain(str(comments.get(column, "")))
                assert domain is not None, (
                    f"{table}.{column} 在库里有枚举 CHECK {sorted(values)}，但计划 §6.1 没写取值域"
                )
                assert domain == values, (
                    f"{table}.{column} 的取值域不一致：计划 {sorted(domain)} vs 库 {sorted(values)}"
                )


#: `AGENTS.md`（红线）· `实施方案.md`（规格层）—— **守卫读的是原文，不抄一份**。
AGENTS_PATH: Path = REPO_ROOT / "AGENTS.md"
SCHEME_PATH: Path = REPO_ROOT / "实施方案.md"


def _red_line_review_field_map() -> dict[str, str]:
    """**红线六项**的中文标签 → 库里的列名（标签的**唯一出处** = 代码层那一份）。

    ⚠️ **为什么不再抄一份**：标签已经在 `tool_api.stages.REVIEW_FIELD_LABELS`
    → 前端按接口返回渲染 → 抄一份 = 两处各说各话（审计 **BH2** 的同一族病灶）。

    ⚠️ **本守卫仍然有效**：它查的是「**红线原文里**有没有这些标签」
    → 标签一旦被改成一个红线里没有的词 → **立刻红**。

    :returns: 中文标签 → 列名
    """
    from tool_api.stages import REVIEW_FIELD_LABELS

    return {label: name for name, label in REVIEW_FIELD_LABELS.items() if name != "license"}


def _red_line_review_fields() -> list[str]:
    """从 `AGENTS.md` §5 规则 4 **读出**那六项（**不抄一份** → 红线改了立刻变红）。

    :returns: 列名列表（按红线里的顺序）
    """
    text = AGENTS_PATH.read_text(encoding="utf-8")
    line = next(
        (row for row in text.splitlines() if "每条素材必须记录来源" in row),
        None,
    )
    assert line is not None, "AGENTS.md §5 规则 4 的那一行不见了"
    fields: list[str] = []
    for label, column in _red_line_review_field_map().items():
        assert label in line, f"AGENTS.md §5 规则 4 里没有「{label}」这一项"
        fields.append(column)
    return fields


def _review_field_lists(text: str, marker: str) -> list[str]:
    """从一段文本里抽出所有「审核字段必填清单」（**只认真清单**）。

    ⚠️ **怎么区分「清单」与「顺口一提」**：清单的每一项都必须是**列名**
    （小写字母 + 下划线）→ 别的行（如「审核字段必填（缺一 → 拒绝登记）」）**不算**。

    :param text: 文本
    :param marker: 清单行的标记（`**审核字段必填**（` / `**审核字段（`）
    :returns: 清单列表（每条是**逐字**的原文）
    """
    lists: list[str] = []
    for line in text.splitlines():
        if marker not in line:
            continue
        start = line.index(marker) + len(marker)
        end = line.find("）", start)
        if end == -1:
            continue
        items = [item.strip().strip("`") for item in line[start:end].split("/")]
        if not items or not all(re.fullmatch(r"[a-z][a-z0-9_]*", item) for item in items):
            continue
        lists.append(line[start:end].strip())
    return lists


def test_the_review_field_lists_are_identical_everywhere() -> None:
    """**「审核字段必填」清单处处逐字一致**（审计 **BD2** · P3）。

    ⚠️ **守的是什么**：第五十五轮实测「计划里**三处**清单**互不相同**
    （一处缺「获取日期」、两处缺「版本类型」）→ **几层各说各话、都不报错**
    → 照着任一处实现 → 登记层与红线**各说各话**。

    ⚠️ **四处都要对**：计划 §6.1 / 计划 T19 实施记录 / 计划 BA2 整改记录
    + **规格层**（`实施方案.md` §5.4）+ **代码**（登记层与发布层**同一份**）。

    ⚠️ **反例 ①**：把三处里的任意一处改掉（例如删掉「版本类型」）→ 本用例**红**。
    ⚠️ **反例 ②**：把 `REVIEW_FIELDS` 里的「版本类型」删掉 → 本用例**红**。
    ⚠️ **反例 ③**：把 `AGENTS.md` §5 规则 4 的「版本类型」删掉 → 本用例**红**。
    """
    from tool_api.stages import REVIEW_FIELDS

    plan_lists = _review_field_lists(_plan_text(), "**审核字段必填**（")
    assert len(plan_lists) == 3, (
        f"计划里应有 3 处「审核字段必填」清单，实际 {len(plan_lists)} 处：{plan_lists}"
    )
    assert len(set(plan_lists)) == 1, f"三处清单不一致（审计 BD2）：{plan_lists}"

    listed = [item.strip().strip("`") for item in plan_lists[0].split("/")]
    six = _red_line_review_fields()
    assert listed == [*six, "license"], (
        f"清单 = 红线六项 + license（额外项），实际 {listed}（红线六项 = {six}）"
    )
    assert list(REVIEW_FIELDS) == listed, (
        f"代码层（登记层与发布层共用的那一份）= {list(REVIEW_FIELDS)}，与清单 {listed} 不一致"
    )

    scheme_lists = _review_field_lists(SCHEME_PATH.read_text(encoding="utf-8"), "**审核字段（")
    assert len(scheme_lists) == 1, (
        f"实施方案.md §5.4 的审核字段清单应恰好一处，实际 {len(scheme_lists)}"
    )
    scheme_listed = [item.strip().strip("`") for item in scheme_lists[0].split("/")]
    assert scheme_listed == listed, (
        f"实施方案.md §5.4 的清单 {scheme_listed} 与计划 {listed} 不一致（审计 BD2）"
    )


def test_the_publish_time_check_covers_the_same_review_fields() -> None:
    """**发布前的必查字段 = 登记时的必填字段**（审计 **BD2** · P3 · 同一份清单）。

    ⚠️ **为什么**：登记层拒了「缺获取日期」，发布层却**不查**它 → 两层各说各话
    → 素材一路走到发布那一刻才被拒（**最贵的修法**）。

    ⚠️ **反例**：把发布层的清单改短（去掉「版本类型」/「获取日期」）→ 本用例**红**。
    """
    import inspect

    from tool_api import stages

    source = inspect.getsource(stages.assert_publishable)
    assert "for field in REVIEW_FIELDS:" in source, (
        "发布前的必查字段必须逐项走 REVIEW_FIELDS（与登记层同一份 · 审计 BD2）"
    )


# ═══════════════════════════════════════════════════════════════════════════
# **「漂移不可能」那句说过头的话**（审计 **BK6** · P3）
# ═══════════════════════════════════════════════════════════════════════════
#
# ⚠️ **病灶**：\`BI3\` 已经把规格层与 §6.3 / §6.4 的说法**订正**成准确表述
# → 但 T21 的**实施记录那张表**里**还留着旧说法**
# → **同一份文档里两个说法** = 「几层各说各话」（审计 BK6 的原话）。
#
# ⚠️ **抗漂移的写法**：断言里**不写死整句** ——
# 那句**准确表述从 \`实施方案.md\` 里现取** → 规格改了 → 守门**跟着改**
# → 计划与规格**不可能**各说各话（**除非两边都改** → 那时守门**立刻红**）。

#: **允许引用「说过头那句」的逐处清单**（审计 **BL5** · **P3**）。
#:
#: ⚠️ **为什么不用「±3 行窗口 + 订正标记词」**：那种豁免**把每一处都放行了**
#: → 计划里 6 处含「漂移不可能」的行**全部**被豁免 → 守卫**对它针对的那一格**
#: （T21 实施记录）**根本没有牙**（审计方的实测：会被这条守卫判红的行 = **0**）。
#: → 现在改成**逐处登记**：每一处**允许**引用那句话的行**必须登记在这里**
#: （**锚点** + **为什么允许**）→ **未登记的行判红** → 守卫**有牙**。
#:
#: ⚠️ **为什么登记的是「锚点」而不是行号**：行号会随计划增删而漂
#: → 锚点是一段**唯一**的文字 → 计划改了那一行 → 锚点**命中不到**
#: → `test_every_allowed_overclaim_quote_is_actually_still_there` **当场红**
#: → 清单**不许**变成「什么都放行」的橡皮章。
OVERCLAIM_QUOTE_ALLOWLIST: tuple[tuple[str, str], ...] = (
    (
        "计划与方案里那句「漂移不可能」",
        "§2 的整改背景：在**讲**那句被订正过的话（**引用** ≠ **断言**）",
    ),
    (
        "计划里那句「漂移不可能」**订正**成与规格一致的口径",
        "§2 的整改条目：登记 BK6 做了什么（**引用** ≠ **断言**）",
    ),
    (
        "§5.4 的「漂移不可能」**订正**",
        "§7 的 BJ3 实施记录：登记那次的订正动作（**引用** ≠ **断言**）",
    ),
    (
        "把 T21 那一格**改回**「漂移不可能」",
        "§7 的 BK6 实施记录：**变异说明**（写的是「改回什么」· **引用** ≠ **断言**）",
    ),
    (
        "「漂移**不可能**」那句**说过头了**",
        "§6.3 的端点说明：**指出那句说过头**（**引用** ≠ **断言**）",
    ),
    (
        "「漂移**不可能**」这句**说过头了**",
        "§6.4 的说明：**指出那句说过头**（**引用** ≠ **断言**）",
    ),
)


def _canonical_no_drift_claim() -> str:
    """从**规格层**（`实施方案.md`）读出那句**准确表述**（**不写死整句**）。

    ⚠️ **为什么取「最长的那个」**：规格层里既有那句准确表述，
    也有「准确说法是『…三者不会漂』」这种**转述** → 取最长的 = 取**原句**。

    :returns: 那句准确表述
    """
    text = SCHEME_PATH.read_text(encoding="utf-8")
    matches = re.findall(r"[一-鿿]+不会漂", text)
    assert matches, "实施方案.md §5.4 里找不到「不会漂」那句准确表述（规格层被改坏了）"
    return max(matches, key=len)


def test_the_plan_quotes_the_canonical_no_drift_claim() -> None:
    """**计划里必须逐字引用规格层那句准确表述**（审计 **BK6** · P3）。

    ⚠️ **为什么抗漂移**：期望值**从规格层现取** → 规格改了 → 守门**跟着改**
    → 计划与规格**不会**各说各话。

    ⚠️ **反例**：把计划里那句**改回**「漂移不可能」→ 本用例**红**。
    """
    claim = _canonical_no_drift_claim()
    assert claim in _plan_text(), (
        f"计划里必须逐字引用规格层那句准确表述：{claim!r}"
        "（审计 BK6：同一份文档里两个说法 = 几层各说各话）"
    )


def test_the_plan_never_asserts_the_overclaim() -> None:
    """**说过头的那句**不许被当成结论**断言**（审计 **BK6 / BL5** · P3）。

    ⚠️ **为什么承重**：旧判据是「±3 行窗口 + 订正标记词」豁免 → 计划里 6 处
    含「漂移不可能」的行**全部**被豁免 → 这条守卫**对它针对的那一格**
    （T21 实施记录）**根本没有牙**（审计方的实测：会被判红的行 = **0**）。
    → 现在是**逐处登记的允许清单** → **未登记的行判红** → 守卫**有牙**。

    ⚠️ **反例**：把 T21 实施记录那一格**改回**「漂移不可能」→
    那一格**不在**允许清单里 → 本用例**红**（审计 BL5）。
    """
    lines = _plan_text().splitlines()
    offenders: list[str] = []
    for index, line in enumerate(lines):
        if "漂移不可能" not in line.replace("*", ""):
            continue
        if any(anchor in line for anchor, _reason in OVERCLAIM_QUOTE_ALLOWLIST):
            continue
        offenders.append(f"第 {index + 1} 行：{line.strip()[:60]}")
    assert not offenders, (
        "计划里不许把「漂移不可能」当结论断言（审计 BK6 / BL5）："
        + "；".join(offenders)
        + "（要**引用**它 → 在守门文件里**逐处登记**允许清单）"
    )


def test_every_allowed_overclaim_quote_is_actually_still_there() -> None:
    """**允许清单不许腐化**（审计 **BL5** · P3）。

    ⚠️ **为什么这条承重**：允许清单是**逐处**登记的 → 计划改了那一行
    （订正 / 合并 / 删除）→ 清单里那条**锚点命中 0 次** → 它已经**失效**
    （或**指错了地方**）→ 必须**当场红**（否则清单会慢慢变成
    「**什么都放行**」的橡皮章 → 守卫**又没有牙**）。

    ⚠️ **反例**：把计划里被登记的那一行删掉 → 本用例**红**（锚点命中 0 次）。
    """
    lines = _plan_text().splitlines()
    stale: list[str] = []
    for anchor, _reason in OVERCLAIM_QUOTE_ALLOWLIST:
        hits = [index + 1 for index, line in enumerate(lines) if anchor in line]
        if len(hits) != 1:
            stale.append(f"{anchor!r} → 命中 {len(hits)} 次（第 {hits} 行）")
    assert not stale, (
        "允许清单里这些条目**没有恰好命中一行**（计划改了行 → 清单要跟着改）：" + "；".join(stale)
    )


def test_the_allowlist_never_covers_the_t21_decision_row() -> None:
    """**允许清单不许把 T21 那一格放行**（审计 **BL5** · P3）。

    ⚠️ **为什么这条承重**：T21 实施记录那一格**就是**这条守卫**针对的那一格**
    → 它一旦进了允许清单 → 守卫**又没有牙**了 → 必须**禁止**。

    ⚠️ **反例**：把 T21 那一格的锚点加进允许清单 → 本用例**红**。
    """
    rows = [line for line in _plan_text().splitlines() if "必填清单一份真相源" in line]
    assert len(rows) == 1, f"找不到 T21 的「必填清单一份真相源」那一行（{len(rows)} 行）"
    for anchor, _reason in OVERCLAIM_QUOTE_ALLOWLIST:
        assert anchor not in rows[0], (
            f"允许清单不许覆盖 T21 那一格（锚点 {anchor!r}）—— 那一格就是守卫**针对的位置**"
            "（审计 BL5：放行它 = 守卫又没有牙）"
        )


def test_the_t21_decision_row_quotes_the_canonical_claim() -> None:
    """**T21 实施记录那张表**必须引用那句准确表述（审计 **BK6** · P3）。

    ⚠️ **为什么单开一条**：上一条守的是「**全文**不许断言过头的话」
    → 但「**具体那一格**订正了没有」是**另一条**判据 → 两条都要守。
    """
    claim = _canonical_no_drift_claim()
    rows = [line for line in _plan_text().splitlines() if "必填清单一份真相源" in line]
    assert len(rows) == 1, f"找不到 T21 的「必填清单一份真相源」那一行（{len(rows)} 行）"
    assert claim in rows[0], (
        f"T21 实施记录那一格必须逐字引用规格层那句准确表述：{claim!r}（审计 BK6）"
    )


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


# ── 附录 B 的**功能类任务号**守卫（审计 **BM5** · P3）────────────────────────────

#: **功能类任务号**（**没有代码事实就不许勾成 `[x]`**）。
#:
#: ⚠️ **为什么单独登记**：前向指针守卫只覆盖「**表**」这一类 → **功能类**的勾选与事实之间
#: → **没有任何守门** → 勾成 `[x]` 而没实现 → **门禁全绿**、台账却写着「已完成」
#: → 「素材登记 ≠ 已组包」这类缺口会**从台账上消失**（审计 **BM5** 的原话）。
FUNCTIONAL_TASK_IDS: tuple[str, ...] = ("T18-B3", "T20-B1", "T21-B1", "T24", "T27")


def _appendix_b_marks() -> tuple[set[str], set[str]]:
    """附录 B 的**已关闭**（`[x]`）与**未关闭**（`[ ]` / `[~]`）任务号。

    :returns: (已关闭集合, 未关闭集合)
    """
    text = _plan_text()
    finished = {m.group(1) for m in re.finditer(r"^\[x\] (T[0-9A-Za-z-]+)", text, re.M)}
    unfinished = {m.group(1) for m in re.finditer(r"^\[(?: |~)\] (T[0-9A-Za-z-]+)", text, re.M)}
    return finished, unfinished


def _declared_unfinished_tasks() -> set[str]:
    """计划里**机器可读**的「未关闭任务号」清单（审计 **BM5**）。

    :returns: 声明的未关闭任务号集合
    """
    match = re.search(r"<!--\s*未关闭任务号（机器可读[^>]*?：([^>]*?)-->", _plan_text())
    assert match is not None, (
        "计划附录 B 顶部必须有「未关闭任务号（机器可读 …）：… -->」那一行（审计 BM5）"
    )
    return {item.strip() for item in match.group(1).split(",") if item.strip()}


def _candidates_emit_point_part_and_sections() -> bool:
    """`candidates.py` 的**运行期代码**里有没有 `point_part` / `sections` 这两个键。

    ⚠️ **只认属性名 / 关键字名**（AST）→ **注释与文档字符串不算**（它们提到过这两个词）。
    """
    source = (REPO_ROOT / "services" / "pipeline" / "src" / "pipeline" / "candidates.py").read_text(
        encoding="utf-8"
    )
    names: set[str] = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Attribute):
            names.add(node.attr)
        elif isinstance(node, ast.keyword) and node.arg is not None:
            names.add(node.arg)
    return {"point_part", "sections"} <= names


def _job_files_table_exists() -> bool:
    """`job_files` 表建了没有（`T20-B1` 的另一半）。"""
    with tempfile.TemporaryDirectory() as tmp:
        db_path = Path(tmp) / "tool.db"
        db.init_db(db_path)
        with db.session(db_path) as connection:
            rows = connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table' AND name = 'job_files'"
            ).fetchall()
    return len(rows) == 1


def _has_production_caller_of_assemble_package() -> bool:
    """**`assemble_package` 在生产代码里有没有调用方**（组包有没有接线）。"""
    for path in sorted((REPO_ROOT / "services").rglob("*.py")):
        if "tests" in path.parts or path.name == "assemble.py":
            continue
        if "assemble_package" in path.read_text(encoding="utf-8"):
            return True
    return False


def _tool_layer_is_not_a_shell() -> bool:
    """`@material/tool` 的入口是不是**空壳**（只有 `export {};`）。"""
    source = (REPO_ROOT / "packages" / "material" / "src" / "tool" / "index.ts").read_text(
        encoding="utf-8"
    )
    code = re.sub(r"/\*[\s\S]*?\*/", "", source)
    code = re.sub(r"//[^\n]*", "", code)
    lines = [line.strip() for line in code.splitlines() if line.strip()]
    return any(line != "export {};" for line in lines)


def _export_handler_is_implemented() -> bool:
    """导出的**处理器**是不是还抛 `StageNotImplementedError`（`T27`）。"""
    source = (
        REPO_ROOT / "services" / "tool-worker" / "src" / "tool_worker" / "handlers.py"
    ).read_text(encoding="utf-8")
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.FunctionDef) and node.name == "handle_export":
            segment = ast.get_source_segment(source, node) or ""
            return "StageNotImplementedError" not in segment
    return False


def _code_fact_holds(task_id: str) -> bool:
    """某个功能类任务号的**代码事实**是不是成立。

    :param task_id: 任务号
    :returns: 事实成立 → `True`
    """
    facts: dict[str, bool] = {
        "T18-B3": _candidates_emit_point_part_and_sections(),
        "T20-B1": _job_files_table_exists(),
        "T21-B1": _has_production_caller_of_assemble_package(),
        "T24": _tool_layer_is_not_a_shell(),
        "T27": _export_handler_is_implemented(),
    }
    return facts[task_id]


def test_a_functional_task_cannot_be_checked_off_without_the_code_fact() -> None:
    """**功能类任务号**勾成 `[x]` → **必须**有代码事实支撑（审计 **BM5** · P3）。

    ⚠️ **反例**：把附录 B 的 `T21-B1` 勾成 `[x]` 而**不接线**
    → 台账说「已组包」、代码里**没有生产调用方** → 本用例**红**。
    """
    finished, _ = _appendix_b_marks()
    for task_id in FUNCTIONAL_TASK_IDS:
        if task_id not in finished:
            continue
        assert _code_fact_holds(task_id), (
            f"附录 B 把 {task_id} 勾成 `[x]`，但**代码事实不成立**"
            "（审计 BM5：台账的勾选必须与代码事实一致 —— 否则门禁全绿而台账说谎）"
        )


def test_the_machine_readable_unfinished_task_list_matches_the_appendix_b_marks() -> None:
    """**机器可读的「未关闭任务号清单」** ↔ 附录 B 的实际标记**必须一致**（审计 **BM5**）。

    ⚠️ **为什么要有这一份清单**：未关闭的任务号**散落在**附录 B 的正文里
    → 「还欠什么」只有人能读出来 → 机器读不出来 → 缺口会**静默**留在台账上。
    → 现在它是**一行机器可读**的登记 → 与实际标记**双向**核对。
    """
    declared = _declared_unfinished_tasks()
    _, unfinished = _appendix_b_marks()
    assert declared == unfinished, (
        "计划附录 B 顶部的「未关闭任务号（机器可读 …）」清单与附录 B 的实际标记不一致："
        f"声明 {sorted(declared)} vs 实际 {sorted(unfinished)}（审计 BM5）"
    )


# ── BT1：8 拍组「**所属组与相邻组都要重算**」（审计 **BT1 · P2**）────────────────────

#: `实施方案.md` §5.5.2 的小节标题前缀（**按标题切段** —— 不按行号 · 行号会漂）。
SCHEME_SECTION_5_5_2: str = "#### 5.5.2"


def _scheme_section_5_5_2() -> str:
    """`实施方案.md` 的 **§5.5.2** 一节原文（**按小节标题切段**）。

    ⚠️ **为什么按标题切段**：变更记录（§13）里**必然**会出现旧措辞
    （它是「改了什么」的凭据）→ 全文断言「不含旧句」**永远不成立**
    → 断言必须**只落在规格正文那一节**上。

    :returns: 该节原文
    """
    text = SCHEME_PATH.read_text(encoding="utf-8")
    start = text.index(SCHEME_SECTION_5_5_2)
    rest = text[start + len(SCHEME_SECTION_5_5_2) :]
    end = rest.find("\n#### ")
    return text[start : start + len(SCHEME_SECTION_5_5_2) + (end if end != -1 else len(rest))]


def test_the_scheme_says_the_own_group_and_the_neighbouring_group_are_both_recomputed() -> None:
    """**规格层** §5.5.2 ⑥ 必须写「**所属组与相邻组都要重算**」（审计 **BT1 · P2**）。

    ⚠️ **为什么承重**：旧措辞「下游只有这一个组受影响」与**同节 ⑤**（组跨度 =
    `[beats[beat_start], beats[beat_end + 1]]`）、**schema 的 `eight_count.end` 定义**
    （`end` = `beats[beat_end + 1]` = **下一组的 `start`**）、**本批已落地的代码**
    （`tool-web/src/editor/timeline-edit.ts` 的 `isAffectedByBeat()`）**三处相反**
    → 下一棒**照散文**实现「人工改拍点」就会**重犯 BS3**
    （落盘的包**自相矛盾且不报错**）。

    ⚠️ **反例**：把 §5.5.2 ⑥ 末句改回「下游只有这一个组受影响」→ 本用例**红**。
    """
    section = _scheme_section_5_5_2()
    assert "所属组与相邻组都要重算" in section, (
        "实施方案.md §5.5.2 ⑥ 必须写「所属组与相邻组都要重算」（审计 BT1）"
    )
    assert "下游只有这一个组受影响" not in section, (
        "实施方案.md §5.5.2 ⑥ 里不许再出现「下游只有这一个组受影响」"
        "（它与同节 ⑤ / schema 的 eight_count.end 定义 / 已落地的代码三处相反 · 审计 BT1）"
    )


def test_the_plan_no_longer_registers_a_wording_difference_with_the_scheme() -> None:
    """**计划**不许再登记「与 `实施方案.md` 的**措辞差异**」（审计 **BT1 · P2**）。

    ⚠️ **为什么**：那句话是「上游散文没同步」的**留痕** → 上游已按 `AGENTS.md` §11
    第 1 步同步 → 留痕必须**撤掉** → 否则台账继续说「两边说法不一致」
    → 下一棒**照着台账**再改一遍（或误以为还没改）。

    ⚠️ **反例**：把那句登记改回来 → 本用例**红**。
    """
    text = _plan_text()
    assert "一处措辞差异" not in text, (
        "计划里不许再登记「与 实施方案.md 的一处措辞差异」"
        "—— 上游散文已按 AGENTS.md §11 第 1 步同步（审计 BT1）"
    )
    assert "相邻组" in text, "计划里必须写明「相邻组」也要重算（审计 BT1）"
