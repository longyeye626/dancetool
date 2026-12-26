"""`pipeline/store.py` 的单测（阶段 ② · T11）。

覆盖五条：**目录布局** / **jobs 与 materials 分离（源片不会出现在 materials 里）** /
**license 不在 jobs 里** / **素材 id 命名校验** / **原片处置策略**。

⚠️ 本文件**不联网、不起服务、不读时钟**（时间戳一律注入）。
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
from pipeline.store import (
    InvalidIdentifierError,
    LicensePlacementError,
    NonAsciiFilenameError,
    OriginalRetentionPolicy,
    SourceLeakError,
    StoreError,
    UnrecognizedArtifactError,
    Workspace,
    assert_license_in_materials,
    assert_license_not_in_jobs,
    assert_materials_clean,
    assert_source_not_in_materials,
    attach_license,
    dispose_original,
    find_disallowed_artifacts,
    find_video_files,
    job_dir,
    license_dir,
    license_file,
    looks_like_video,
    material_dir,
    validate_job_id,
    validate_material_id,
)

FIXED_NOW = datetime(2026, 12, 27, 8, 0, 0, tzinfo=UTC)


# ---------------------------------------------------------------- 目录布局


def test_ensure_layout_creates_three_blocks(tmp_path: Path) -> None:
    """三块布局：`jobs/` / `materials/` / `staging/` 都建出来。"""
    workspace = Workspace(tmp_path)
    workspace.ensure_layout()

    assert workspace.jobs_root.is_dir()
    assert workspace.materials_root.is_dir()
    assert workspace.staging_root.is_dir()


def test_ensure_layout_does_not_create_quarantine(tmp_path: Path) -> None:
    """默认口径（用完即删）下 **`quarantine/` 根本不存在**。"""
    workspace = Workspace(tmp_path)
    workspace.ensure_layout()

    assert not workspace.quarantine_root.exists()


def test_job_and_material_dirs_are_separate(tmp_path: Path) -> None:
    """作业目录与素材目录**互不嵌套**（作业 ≠ 素材）。"""
    workspace = Workspace(tmp_path)
    workspace.ensure_layout()
    job_path = workspace.ensure_job("job_001")
    material_path = workspace.ensure_material("song_slug__original__edit01")

    assert job_path.parent == workspace.jobs_root
    assert material_path.parent == workspace.materials_root
    assert workspace.jobs_root not in material_path.parents
    assert workspace.materials_root not in job_path.parents


def test_material_id_and_job_id_paths_are_pure_functions(tmp_path: Path) -> None:
    """路径构造是**纯函数**：同样的入参 → 同样的结果，且不创建任何目录。"""
    assert job_dir(tmp_path, "job_001") == tmp_path / "jobs" / "job_001"
    assert material_dir(tmp_path, "song_slug__original__edit01") == (
        tmp_path / "materials" / "song_slug__original__edit01"
    )
    assert not (tmp_path / "jobs").exists()


# ------------------------------------------------ jobs / materials 严格分离


def test_source_inside_materials_is_rejected(tmp_path: Path) -> None:
    """守卫：源片路径落在 `materials/` 里 → **报错**（红线 §6）。"""
    workspace = Workspace(tmp_path)
    workspace.ensure_layout()
    workspace.ensure_material("song_slug__original__edit01")
    leaked = workspace.material_file("song_slug__original__edit01", "source.mp4")
    leaked.write_bytes(b"fake")

    with pytest.raises(SourceLeakError):
        assert_source_not_in_materials(leaked, workspace.materials_root)


def test_source_inside_jobs_is_allowed(tmp_path: Path) -> None:
    """源片落在 `jobs/` 里 → **放行**（作业目录本来就是它该待的地方）。"""
    workspace = Workspace(tmp_path)
    workspace.ensure_layout()
    source = workspace.ensure_job("job_001") / "source.mp4"
    source.write_bytes(b"fake")

    assert_source_not_in_materials(source, workspace.materials_root)


def test_materials_clean_guard_detects_video(tmp_path: Path) -> None:
    """`materials/` 里出现视频 → **报错**；清掉后放行。"""
    workspace = Workspace(tmp_path)
    workspace.ensure_layout()
    material_path = workspace.ensure_material("song_slug__original__edit01")
    (material_path / "source.mp4").write_bytes(b"fake")

    assert find_video_files(workspace.materials_root) == [material_path / "source.mp4"]
    with pytest.raises(SourceLeakError):
        assert_materials_clean(workspace.materials_root)

    (material_path / "source.mp4").unlink()
    assert_materials_clean(workspace.materials_root)


def test_ingest_products_never_land_in_materials(tmp_path: Path) -> None:
    """**实测证据**：走一遍布局函数 → 产物全在 `jobs/`，`materials/` 里没有视频。"""
    workspace = Workspace(tmp_path)
    workspace.ensure_layout()
    job_path = workspace.ensure_job("job_001")
    (job_path / "source.mp4").write_bytes(b"fake")
    (job_path / "proxy.mp4").write_bytes(b"fake")
    workspace.ensure_material("song_slug__original__edit01")

    assert find_video_files(workspace.materials_root) == []
    assert_materials_clean(workspace.materials_root)
    assert find_video_files(workspace.jobs_root) != []


@pytest.mark.parametrize(
    "suffix",
    [
        ".mp4",
        ".m4v",
        ".mov",
        ".mkv",
        ".webm",
        ".avi",
        ".wmv",
        ".asf",
        ".flv",
        ".f4v",
        ".divx",
        ".xvid",
        ".3gp",
        ".3g2",
        ".ts",
        ".mpg",
        ".mpeg",
        ".mpe",
        ".m2v",
        ".mpv",
        ".qt",
        ".vob",
        ".mxf",
        ".mts",
        ".m2ts",
        ".dv",
        ".ogv",
        ".rm",
        ".rmvb",
        # 真实相机 / 采集卡的专有格式（审计 AN3 · P3 —— 判据按「是不是视频文件」补齐）
        ".insv",
        ".gpr",
        ".tod",
        ".m2t",
        ".nut",
        ".m1v",
        ".braw",
        ".r3d",
        ".ari",
        ".cr2",
        ".cr3",
        ".nef",
        ".nrw",
        ".arw",
        ".sr2",
        ".srf",
        ".raf",
        ".orf",
        ".rw2",
        ".dng",
        ".3fr",
        ".fff",
        ".pef",
        ".mjpeg",
        ".mjpg",
        ".m4p",
        ".ogm",
        ".roq",
        ".nsv",
        ".trp",
        ".ivf",
    ],
)
def test_every_video_suffix_is_detected(suffix: str, tmp_path: Path) -> None:
    """**每一个**视频后缀都要被「源片判据」命中（审计 **AM4 · P3**）。

    ⚠️ **判据列表是独立写死的**（不是从 `VIDEO_SUFFIXES` 抄来的）
    → 否则这条用例是**恒真断言**（常量改小它照样绿）。
    """
    workspace = Workspace(tmp_path)
    workspace.ensure_layout()
    material_path = workspace.ensure_material("song_slug__original__edit01")
    leaked = material_path / f"source{suffix}"
    leaked.write_bytes(b"fake")

    assert find_video_files(workspace.materials_root) == [leaked]
    with pytest.raises(SourceLeakError):
        assert_materials_clean(workspace.materials_root)


def test_non_video_files_are_not_flagged(tmp_path: Path) -> None:
    """**非视频文件**（凭证 / 元数据）→ **不**被当成源片（守卫不能变成「什么都拦」）。"""
    workspace = Workspace(tmp_path)
    workspace.ensure_layout()
    material_path = workspace.ensure_material("song_slug__original__edit01")
    (material_path / "license.pdf").write_bytes(b"fake")
    (material_path / "package.json").write_text("{}", encoding="utf-8")

    assert find_video_files(workspace.materials_root) == []
    assert_materials_clean(workspace.materials_root)


# ------------------------------------------- AN1 · P2：源片判据补**内容判据**


#: 各种视频容器的**文件头**（内容判据的样本；**独立写死**，不从实现里抄）。
CONTAINER_HEADERS: tuple[tuple[str, bytes], ...] = (
    ("mp4", b"\x00\x00\x00\x18ftypisom"),
    ("mov", b"\x00\x00\x00\x14ftypqt"),
    ("mkv", b"\x1a\x45\xdf\xa3\x01\x00\x00\x00"),
    ("avi", b"RIFF\x24\x00\x00\x00AVI LIST"),
    ("flv", b"FLV\x01\x05"),
    ("ogg", b"OggS\x00\x02"),
    ("asf", b"\x30\x26\xb2\x75\x8e\x66\xcf\x11\xa6\xd9"),
    ("mxf", b"\x06\x0e\x2b\x34\x02\x05\x01\x01"),
)


@pytest.mark.parametrize(("name", "header"), CONTAINER_HEADERS)
def test_video_is_detected_by_content_even_with_a_foreign_suffix(
    name: str, header: bytes, tmp_path: Path
) -> None:
    """**改名过的视频也认得出来**（审计 **AN1 · P2**）：按**文件头**判，不看后缀。

    ⚠️ 旧判据只认后缀白名单 → 改名后的源片**静默通过** → 原片仍留长期库。
    """
    workspace = Workspace(tmp_path)
    workspace.ensure_layout()
    material_path = workspace.ensure_material("song_slug__original__edit01")
    renamed = material_path / "raw_source.dat"
    renamed.write_bytes(header + b"\x00" * 64)

    assert looks_like_video(renamed) is True
    assert find_video_files(workspace.materials_root) == [renamed]
    with pytest.raises(SourceLeakError):
        assert_materials_clean(workspace.materials_root)


def test_motion_bin_is_not_mistaken_for_a_video(tmp_path: Path) -> None:
    """**轨迹的 .bin 不会被内容判据误伤**（f32 数据可能撞上任意字节序列）。

    ⚠️ 这是「内容判据」这条新规则的**代价**——必须**证明它不误伤**已知制品。
    """
    workspace = Workspace(tmp_path)
    workspace.ensure_layout()
    material_path = workspace.ensure_material("song_slug__original__edit01")
    motion = material_path / "motion"
    motion.mkdir()
    track = motion / "member01.bin"
    track.write_bytes(b"\x00\x00\x00\x01" + b"\x00\x00\x80\x3f" * 64)

    assert looks_like_video(track) is False
    assert find_video_files(workspace.materials_root) == []
    assert find_disallowed_artifacts(workspace.materials_root) == []
    assert_materials_clean(workspace.materials_root)


def test_unknown_file_type_in_materials_is_rejected(tmp_path: Path) -> None:
    """**无法判定的文件 → 拒绝放行**（审计 **AN1 · P2** 的兜底口径）。

    ⚠️ 「无法判定 ⇒ 拒绝」而不是「猜它大概不是源片」。
    """
    workspace = Workspace(tmp_path)
    workspace.ensure_layout()
    material_path = workspace.ensure_material("song_slug__original__edit01")
    mystery = material_path / "mystery.dat"
    mystery.write_bytes(b"\x11\x22\x33\x44" * 16)

    assert find_disallowed_artifacts(workspace.materials_root) == [mystery]
    with pytest.raises(UnrecognizedArtifactError):
        assert_materials_clean(workspace.materials_root)


def test_known_artifacts_in_materials_are_allowed(tmp_path: Path) -> None:
    """**已知制品**（package.json / 轨迹 / 封面图 / 凭证）→ **放行**。

    ⚠️ 守卫不能变成「什么都拦」——正常素材库必须能通过导入编排。
    """
    workspace = Workspace(tmp_path)
    workspace.ensure_layout()
    material_path = workspace.ensure_material("song_slug__original__edit01")
    (material_path / "package.json").write_text("{}", encoding="utf-8")
    (material_path / "motion").mkdir()
    (material_path / "motion" / "member01.bin").write_bytes(b"\x00\x00\x80\x3f" * 64)
    (material_path / "cover.jpg").write_bytes(b"\xff\xd8\xff\xe0" + b"\x00" * 32)
    license_path = workspace.ensure_license_dir("song_slug__original__edit01")
    (license_path / "authorization.pdf").write_bytes(b"%PDF-1.4")

    assert find_disallowed_artifacts(workspace.materials_root) == []
    assert find_video_files(workspace.materials_root) == []
    assert_materials_clean(workspace.materials_root)


def test_license_dir_files_are_not_judged_by_suffix(tmp_path: Path) -> None:
    """**凭证目录不受后缀判据约束**（凭证文件名只要求 ASCII；§5 规则 4）。

    ⚠️ 但那里**仍然按内容判**——凭证里躺着一个源片照样拦得住。
    """
    workspace = Workspace(tmp_path)
    workspace.ensure_layout()
    license_path = workspace.ensure_license_dir("song_slug__original__edit01")
    credential = license_path / "authorization-proof.dat"
    credential.write_bytes(b"\x11\x22\x33\x44" * 16)

    assert find_disallowed_artifacts(workspace.materials_root) == []
    assert_materials_clean(workspace.materials_root)

    leaked = license_path / "raw.mp4"
    leaked.write_bytes(b"\x00\x00\x00\x18ftypisom" + b"\x00" * 32)
    with pytest.raises(SourceLeakError):
        assert_materials_clean(workspace.materials_root)


# ------------------------------------------------------------ 授权凭证目录


def test_license_dir_lives_under_materials(tmp_path: Path) -> None:
    """授权凭证目录 = `materials/<material_id>/license/`（**不在** `jobs/`）。"""
    workspace = Workspace(tmp_path)
    workspace.ensure_layout()
    license_path = workspace.ensure_license_dir("song_slug__original__edit01")

    assert license_path == (workspace.materials_root / "song_slug__original__edit01" / "license")
    assert license_path.is_dir()
    assert license_dir(tmp_path, "song_slug__original__edit01") == license_path
    assert_license_in_materials(workspace.materials_root, "song_slug__original__edit01")
    assert_license_not_in_jobs(workspace.jobs_root)


def test_license_inside_jobs_is_rejected(tmp_path: Path) -> None:
    """守卫：`jobs/` 里出现 `license/` → **报错**（凭证必须与素材同寿命）。"""
    workspace = Workspace(tmp_path)
    workspace.ensure_layout()
    job_path = workspace.ensure_job("job_001")
    (job_path / "license").mkdir()

    with pytest.raises(LicensePlacementError):
        assert_license_not_in_jobs(workspace.jobs_root)


def test_license_dir_missing_is_rejected(tmp_path: Path) -> None:
    """素材没有授权凭证目录 → **报错**（§5 规则 4：今天不记两年后补不上）。"""
    workspace = Workspace(tmp_path)
    workspace.ensure_layout()
    workspace.ensure_material("song_slug__original__edit01")

    with pytest.raises(LicensePlacementError):
        assert_license_in_materials(workspace.materials_root, "song_slug__original__edit01")


def test_attach_license_writes_into_materials_and_calls_the_guards(tmp_path: Path) -> None:
    """**凭证落盘入口**（生产路径）：文件落在 `materials/<id>/license/`，且**守卫被调用**。

    ⚠️ 审计 **AM1 · P2**：`assert_license_in_materials` 此前**只有测试在调**
    → 「凭证必须与素材同寿命」这条红线在运行期没有牙。
    """
    workspace = Workspace(tmp_path)
    workspace.ensure_layout()

    target = attach_license(
        workspace,
        "song_slug__original__edit01",
        "license-email.pdf",
        b"fake-credential",
    )

    assert target.is_file()
    assert target.read_bytes() == b"fake-credential"
    assert target.parent == workspace.materials_root / "song_slug__original__edit01" / "license"
    assert_license_in_materials(workspace.materials_root, "song_slug__original__edit01")


def test_attach_license_refuses_jobs_placement(tmp_path: Path) -> None:
    """`jobs/` 里已经有 `license/` → **拒发**（凭证不得进用完即删的目录）。"""
    workspace = Workspace(tmp_path)
    workspace.ensure_layout()
    workspace.ensure_job("job_001")
    (workspace.ensure_job("job_001") / "license").mkdir()

    with pytest.raises(LicensePlacementError):
        attach_license(workspace, "song_slug__original__edit01", "license-email.pdf", b"fake")


# ------------------------------------------------------------ 素材 id 校验


@pytest.mark.parametrize(
    "material_id",
    [
        "song_slug__original__edit01",
        "bp_bde_born_to_die__practice__edit12",
        "a__b__edit1",
        "song__dance_break__edit123",
    ],
)
def test_valid_material_ids(material_id: str) -> None:
    """合法素材 id → 放行。"""
    assert validate_material_id(material_id) == material_id


@pytest.mark.parametrize(
    "material_id",
    [
        "song_slug__original",  # 缺末段
        "song_slug__original__edit",  # 末段缺数字
        "song_slug__original__edit01__x",  # 多了一段
        "Song_Slug__original__edit01",  # 大写
        "song slug__original__edit01",  # 空格
        "song__original__edit01/",  # 路径分隔符
        "..__original__edit01",  # 目录穿越
        "song__original__edit0001",  # 数字位数超限
    ],
)
def test_invalid_material_ids(material_id: str) -> None:
    """非法素材 id → **报错**（不是「随便拼」）。"""
    with pytest.raises(InvalidIdentifierError):
        validate_material_id(material_id)


@pytest.mark.parametrize(
    "job_id",
    ["", "..", "../evil", "job/001", "job 001", "job_001/x"],
)
def test_invalid_job_ids(job_id: str) -> None:
    """非法作业 id → **报错**（防目录穿越）。"""
    with pytest.raises(InvalidIdentifierError):
        validate_job_id(job_id)


def test_job_id_path_traversal_cannot_escape_jobs(tmp_path: Path) -> None:
    """**实测**：带 `..` 的 job_id **构造不出**越界路径。"""
    with pytest.raises(InvalidIdentifierError):
        job_dir(tmp_path, "../evil")


# ------------------------------------------ 标识符的锚点（审计 AM7 · P3）


@pytest.mark.parametrize("job_id", ["job\n", "job\r\n", "job_001\n", "job_001\r"])
def test_job_id_with_trailing_newline_is_rejected(job_id: str) -> None:
    """**尾随换行**的作业 id → **被拒**（Python 正则的 `$` 会放行它）。"""
    with pytest.raises(InvalidIdentifierError):
        validate_job_id(job_id)


@pytest.mark.parametrize(
    "material_id",
    [
        "song__type__edit01\n",
        "song__type__edit01\r\n",
        "song__type__edit01\r",
    ],
)
def test_material_id_with_trailing_newline_is_rejected(material_id: str) -> None:
    """**尾随换行**的素材 id → **被拒**（目录名可以带换行 → 人眼里「看起来一样、其实不同」）。"""
    with pytest.raises(InvalidIdentifierError):
        validate_material_id(material_id)


# ------------------------------------------------------------ 原片处置策略


def test_dispose_original_delete_policy(tmp_path: Path) -> None:
    """口径一：**用完即删** —— 文件没了，作业日志里有「谁 / 何时 / 删了哪个」。"""
    workspace = Workspace(tmp_path)
    workspace.ensure_layout()
    job_path = workspace.ensure_job("job_001")
    source = job_path / "source.mp4"
    source.write_bytes(b"fake")

    record = dispose_original(
        source,
        workspace=workspace,
        job_id="job_001",
        policy=OriginalRetentionPolicy.DELETE,
        actor="tool",
        now=FIXED_NOW,
    )

    assert not source.exists()
    assert record.result == "deleted"
    assert record.quarantined_to is None
    assert not workspace.quarantine_root.exists()

    log_path = job_path / "job_logs.jsonl"
    entries = [json.loads(line) for line in log_path.read_text(encoding="utf-8").splitlines()]
    # ⚠️ **两条**（审计 AM3）：**先落盘「意图」再删**，删完再补一条「结果」
    #   → 「日志写不进去 ⇒ 原片不删」这条不变式才成立。
    assert len(entries) == 2
    assert entries[0]["action"] == "delete_original"
    assert entries[0]["result"] == "pending"
    assert entries[0]["actor"] == "tool"
    assert entries[0]["timestamp"] == FIXED_NOW.isoformat(timespec="seconds")
    assert entries[0]["source_path"].endswith("source.mp4")
    assert entries[1]["action"] == "delete_original"
    assert entries[1]["result"] == "deleted"
    assert entries[1]["source_path"].endswith("source.mp4")


def test_dispose_original_quarantine_policy(tmp_path: Path) -> None:
    """口径二：**隔离存储 + 访问日志** —— 原片移到 `quarantine/`，并留访问日志。"""
    workspace = Workspace(tmp_path)
    workspace.ensure_layout()
    job_path = workspace.ensure_job("job_001")
    source = job_path / "source.mp4"
    source.write_bytes(b"fake")

    record = dispose_original(
        source,
        workspace=workspace,
        job_id="job_001",
        policy=OriginalRetentionPolicy.QUARANTINE,
        actor="tool",
        now=FIXED_NOW,
    )

    assert not source.exists()
    assert record.result == "quarantined"
    assert record.quarantined_to is not None
    quarantined = Path(record.quarantined_to)
    assert quarantined == workspace.quarantine_root / "job_001" / "source.mp4"
    assert quarantined.is_file()

    access_log = workspace.quarantine_root / "job_001" / "access.log"
    assert access_log.is_file()
    assert "quarantine" in access_log.read_text(encoding="utf-8")


def test_dispose_original_failure_raises(tmp_path: Path) -> None:
    """删不掉（文件不存在）→ **明确抛错**，不静默吞异常。"""
    workspace = Workspace(tmp_path)
    workspace.ensure_layout()
    workspace.ensure_job("job_001")

    with pytest.raises(StoreError):
        dispose_original(
            workspace.job_file("job_001", "source.mp4"),
            workspace=workspace,
            job_id="job_001",
            policy=OriginalRetentionPolicy.DELETE,
            now=FIXED_NOW,
        )


def test_dispose_original_keeps_source_when_log_write_fails(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """**日志写盘失败 → 原片必须还在**（审计 **AM3 · P2**）。

    ⚠️ 旧顺序是「**先删 → 再写日志**」→ 日志写失败时**原片已删且没有任何留痕**
    （与本模块自己登记的「删除日志必须**先落盘再删**」正好相反）。
    → 现在：**意图记录写不进去 ⇒ 一律不删**（抛错，原片可重试）。
    """
    import pipeline.store as store_module

    workspace = Workspace(tmp_path)
    workspace.ensure_layout()
    job_path = workspace.ensure_job("job_001")
    source = job_path / "source.mp4"
    source.write_bytes(b"fake")

    def failing_append(path: Path, entry: dict[str, object]) -> None:
        raise OSError("磁盘满了")

    monkeypatch.setattr(store_module, "_append_jsonl", failing_append)

    with pytest.raises(StoreError) as excinfo:
        dispose_original(
            source,
            workspace=workspace,
            job_id="job_001",
            policy=OriginalRetentionPolicy.DELETE,
            now=FIXED_NOW,
        )

    # ⚠️ **异常类型必须与 docstring 一致**（审计 AN2 · P3）：docstring 写的是
    #   「:raises StoreError: 处置失败时」→ 此前抛的是**裸 OSError** → 调用方按文档捕不到。
    #   原始异常挂在 __cause__ 上（**信息不丢**）。
    assert isinstance(excinfo.value.__cause__, OSError)

    # ⚠️ **原片仍在**（这是本条的全部意义）
    assert source.is_file()
    assert source.read_bytes() == b"fake"
    assert not (job_path / "job_logs.jsonl").exists()


def test_dispose_original_quarantine_log_failure_raises_store_error(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """**隔离口径**的日志写不进去 → 同样抛 **StoreError**（审计 **AN2 · P3**）。

    ⚠️ 两个口径的**异常类型必须一致** —— 否则调用方按文档捕 `StoreError`
    却在隔离路径上漏掉（异常类型随口径而变 = 又一个几层各说各话）。
    """
    import pipeline.store as store_module

    workspace = Workspace(tmp_path)
    workspace.ensure_layout()
    job_path = workspace.ensure_job("job_001")
    source = job_path / "source.mp4"
    source.write_bytes(b"fake")

    def failing_append(path: Path, entry: dict[str, object]) -> None:
        raise OSError("磁盘满了")

    monkeypatch.setattr(store_module, "_append_jsonl", failing_append)

    with pytest.raises(StoreError) as excinfo:
        dispose_original(
            source,
            workspace=workspace,
            job_id="job_001",
            policy=OriginalRetentionPolicy.QUARANTINE,
            now=FIXED_NOW,
        )

    assert isinstance(excinfo.value.__cause__, OSError)


def test_dispose_original_logs_incomplete_deletion(tmp_path: Path) -> None:
    """**删不掉** → 「意图」+「**删除未完成**」两条都落盘（原片仍在，可追溯）。

    ⚠️ 审计 AM3 的另一半：「日志已写、删除失败」**不是**无痕 —— 日志已经落了 →
    必须**写清「删除未完成」**，否则读日志的人会以为已经删掉了。
    """
    workspace = Workspace(tmp_path)
    workspace.ensure_layout()
    job_path = workspace.ensure_job("job_001")

    with pytest.raises(StoreError):
        dispose_original(
            workspace.job_file("job_001", "source.mp4"),
            workspace=workspace,
            job_id="job_001",
            policy=OriginalRetentionPolicy.DELETE,
            now=FIXED_NOW,
        )

    entries = [
        json.loads(line)
        for line in (job_path / "job_logs.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    assert len(entries) == 2
    assert entries[0]["result"] == "pending"
    assert entries[1]["result"] == "failed"
    assert "删除未完成" in entries[1]["note"]


def test_dispose_original_never_writes_into_materials(tmp_path: Path) -> None:
    """**实测证据**：两种处置口径下，`materials/` 里都没有视频文件。"""
    workspace = Workspace(tmp_path)
    workspace.ensure_layout()
    workspace.ensure_material("song_slug__original__edit01")

    for index, policy in enumerate(OriginalRetentionPolicy):
        job_path = workspace.ensure_job(f"job_00{index}")
        source = job_path / "source.mp4"
        source.write_bytes(b"fake")
        dispose_original(
            source,
            workspace=workspace,
            job_id=f"job_00{index}",
            policy=policy,
            now=FIXED_NOW,
        )

    assert find_video_files(workspace.materials_root) == []
    assert_materials_clean(workspace.materials_root)


# ------------------------------------------ 授权凭证的文件名（审计 AM11）


@pytest.mark.parametrize(
    "filename",
    [
        "授权邮件.pdf",
        "授权凭证.pdf",
        "email ä.pdf",
        "email .pdf",
        "email\u00a0.pdf",
        "with space.pdf",
        "a/b.pdf",
        "a\\b.pdf",
        "",
    ],
)
def test_license_filename_must_be_ascii_single_segment(filename: str) -> None:
    """凭证文件名**必须**是可打印 ASCII 的单段名（`AGENTS.md` §5 规则 4 + 审计 AM11）。"""
    with pytest.raises((NonAsciiFilenameError, InvalidIdentifierError)):
        license_file(Path("/tmp/workspace"), "song_slug__original__edit01", filename)


def test_license_file_accepts_ascii_names(tmp_path: Path) -> None:
    """ASCII 文件名 → **放行**，且落在 `materials/<id>/license/` 下。"""
    target = license_file(tmp_path, "song_slug__original__edit01", "license-email-2026-12-27.pdf")

    assert target == (
        tmp_path
        / "materials"
        / "song_slug__original__edit01"
        / "license"
        / "license-email-2026-12-27.pdf"
    )


def test_attach_license_refuses_non_ascii_filename(tmp_path: Path) -> None:
    """凭证落盘入口**同样**强制 ASCII（不是「只有纯函数校验」）。"""
    workspace = Workspace(tmp_path)
    workspace.ensure_layout()

    with pytest.raises(NonAsciiFilenameError):
        attach_license(workspace, "song_slug__original__edit01", "授权邮件.pdf", b"fake")

    assert not list(workspace.materials_root.rglob("*.pdf"))
