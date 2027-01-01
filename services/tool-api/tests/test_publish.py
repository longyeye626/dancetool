"""**发布（`T28`）的守门用例**。

⚠️ **判据分型**（本文件里的每一条都属于哪一种，写在用例里）：

* **拒绝型**：必检项不过 → **拒绝发布**（**给出是哪一条**）→ 10 条**逐条**有用例；
* **许可型**：发布之后**必须**成立的事实（产物齐备 / 状态位 / 清单干净）；
* **公式型**：manifest 的形状（**只含相对 key** · `cdn_base_url` 为空）。

⚠️ **为什么不依赖浏览器**：第 ⑩ 条的**视觉回归**在单测里**注入**一个替身
→ 单测只考**判据与接线**；真跑（真浏览器 + 真 ffmpeg）由仓内既有门禁 ① 负责
（`scripts/check.mjs` 的 \`stepVisualRegression\`）。
"""

from __future__ import annotations

import base64
import json
import sqlite3
from pathlib import Path
from typing import Any, Mapping

import pytest
from pipeline.store import Workspace
from tool_api import db, repository
from tool_api.publish import (
    CDN_BASE_URL_FIELD,
    MANIFEST_FILE_NAME,
    PUBLISH_CHECKS,
    PublishBundleFile,
    PublishCheckFailure,
    PublishContext,
    PublishError,
    PublishManifest,
    PublishRejectedError,
    PublishTargetNotImplementedError,
    build_manifest,
    collect_bundle,
    publish_material,
    run_publish_checks,
)
from tool_api.stages import MaterialStatusTransitionError

#: 素材 id（`AGENTS.md` §6 的命名格式）。
MATERIAL_ID = "sample_song__fancam__edit01"

#: 固定时刻（**时间由调用方注入** · 业务层不读系统时间）。
NOW = "2026-12-27T12:00:00+00:00"


def _package(**source_overrides: Any) -> dict[str, Any]:
    """一份**合法**的包（**审核字段齐全** · 缺一个就能打掉某条必检项）。

    :param source_overrides: `source` 块的覆盖（**传 `None` = 删掉那个字段**）
    :returns: 包对象
    """
    source: dict[str, Any] = {
        "kind": "editorial",
        "url": "https://example.com/materials/sample",
        "license": "owned",
        "license_evidence": "license/authorization.eml",
        "reviewer": "tester",
        "reviewed_at": "2026-12-27",
        "captured_at": "2026-12-26",
    }
    for key, value in source_overrides.items():
        if value is None:
            source.pop(key, None)
        else:
            source[key] = value
    return {
        "schema_version": 1,
        "id": MATERIAL_ID,
        "song": {"title": "Sample Song", "version_type": "music_show"},
        "source": source,
        "beats": {
            "bpm": 120,
            "offset": 0,
            "beats": [0, 0.5],
            "downbeats": [0],
            "eight_counts": [],
        },
        "choreo": {
            "fps": 30,
            "frame_count": 2,
            "tracks": [
                {
                    "member_id": "solo",
                    "kind": "root",
                    "root_format": "bin_root_f32_v1",
                    "root_layout": "xz_facing",
                    "data": "motion/solo.bin",
                    "start_index": 0,
                }
            ],
        },
    }


