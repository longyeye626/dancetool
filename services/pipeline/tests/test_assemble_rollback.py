"""**组包写盘失败的回滚**（审计 **BU1 · P3**）。

⚠️ **这一条守的是什么**：**原子写只保证「单个文件」原子**，不保证「多文件事务」
→ 组包时**二进制已写完**、写 `package.json` 这一步失败 → 目录里是**新一版**的 `.bin`
+ **上一版**的 `package.json` → 按 `AGENTS.md` §3.3 的**轨长校验**
（`frame_count − start_index` 必须等于 `.bin` 的实际帧数）**这条素材读不出来**
→ 一条**本来可用**的素材变成废品（**必须重跑组包**才恢复），且**失败是静默的**。

→ 现在：写盘失败 → **逐个恢复本次写过的文件** → 目录要么是**旧状态**、
要么**完全干净** → **绝不**留下「新旧混合」。

⚠️ **为什么这一条要单独成文件**：`test_assemble.py` 守的是「组出来的包对不对」，
`test_assemble_atomic.py` 守的是「**单个文件**的原子性」→ **多文件事务**这一格是空的
→ 补一个**只测故障路径**的文件。

⚠️ **本文件不依赖 MediaPipe、不联网**（用**合成关节序列**）。
"""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest
from pipeline import store as pipeline_store
from pipeline.assemble import (
    PACKAGE_FILE_NAME,
    MemberSpec,
    PackageSpec,
    assemble_package,
    rollback_assembly_report,
)
from pipeline.formation import RootSample
from pipeline.store import Workspace
from test_assemble import _beat_grid, _frame_for, _root

#: 素材 id（**格式**由 schema 的 `id` 约束）。
MATERIAL_ID: str = "demo_song__music_show__edit01"

#: 第一次组包的帧数。
FIRST_FRAMES: int = 5
#: 第二次组包的帧数（**故意不一样** → 新旧二进制**长度不同** → 混合目录一眼可辨）。
SECOND_FRAMES: int = 7


def _spec(frame_count: int) -> PackageSpec:
    """造一份**帧数可配**的组包输入（**只有一个 full 成员**）。

    :param frame_count: 帧数
    :returns: 组包输入
    """
    roots = tuple(
        RootSample(x=_root(index)[0], z=_root(index)[2], facing=0.1 * index)
        for index in range(frame_count)
    )
    frames = tuple(_frame_for(_root(index), index) for index in range(frame_count))
    member = MemberSpec(
        member_id="center",
        kind="full",
        start_index=0,
        roots=roots,
        frames=frames,
        name="成员A",
        role="center",
    )
    return PackageSpec(
        material_id=MATERIAL_ID,
        song={"title": "Demo", "version_type": "music_show"},
        source={
            "kind": "editorial",
            "url": "https://example.com/source/demo",
            "license": "permission_granted",
            "license_evidence": "license/authorization.eml",
        },
        beats_grid=_beat_grid(),
        fps=30,
        frame_count=frame_count,
        members=(member,),
        stage_rotation=0.0,
    )


def _boom_on_package(monkeypatch: pytest.MonkeyPatch) -> None:
    """让**只有** `package.json` 的替换失败（轨二进制照常替换）。

    :param monkeypatch: pytest 的 monkeypatch
    """
    real_replace = pipeline_store._replace

    def boom(source: Path, target: Path) -> None:
        """替换 `package.json` 时失败（**故障注入探针**）。

        :param source: 源文件（临时文件）
        :param target: 目标文件
        :raises OSError: 替换 `package.json` 时
        """
        if target.name == PACKAGE_FILE_NAME:
            raise OSError("替换失败（故障注入探针）")
        real_replace(source, target)

    monkeypatch.setattr(pipeline_store, "_replace", boom)


def test_a_failed_package_write_rolls_back_the_track_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """**写 `package.json` 失败 → 本次写过的 `.bin` 全部回滚**（审计 **BU1 · P3**）。

    ⚠️ **反例**：把回滚去掉（`assemble.py` 的 `except` 分支）→ 本用例**红**。

    :param tmp_path: pytest 的临时目录
    :param monkeypatch: pytest 的 monkeypatch
    """
    workspace = Workspace(root=tmp_path)
    first = assemble_package(_spec(FIRST_FRAMES), workspace=workspace)
    package_before = first.package_path.read_bytes()
    binary_before = first.track_paths[0].read_bytes()
    assert len(binary_before) == FIRST_FRAMES * 77 * 4

    _boom_on_package(monkeypatch)
    with pytest.raises(OSError):
        assemble_package(_spec(SECOND_FRAMES), workspace=workspace)

    assert first.package_path.read_bytes() == package_before, (
        "组包写盘失败后，原 package.json 必须**逐字节不变**"
    )
    assert first.track_paths[0].read_bytes() == binary_before, (
        "组包写盘失败后，本次写过的 .bin 必须**回滚成写之前的样子**"
        "（否则目录里是「新 .bin + 旧 package.json」→ 按轨长校验**读不出来** · 审计 BU1）"
    )
    # ⚠️ **新旧混合不许留下**：二进制的长度必须还是**旧版**那一份。
    assert len(first.track_paths[0].read_bytes()) == FIRST_FRAMES * 77 * 4


