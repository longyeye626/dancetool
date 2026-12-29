"""**组包写盘的原子性**守卫（审计 **BT3 · P3**）。

⚠️ **这一条守的是什么**：组包（`pipeline.assemble`）此前用 `path.write_bytes()`
**直接写** → **直接写会截断原文件** → 组包写到一半失败（磁盘满 / 权限 / 进程被杀）
→ 已存在的 `package.json` 被**截断** → 该素材包**解析全废**
（且原片按 `AGENTS.md` §5 规则 6「用完即删」→ **可能不可恢复**）。

→ 现在：临时文件 → `fsync` → `os.replace`（**原子**）→ 写盘失败时
**原文件逐字节不变**；且**临时文件落在专用临时目录**（**不在素材目录内** · 审计 **BT2**）。

⚠️ **为什么这一条要单独成文件**：`test_assemble.py` 守的是「组出来的包对不对」
（契约 / 布局 / 走位口径）→ **写盘过程**没有守 → 「过程原子」这一格是空的
→ 补一个**只测故障路径**的文件（正路径已经由 `test_assemble.py` 覆盖）。
"""

from __future__ import annotations

from pathlib import Path

import pytest
from pipeline import store as pipeline_store
from pipeline.assemble import PACKAGE_FILE_NAME, assemble_package
from pipeline.store import Workspace
from test_assemble import _spec


def test_a_failed_package_write_leaves_the_previous_package_byte_identical(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """**替换失败** → 原 `package.json` **逐字节不变**（原子写 · 审计 **BT3**）。

    ⚠️ **为什么这条承重**：`os.replace` 之前，组包是**直接写** → 失败即**截断**
    → 素材包**解析全废且不可恢复**（原片已按「用完即删」处置）。
    → 现在：失败 → 原文件**一个字节都不动**。

    ⚠️ **反例**：把 `_write_bytes` 退回 `path.write_bytes(payload)` → 本用例**红**。
    """
    workspace = Workspace(root=tmp_path)
    first = assemble_package(_spec(), workspace=workspace)
    before = first.package_path.read_bytes()

    real_replace = pipeline_store._replace
    captured: list[Path] = []

    def boom(source: Path, target: Path) -> None:
        """只让 `package.json` 的替换失败（轨二进制照常替换）。

        :param source: 源文件（临时文件）
        :param target: 目标文件
        :raises OSError: 替换 `package.json` 时
        """
        captured.append(source.resolve())
        if target.name == PACKAGE_FILE_NAME:
            raise OSError("替换失败（故障注入探针）")
        real_replace(source, target)

    monkeypatch.setattr(pipeline_store, "_replace", boom)
    with pytest.raises(OSError):
        assemble_package(_spec(), workspace=workspace)

    assert first.package_path.read_bytes() == before, (
        "组包写盘失败后，原 package.json 必须**逐字节不变**（审计 BT3）"
    )


def test_the_temporary_files_of_the_package_write_live_outside_the_material_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """**临时文件不在素材目录内**（审计 **BT2 · P3** · 组包这条路径）。

    ⚠️ **为什么承重**：素材目录有守卫（`find_disallowed_artifacts`）→ 目录里出现
    **认不出的**文件（`package.json.XXXX.tmp`）→ **整条素材被判废**
    （导不进去 / 发不出去）→ 一条素材白做。
    → 临时文件必须落**专用临时目录** `workspace/.tmp/`。

    ⚠️ **反例**：把 `_write_bytes` 的 `tmp_dir` 改成素材目录 → 本用例**红**。
    """
    workspace = Workspace(root=tmp_path)
    real_replace = pipeline_store._replace
    captured: list[Path] = []

    def boom(source: Path, target: Path) -> None:
        """记录临时文件落点，然后照常替换。

        :param source: 源文件（临时文件）
        :param target: 目标文件
        """
        captured.append(source.resolve())
        real_replace(source, target)

    monkeypatch.setattr(pipeline_store, "_replace", boom)
    result = assemble_package(_spec(), workspace=workspace)

    assert captured, "没有抓到任何临时文件 → 探针没打对位置"
    material_dir = result.material_dir.resolve()
    temporary_root = (tmp_path / pipeline_store.TMP_DIR_NAME).resolve()
    for temporary in captured:
        assert material_dir not in temporary.parents, (
            f"临时文件落在素材目录内：{temporary}"
            "（审计 BT2：素材目录守卫会把它判成「无法判定的文件」→ 整条素材判废）"
        )
        assert temporary.parent == temporary_root, (
            f"临时文件落在 {temporary.parent}，不在专用临时目录 {temporary_root} 内（审计 BT2）"
        )
    # ⚠️ **素材目录里不许留下任何临时残骸**。
    assert sorted(path.name for path in result.material_dir.rglob("*.tmp")) == []