def _seed(
    tmp_path: Path,
    *,
    package: Mapping[str, Any] | None = None,
    status: str = "exported",
) -> tuple[Workspace, Path, sqlite3.Connection]:
    """造一个**发布前**的工作区（库 + 包 + 运动数据 + 四件导出产物）。

    :param tmp_path: 临时目录
    :param package: 包内容（**缺省 = 合法的那份**）
    :param status: 素材的状态位（**缺省 = `exported`** · 发布前的最后一格）
    :returns: （工作区 · 库路径 · 连接）
    """
    root = tmp_path / "workspace"
    workspace = Workspace(root=root)
    workspace.ensure_layout()
    db_path = root / "tool.db"
    db.init_db(db_path)
    conn = db.connect(db_path)
    repository.register_material(
        conn,
        workspace=workspace,
        material_id=MATERIAL_ID,
        song="sample_song",
        version_type="fancam",
        source_url="https://example.com/sample-source",
        license="owned",
        license_evidence_filename="authorization.eml",
        license_evidence_base64=base64.b64encode(b"Authorization").decode("ascii"),
        reviewer="tester",
        reviewed_at="2026-12-27T11:00:00+00:00",
        source_captured_at="2026-12-27T10:00:00+00:00",
        now=NOW,
        content_kind="ugc",
    )
    chain = {"draft": (), "reviewed": ("reviewed",), "exported": ("reviewed", "exported")}
    for step in chain[status]:
        repository.set_material_status(conn, MATERIAL_ID, step, NOW, workspace=workspace)
    material_dir = workspace.materials_root / MATERIAL_ID
    (material_dir / "motion").mkdir(parents=True, exist_ok=True)
    (material_dir / "motion" / "solo.bin").write_bytes(b"\x00\x00\x00\x00" * 4)
    payload = dict(package) if package is not None else _package()
    (material_dir / "package.json").write_text(
        json.dumps(payload, ensure_ascii=False), encoding="utf-8"
    )
    staging = workspace.staging_root / MATERIAL_ID
    staging.mkdir(parents=True, exist_ok=True)
    (staging / "landscape.mp4").write_bytes(b"fake-landscape-video")
    (staging / "portrait.mp4").write_bytes(b"fake-portrait-video")
    (staging / "formation.png").write_bytes(b"fake-formation-png")
    (staging / "cover.jpg").write_bytes(b"fake-cover-jpeg")
    return workspace, db_path, conn


def _ok_visual() -> tuple[bool, str]:
    """视觉回归的**替身**（**通过**）—— 单测不依赖浏览器。

    :returns: （通过 · 输出）
    """
    return True, ""


def _context(
    workspace: Workspace,
    *,
    package: Mapping[str, Any] | None = None,
    bundle: tuple[PublishBundleFile, ...] | None = None,
    material: Mapping[str, Any] | None = None,
    visual: Any = None,
) -> PublishContext:
    """造一个**发布上下文**（每条判据都能单独测）。

    :param workspace: 工作区
    :param package: 包内容
    :param bundle: 发布物清单
    :param material: 素材行
    :param visual: 视觉回归的跑法
    :returns: 发布上下文
    """
    payload = dict(package) if package is not None else _package()
    files = bundle if bundle is not None else collect_bundle(workspace, MATERIAL_ID)
    manifest = build_manifest(material_id=MATERIAL_ID, package=payload, files=files)
    return PublishContext(
        workspace=workspace,
        material_id=MATERIAL_ID,
        material=material if material is not None else {},
        package=payload,
        bundle=files,
        manifest=manifest,
        visual_regression=visual if visual is not None else _ok_visual,
    )


def _failed_ids(failures: tuple[PublishCheckFailure, ...]) -> list[str]:
    """没过的必检项编号。

    :param failures: 没过的那些必检项
    :returns: 编号列表
    """
    return [failure.check_id for failure in failures]


# -------------------------------------------------- 10 条必检项（逐条 · 拒绝型）


def test_check_1_refuses_an_unknown_license(tmp_path: Path) -> None:
    """**① `source.license != "unknown"`** —— **拒绝型**。

    ⚠️ **反例**：把「`unknown` 也放行」这条判据去掉 → 本用例**红**。
    """
    workspace, _db_path, _conn = _seed(tmp_path)
    context = _context(workspace, package=_package(license="unknown"))
    failures = run_publish_checks(context)
    assert "1" in _failed_ids(failures), failures


def test_check_2_refuses_a_missing_license_evidence(tmp_path: Path) -> None:
    """**② `source.license_evidence` 非空** —— **拒绝型**。

    ⚠️ **反例**：把「凭证位置必须可追溯」这条判据去掉 → 本用例**红**。
    """
    workspace, _db_path, _conn = _seed(tmp_path)
    context = _context(workspace, package=_package(license_evidence=None))
    failures = run_publish_checks(context)
    assert "2" in _failed_ids(failures), failures


def test_check_3_refuses_a_missing_reviewer(tmp_path: Path) -> None:
    """**③ `source.reviewer` 非空** —— **拒绝型**。

    ⚠️ **反例**：把「审核人必须登记」这条判据去掉 → 本用例**红**。
    """
    workspace, _db_path, _conn = _seed(tmp_path)
    context = _context(workspace, package=_package(reviewer=None))
    failures = run_publish_checks(context)
    assert "3" in _failed_ids(failures), failures


