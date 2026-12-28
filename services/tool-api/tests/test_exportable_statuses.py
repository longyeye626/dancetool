"""**「允许导出」的素材状态**（审计 **BI5** · P3 —— 界面不许与后端各说各话）。

⚠️ **病灶**：后端 `EXPORTABLE_MATERIAL_STATUSES = ("reviewed", "exported")`
**允许**给 `exported` 的素材再建导出作业 → 前端的「导出」按钮却**只在 `reviewed` 时可点**
→ **界面比后端严** → 「两处各说各话」（**方向是前端更严** → 不产出错误数据 → P3）。

⚠️ **本文件守三件事**：

① **端点给的是后端那份取值机**（前端**从它取** → 不再自带一份）；
② **前端组件不许自带状态清单**（**源码级**守门）；
③ **`exported` 状态真的可导出**（后端这一侧本来就许 → 前端不许会把它挡掉）。
"""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient
from helpers import REPO_ROOT
from tool_api.stages import EXPORTABLE_MATERIAL_STATUSES

#: 素材库组件的源文件（**前端不许自带状态清单**）。
MATERIAL_LIBRARY_SOURCE: Path = REPO_ROOT / "tool-web" / "src" / "app" / "MaterialLibrary.tsx"


def test_the_exportable_statuses_endpoint_returns_the_backend_value_machine(
    client: TestClient,
) -> None:
    """**端点返回的 = 后端那份取值机**（唯一真相源 · 审计 **BI5** · P3）。

    ⚠️ **反例**：在端点里**另写一份**状态清单 → 与仓储层**漂移** → 本用例**红**。
    """
    response = client.get("/api/material-exportable-statuses")
    assert response.status_code == 200, response.text
    assert response.json() == list(EXPORTABLE_MATERIAL_STATUSES), (
        "端点必须返回后端那份取值机（审计 BI5：两处各说各话）"
    )


def test_the_exported_state_is_exportable(client: TestClient) -> None:
    """**`exported` 状态可导出**（审计 **BI5** 抓到的那个具体差异）。

    ⚠️ **反例**：把 `EXPORTABLE_MATERIAL_STATUSES` 收窄成 `("reviewed",)`
    → 本用例**红**。
    """
    response = client.get("/api/material-exportable-statuses")
    assert response.status_code == 200, response.text
    assert "exported" in response.json(), (
        "「已导出」的素材**后端许导出** → 前端不许点会把它挡掉（审计 BI5）"
    )


def test_the_material_library_does_not_hardcode_the_exportable_statuses() -> None:
    """**前端组件不许自带一份状态清单**（审计 **BI5** · P3）。

    ⚠️ **为什么是源码级**：前端**组件**在本仓**没有单测**（无 jsdom → 不许新增依赖）
    → 「按钮的可用条件来自哪」只能**在源码上守**。

    ⚠️ **反例**：把按钮的条件改回 `material.status !== 'reviewed'`
    → 组件里**又出现**状态字面量 → 本用例**红**。
    """
    source = MATERIAL_LIBRARY_SOURCE.read_text(encoding="utf-8")
    for status in ("reviewed", "exported"):
        for quote in ("'", '"'):
            literal = f"{quote}{status}{quote}"
            assert literal not in source, (
                f"素材库组件不许自带状态字面量 {literal}（审计 BI5：状态集合只有后端那一份）"
            )
    assert "exportableStatuses" in source, (
        "素材库组件必须**从后端给的集合**取可导出状态（审计 BI5）"
    )