def test_a_failed_first_assembly_leaves_the_directory_clean(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """**第一次组包就失败 → 目录完全干净**（**不留半成品**）。

    ⚠️ **反例**：把回滚去掉 → 目录里留下**一版 `.bin`**（却没有 `package.json`）
    → 下一次组包的**陈旧清理**会把它删掉，但**在那之前**它是一条「读不出来」的素材
    → 本用例**红**。

    :param tmp_path: pytest 的临时目录
    :param monkeypatch: pytest 的 monkeypatch
    """
    workspace = Workspace(root=tmp_path)
    _boom_on_package(monkeypatch)
    with pytest.raises(OSError):
        assemble_package(_spec(FIRST_FRAMES), workspace=workspace)

    material_root = workspace.root / "materials" / MATERIAL_ID
    assert not (material_root / "motion" / "center.bin").exists(), (
        "组包失败后不许留下半成品的二进制（目录要么旧状态、要么完全干净 · 审计 BU1）"
    )
    assert not (material_root / PACKAGE_FILE_NAME).exists()


def test_a_failed_package_write_restores_the_stale_files_it_deleted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """**陈旧二进制被清理后失败 → 那些文件也要回来**（审计 **BU1 · P3**）。

    ⚠️ **为什么这一条承重**：组包会删掉「这次不产生」的 `.bin` → 失败时
    **只回滚新写的**、**不恢复被删的** → 目录**缺了文件** → 素材的包**不完整**
    → **失败是静默的**（目录看起来正常，少了一个轨）。

    :param tmp_path: pytest 的临时目录
    :param monkeypatch: pytest 的 monkeypatch
    """
    workspace = Workspace(root=tmp_path)
    first = assemble_package(_spec(FIRST_FRAMES), workspace=workspace)
    stale = first.material_dir / "motion" / "stale.bin"
    stale.write_bytes(b"stale-bytes")
    stale_before = stale.read_bytes()

    _boom_on_package(monkeypatch)
    with pytest.raises(OSError):
        assemble_package(_spec(SECOND_FRAMES), workspace=workspace)

    assert stale.is_file(), "组包失败后，被清理掉的陈旧二进制必须**恢复**（目录回到旧状态）"
    assert stale.read_bytes() == stale_before


def test_the_rollback_leaves_no_temporary_files_behind(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """**回滚不许留下临时残骸**（素材目录守卫会把残骸判成「无法判定的文件」）。

    ⚠️ **反例**：回滚时用**直接写**（不落临时目录）→ 素材目录里出现 `.tmp`
    → **整条素材判废**（导不进去 / 发不出去）→ 本用例**红**。

    :param tmp_path: pytest 的临时目录
    :param monkeypatch: pytest 的 monkeypatch
    """
    workspace = Workspace(root=tmp_path)
    first = assemble_package(_spec(FIRST_FRAMES), workspace=workspace)
    _boom_on_package(monkeypatch)
    with pytest.raises(OSError):
        assemble_package(_spec(SECOND_FRAMES), workspace=workspace)

    assert sorted(path.name for path in first.material_dir.rglob("*.tmp")) == []
    assert sorted(path.name for path in workspace.tmp_root.iterdir()) == []


def test_the_assembly_still_succeeds_when_nothing_fails(tmp_path: Path) -> None:
    """**正路径不受影响**（回滚逻辑不许把正常组包也弄坏）。

    :param tmp_path: pytest 的临时目录
    """
    workspace = Workspace(root=tmp_path)
    result = assemble_package(_spec(SECOND_FRAMES), workspace=workspace)
    assert result.package_path.is_file()
    assert result.track_paths[0].stat().st_size == SECOND_FRAMES * 77 * 4


def test_the_rollback_keeps_the_original_error_type(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """**回滚不许把异常类型换掉**（调用方按类型分流 · 例如 `AtomicWriteError` 的残留路径）。

    :param tmp_path: pytest 的临时目录
    :param monkeypatch: pytest 的 monkeypatch
    """
    workspace = Workspace(root=tmp_path)
    _boom_on_package(monkeypatch)
    with pytest.raises(OSError) as info:
        assemble_package(_spec(FIRST_FRAMES), workspace=workspace)
    assert isinstance(info.value, OSError)
    assert not isinstance(info.value, TypeError)


def test_the_assembly_records_a_content_baseline_for_every_pre_existing_file(
    tmp_path: Path,
) -> None:
    """**组包前**要把每个已有文件的**内容摘要**记下来（审计 **BY3 · P3**）。

    ⚠️ **为什么承重**：只记**文件集合**的话，回滚报告**看不出**
    「失败前就存在、但被覆盖成新内容」的文件 → 报告自认「干净」
    → worker 正文那句「已逐文件核对 = 失败前的状态」**就是假的**。

    ⚠️ **反例**：把 `pre_existing_digests` 去掉（只留 `pre_existing_files`）
    → 本用例**红**。

    :param tmp_path: pytest 的临时目录
    """
    workspace = Workspace(root=tmp_path)
    first = assemble_package(_spec(FIRST_FRAMES), workspace=workspace)
    # ⚠️ **先留住「组包前」的内容**（第二次组包会把它覆盖掉 → 事后读就是新版了）。
    package_before = first.package_path.read_bytes()

    second = assemble_package(_spec(SECOND_FRAMES), workspace=workspace)
    assert second.pre_existing_digests, "组包前目录非空 → 必须记下**内容基线**"
    baseline = dict(second.pre_existing_digests)
    assert set(baseline) == set(second.pre_existing_files), (
        "内容基线与文件集合必须**覆盖同一批路径**（否则核对会漏文件）"
    )
    # ⚠️ **摘要必须真的是那个文件的 sha256**（不是随便一个占位值）。
    expected = hashlib.sha256(package_before).hexdigest()
    assert baseline[PACKAGE_FILE_NAME] == expected, (
        "内容基线里的摘要必须等于**组包前**那个文件内容的 sha256"
    )


def test_the_rollback_report_names_the_file_whose_content_changed(
    tmp_path: Path,
) -> None:
    """**内容对不上**的文件必须被**点名**（审计 **BY3 · P3**）。

    ⚠️ **这一条模拟的是「BX3 的原病灶」**：某个文件**写进了目录、却没进回滚账本**
    → 回滚后**文件集合**与失败前**一致**（既不残留也不丢失）
    → 只比集合的话报告会自认「干净」→ **那句话是假的**。
    → 现在报告**逐文件比对内容** → **点名**那个内容变了号文件。

    ⚠️ **反例**：把 `rollback_assembly_report` 的内容比对去掉
    → `content_mismatch` 为空、`is_clean` 为真 → 本用例**红**。

    :param tmp_path: pytest 的临时目录
    """
    workspace = Workspace(root=tmp_path)
    assemble_package(_spec(FIRST_FRAMES), workspace=workspace)
    second = assemble_package(_spec(SECOND_FRAMES), workspace=workspace)

    # ⚠️ **故障注入**：把 `package.json` 移出回滚账本（= BX3 的原病灶）。
    touched_without_package = [
        (path, payload) for path, payload in second.touched if path.name != PACKAGE_FILE_NAME
    ]
    report = rollback_assembly_report(
        touched_without_package,
        tmp_dir=workspace.tmp_root,
        material_dir=second.material_dir,
        expected_files=second.pre_existing_files,
        expected_digests=second.pre_existing_digests,
    )
    assert report.content_mismatch == (PACKAGE_FILE_NAME,), (
        "内容与失败前不一致的文件必须被**点名**（审计 BY3）"
    )
    assert PACKAGE_FILE_NAME in report.leftover, (
        "内容对不上的文件也要进**残留清单**（否则报告自认干净）"
    )
    assert report.is_clean is False, "内容不一致 → 报告**不许**自认「目录 == 失败前的状态」"


def test_the_rollback_report_is_clean_when_every_file_was_restored(
    tmp_path: Path,
) -> None:
    """**负控制**：账本完整时回滚后**逐文件一致** → 报告自认干净（审计 **BY3**）。

    ⚠️ **为什么要有这一条**：不许把「永远不干净」当成修复（那是把判据**写死**了）。

    :param tmp_path: pytest 的临时目录
    """
    workspace = Workspace(root=tmp_path)
    assemble_package(_spec(FIRST_FRAMES), workspace=workspace)
    second = assemble_package(_spec(SECOND_FRAMES), workspace=workspace)

    report = rollback_assembly_report(
        second.touched,
        tmp_dir=workspace.tmp_root,
        material_dir=second.material_dir,
        expected_files=second.pre_existing_files,
        expected_digests=second.pre_existing_digests,
    )
    assert report.content_mismatch == ()
    assert report.leftover == ()
    assert report.missing == ()
    assert report.is_clean is True