def test_check_4_refuses_an_impossible_review_date(tmp_path: Path) -> None:
    """**④ `source.reviewed_at` 非空且合法日期** —— **拒绝型**。

    ⚠️ **反例**：把「日期要**真的存在**」这条判据去掉（只查形状）
    → `2026-13-45` 会被放行 → 本用例**红**。
    """
    workspace, _db_path, _conn = _seed(tmp_path)
    context = _context(workspace, package=_package(reviewed_at="2026-13-45"))
    failures = run_publish_checks(context)
    assert "4" in _failed_ids(failures), failures


def test_check_5_refuses_a_missing_source_url(tmp_path: Path) -> None:
    """**⑤ `source.url` 非空** —— **拒绝型**。

    ⚠️ **反例**：把「来源 URL 必须登记」这条判据去掉 → 本用例**红**。
    """
    workspace, _db_path, _conn = _seed(tmp_path)
    context = _context(workspace, package=_package(url=None))
    failures = run_publish_checks(context)
    assert "5" in _failed_ids(failures), failures


def test_check_6_refuses_a_missing_capture_date(tmp_path: Path) -> None:
    """**⑥ `source.captured_at` 非空** —— **拒绝型**。

    ⚠️ **反例**：把「获取日期必须登记」这条判据去掉 → 本用例**红**。
    """
    workspace, _db_path, _conn = _seed(tmp_path)
    context = _context(workspace, package=_package(captured_at=None))
    failures = run_publish_checks(context)
    assert "6" in _failed_ids(failures), failures


def test_check_7_refuses_an_unexpected_video_in_the_upload_list(tmp_path: Path) -> None:
    """**⑦ 包内无音频 / 无原片** —— **拒绝型**（上传清单里混进了别的视频）。

    ⚠️ **反例**：把「上传清单里的视频只许那两段」这条判据去掉 → 本用例**红**。
    """
    workspace, _db_path, _conn = _seed(tmp_path)
    bundle = collect_bundle(workspace, MATERIAL_ID)
    intruder = PublishBundleFile(
        key="original.mp4",
        path=workspace.materials_root / MATERIAL_ID / "original.mp4",
        size=1,
        sha256="0" * 64,
    )
    context = _context(workspace, bundle=bundle + (intruder,))
    failures = run_publish_checks(context)
    assert "7" in _failed_ids(failures), failures


def test_check_7_refuses_a_leftover_in_the_export_staging_directory(tmp_path: Path) -> None:
    """**⑦ 暂存目录只许那四件** —— **拒绝型**（残留的源片不许混进来）。

    ⚠️ **反例**：把「暂存目录里的残留」这条判据去掉
    → 一个残留的 `original.mp4` 静默留在暂存目录里 → 本用例**红**。
    """
    workspace, _db_path, _conn = _seed(tmp_path)
    (workspace.staging_root / MATERIAL_ID / "original.mp4").write_bytes(b"raw-source-footage")
    context = _context(workspace)
    failures = run_publish_checks(context)
    assert "7" in _failed_ids(failures), failures


def test_check_7_refuses_a_video_with_an_audio_track(tmp_path: Path) -> None:
    """**⑦ 发布的视频不许有音轨**（R7）—— **拒绝型**。

    ⚠️ **反例**：把「音轨判据」去掉 → 一个**带声音**的视频能被发布 → 本用例**红**。
    """
    workspace, _db_path, _conn = _seed(tmp_path)
    (workspace.staging_root / MATERIAL_ID / "landscape.mp4").write_bytes(
        b"\x00\x00\x00\x18ftypisom" + b"handler-soun-audio-track"
    )
    context = _context(workspace)
    failures = run_publish_checks(context)
    assert "7" in _failed_ids(failures), failures


def test_check_8_refuses_the_license_directory_in_the_upload_list(tmp_path: Path) -> None:
    """**⑧ `license/` 目录不在上传清单里** —— **拒绝型**。

    ⚠️ **反例**：把「凭证不进上传清单」这条判据去掉
    → 授权凭证（含个人信息）被公开 → 本用例**红**。
    """
    workspace, _db_path, _conn = _seed(tmp_path)
    bundle = collect_bundle(workspace, MATERIAL_ID)
    credential = PublishBundleFile(
        key="license/authorization.eml",
        path=workspace.materials_root / MATERIAL_ID / "license" / "authorization.eml",
        size=1,
        sha256="0" * 64,
    )
    context = _context(workspace, bundle=bundle + (credential,))
    failures = run_publish_checks(context)
    assert "8" in _failed_ids(failures), failures


def test_check_9_refuses_a_manifest_with_an_absolute_key(tmp_path: Path) -> None:
    """**⑨ manifest 只含相对 key** —— **拒绝型**。

    ⚠️ **反例**：把「key 必须是相对路径」这条判据去掉
    → manifest 里出现本地绝对路径 → 本用例**红**。
    """
    workspace, _db_path, _conn = _seed(tmp_path)
    bundle = collect_bundle(workspace, MATERIAL_ID)
    absolute = PublishBundleFile(
        key=str(workspace.materials_root / MATERIAL_ID / "package.json"),
        path=workspace.materials_root / MATERIAL_ID / "package.json",
        size=1,
        sha256="0" * 64,
    )
    context = _context(workspace, bundle=bundle + (absolute,))
    failures = run_publish_checks(context)
    assert "9" in _failed_ids(failures), failures


def test_check_10_refuses_a_package_that_breaks_the_schema(tmp_path: Path) -> None:
    """**⑩ `package.json` 校验通过** —— **拒绝型**。

    ⚠️ **反例**：把 schema 校验去掉 → 一个**不合契约**的包能被发布 → 本用例**红**。
    """
    workspace, _db_path, _conn = _seed(tmp_path)
    broken = _package()
    broken["choreo"]["fps"] = 29.97  # ⚠️ **非整数**（schema 要求 integer）
    context = _context(workspace, package=broken)
    failures = run_publish_checks(context)
    assert "10" in _failed_ids(failures), failures


def test_check_10_refuses_a_failing_visual_regression(tmp_path: Path) -> None:
    """**⑩ 四个 fixture 的视觉回归通过** —— **拒绝型**。

    ⚠️ **反例**：把「视觉回归的结果」这条判据去掉 → 画面变了也能发布 → 本用例**红**。
    """
    workspace, _db_path, _conn = _seed(tmp_path)
    context = _context(workspace, visual=lambda: (False, "RESULT: FAIL"))
    failures = run_publish_checks(context)
    assert "10" in _failed_ids(failures), failures


def test_every_one_of_the_ten_checks_has_a_guard_case() -> None:
    """**10 条必检项逐条都有守卫用例**（**不许**少一条）。

    ⚠️ **反例**：删掉 `PUBLISH_CHECKS` 里的某一条 → 本用例**红**。
    """
    assert [check.check_id for check in PUBLISH_CHECKS] == [str(n) for n in range(1, 11)]
    source = Path(__file__).read_text(encoding="utf-8")
    for check in PUBLISH_CHECKS:
        assert f"test_check_{check.check_id}_" in source, f"第 {check.check_id} 条没有守卫用例"


# -------------------------------------------------- 流程级（拒绝型 / 许可型）


def test_the_publish_flow_refuses_a_material_without_a_reviewer(tmp_path: Path) -> None:
    """**流程级**：包里的审核字段缺了 → **拒绝发布**（**给出是哪一条**）。

    ⚠️ **反例**：把「必检项不过就抛错」这一步去掉 → **照发不误** → 本用例**红**。
    """
    workspace, _db_path, conn = _seed(tmp_path)
    material_dir = workspace.materials_root / MATERIAL_ID
    (material_dir / "package.json").write_text(
        json.dumps(_package(reviewer=None), ensure_ascii=False), encoding="utf-8"
    )
    with pytest.raises(PublishRejectedError) as raised:
        publish_material(
            conn,
            workspace,
            MATERIAL_ID,
            target="dry-run",
            now=NOW,
            visual_regression=_ok_visual,
        )
    assert "3" in _failed_ids(raised.value.failures)
    assert "reviewer" in str(raised.value)


def test_a_refused_publish_leaves_the_workspace_untouched(tmp_path: Path) -> None:
    """**必检项不过 → 一个字节都不动**（**许可型**）。

    ⚠️ **反例**：把「先查后动」的顺序反过来（先搬再查）→ 目录被改了 → 本用例**红**。
    """
    workspace, _db_path, conn = _seed(tmp_path)
    material_dir = workspace.materials_root / MATERIAL_ID
    (material_dir / "package.json").write_text(
        json.dumps(_package(license="unknown"), ensure_ascii=False), encoding="utf-8"
    )
    before = sorted(path.name for path in material_dir.iterdir())
    with pytest.raises(PublishRejectedError):
        publish_material(
            conn,
            workspace,
            MATERIAL_ID,
            target="local",
            now=NOW,
            visual_regression=_ok_visual,
        )
    assert sorted(path.name for path in material_dir.iterdir()) == before
    assert repository.get_material(conn, MATERIAL_ID)["status"] == "exported"


def test_the_dry_run_prints_the_manifest_without_touching_anything(tmp_path: Path) -> None:
    """**`--dry-run`（默认）**：只算清单，**不搬产物、不改状态位**（**许可型**）。

    ⚠️ **反例**：把「dry-run 不落盘」这一步去掉 → 默认模式就改了工作区 → 本用例**红**。
    """
    workspace, _db_path, conn = _seed(tmp_path)
    result = publish_material(
        conn,
        workspace,
        MATERIAL_ID,
        target="dry-run",
        now=NOW,
        visual_regression=_ok_visual,
    )
    assert result.manifest_path is None
    assert result.status_before == "exported"
    assert result.status_after == "exported"
    material_dir = workspace.materials_root / MATERIAL_ID
    assert not (material_dir / "landscape.mp4").exists()
    assert repository.get_material(conn, MATERIAL_ID)["status"] == "exported"


def test_the_manifest_only_carries_relative_keys_and_an_empty_cdn_base_url(tmp_path: Path) -> None:
    """**manifest 只含相对 key + 元信息 · `cdn_base_url` 在 v1 是空串**（**公式型**）。

    ⚠️ **反例**：把 `cdn_base_url` 填成真实地址 / 把本地路径写进 key → 本用例**红**。
    """
    workspace, _db_path, conn = _seed(tmp_path)
    result = publish_material(
        conn,
        workspace,
        MATERIAL_ID,
        target="dry-run",
        now=NOW,
        visual_regression=_ok_visual,
    )
    payload = result.manifest.to_json()
    assert payload[CDN_BASE_URL_FIELD] == ""
    keys = [item["key"] for item in payload["files"]]
    assert keys == sorted(keys)
    for key in keys:
        assert not Path(key).is_absolute()
        assert ".." not in key.split("/")
        assert str(workspace.root) not in key
    raw = json.dumps(payload, ensure_ascii=False)
    assert str(workspace.root) not in raw


def test_the_local_publish_moves_the_four_products_and_flips_the_status(tmp_path: Path) -> None:
    """**`--target local`**：搬运四件产物 + 状态位 `exported → published`（**许可型**）。

    ⚠️ **反例**：把「搬运」这一步去掉 / 把状态位推进去掉 → 本用例**红**。
    """
    workspace, _db_path, conn = _seed(tmp_path)
    result = publish_material(
        conn,
        workspace,
        MATERIAL_ID,
        target="local",
        now=NOW,
        visual_regression=_ok_visual,
    )
    material_dir = workspace.materials_root / MATERIAL_ID
    for filename in ("landscape.mp4", "portrait.mp4", "formation.png", "cover.jpg"):
        assert (material_dir / filename).is_file(), f"导出产物没搬进素材目录：{filename}"
    assert (material_dir / "package.json").is_file()
    assert (material_dir / "motion" / "solo.bin").is_file()
    assert result.status_after == "published"
    assert repository.get_material(conn, MATERIAL_ID)["status"] == "published"
    assert repository.get_material(conn, MATERIAL_ID)["published_at"] == NOW


def test_the_published_bundle_never_carries_the_license_credential(tmp_path: Path) -> None:
    """**发布物里不许有授权凭证**（**许可型** · `AGENTS.md` §5 规则 4）。

    ⚠️ **反例**：把发布物清单改成「整个素材目录」→ 凭证被一起发布 → 本用例**红**。
    """
    workspace, _db_path, conn = _seed(tmp_path)
    result = publish_material(
        conn,
        workspace,
        MATERIAL_ID,
        target="local",
        now=NOW,
        visual_regression=_ok_visual,
    )
    keys = [item.key for item in result.bundle]
    assert not [key for key in keys if key.startswith("license/")]
    credential = workspace.materials_root / MATERIAL_ID / "license" / "authorization.eml"
    assert credential.is_file(), "凭证实体应当留在素材目录里（只是不发布）"


def test_the_manifest_lands_in_the_staging_directory(tmp_path: Path) -> None:
    """**manifest 的落点 = `workspace/staging/<material_id>/manifest.json`**（**许可型**）。

    ⚠️ **反例**：把落点改成别的目录 → 本用例**红**。
    """
    workspace, _db_path, conn = _seed(tmp_path)
    result = publish_material(
        conn,
        workspace,
        MATERIAL_ID,
        target="local",
        now=NOW,
        visual_regression=_ok_visual,
    )
    assert result.manifest_path == workspace.staging_root / MATERIAL_ID / MANIFEST_FILE_NAME
    assert result.manifest_path.is_file()
    payload = json.loads(result.manifest_path.read_text(encoding="utf-8"))
    assert payload[CDN_BASE_URL_FIELD] == ""
    assert payload["material_id"] == MATERIAL_ID


def test_an_unknown_target_is_refused_instead_of_reaching_the_network(tmp_path: Path) -> None:
    """**v1 不做真传公网 CDN**（R21 / R16）—— **拒绝型**。

    ⚠️ **反例**：把「目标模式白名单」去掉 → 脚本可能去连公网 → 本用例**红**。
    """
    workspace, _db_path, conn = _seed(tmp_path)
    with pytest.raises(PublishTargetNotImplementedError):
        publish_material(
            conn,
            workspace,
            MATERIAL_ID,
            target="cdn",
            now=NOW,
            visual_regression=_ok_visual,
        )


def test_the_publish_refuses_to_jump_over_the_state_machine(tmp_path: Path) -> None:
    """**跳级被拒**（`draft → published`）—— **拒绝型**（与 HTTP 的 **409** 同义）。

    ⚠️ **反例**：把状态机校验去掉 → 刚登记的素材一步发布成功 → 本用例**红**。
    """
    workspace, _db_path, conn = _seed(tmp_path, status="draft")
    with pytest.raises(MaterialStatusTransitionError):
        publish_material(
            conn,
            workspace,
            MATERIAL_ID,
            target="local",
            now=NOW,
            visual_regression=_ok_visual,
        )
    assert repository.get_material(conn, MATERIAL_ID)["status"] == "draft"


def test_a_taken_down_material_can_not_be_published_again(tmp_path: Path) -> None:
    """**终态不可复活**（`taken_down` → `published`）—— **拒绝型**。

    ⚠️ **反例**：把 `taken_down` 的出边放开 → 下架的素材能被悄悄复活 → 本用例**红**。
    """
    workspace, _db_path, conn = _seed(tmp_path)
    repository.takedown_materials(conn, [MATERIAL_ID], NOW)
    with pytest.raises(MaterialStatusTransitionError):
        publish_material(
            conn,
            workspace,
            MATERIAL_ID,
            target="local",
            now=NOW,
            visual_regression=_ok_visual,
        )
    assert repository.get_material(conn, MATERIAL_ID)["status"] == "taken_down"


def test_a_missing_export_product_stops_the_publish(tmp_path: Path) -> None:
    """**产物不齐 → 不许发布** —— **拒绝型**。

    ⚠️ **反例**：把「四件产物齐不齐」这条判据去掉 → 发布出一个缺件的素材 → 本用例**红**。
    """
    workspace, _db_path, conn = _seed(tmp_path)
    (workspace.staging_root / MATERIAL_ID / "cover.jpg").unlink()
    with pytest.raises(PublishError):
        publish_material(
            conn,
            workspace,
            MATERIAL_ID,
            target="local",
            now=NOW,
            visual_regression=_ok_visual,
        )


def test_the_publish_script_reuses_the_existing_visual_gate() -> None:
    """**第 ⑩ 条的视觉回归复用仓内既有门禁 ①**（**不另写一份比对**）。

    ⚠️ **反例**：在发布脚本里另写一份像素比对 → 本用例**红**。
    """
    source = Path(__file__).resolve().parents[3] / "services/tool-api/src/tool_api/publish.py"
    text = source.read_text(encoding="utf-8")
    assert "tool-web/scripts/visual/main.ts" in text, "必须跑仓内既有视觉工具"
    assert "compare" in text
    assert "scripts" in text and "gate-thresholds.mjs" in text, "阈值必须取自门禁的那一份"
    assert "pixelmatch" not in text, "不许另写一份像素比对实现"
