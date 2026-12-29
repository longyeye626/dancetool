"""**组包接线**（实施计划 **T21-B1**）—— 阶段机 + `assemble` 处理器。

⚠️ **这一条守的是「素材登记 ≠ 已组包」那条缺口**（审计 **BI4 · P3**）：
`pipeline/assemble.py`（**T18-A** 已落地）此前**无生产调用方**
→ 「素材库里有一条素材」**不等于**「已组包」→ 下游（导出轨 / **T27**）
**没有 package 可渲染** → 而台账上**没有任何未关闭的任务号**写着这件事。

⚠️ **本文件守四件事**：
① **阶段机**：`candidates_done` → `reviewed` **能走**；**跳级 / 回退**被拒；
② **产物落点** = `materials/<material_id>/`（`package.json` + `motion/*.bin`）
   → 与 **T22 / T23** 的读写端点**同一处**（「两份包」= 两处各说各话）；
③ **写入侧保证**：产物经由 `assert_material_artifacts` 落盘（**不另写一份校验**）；
④ **状态位**：组包成功 → `draft` → `reviewed`；组包**失败** → 状态位**不变**。

⚠️ **本文件不依赖 MediaPipe、不联网**（用**合成关节序列**）。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from pipeline.assemble import PACKAGE_FILE_NAME, AssembleError, assert_material_artifacts
from pipeline.beats import BeatCue, BeatGrid, EightCount
from pipeline.joints import JOINT_NAMES
from pipeline.store import Workspace, assert_materials_clean
from tool_api import db, repository
from tool_api.stages import MaterialStatusTransitionError
from tool_worker import handlers
from tool_worker.contracts import StageInputMissingError
from tool_worker.handlers import DEFAULT_MEMBER_ID, handle_assemble
from tool_worker.stages import INFERENCE_STEPS

#: 素材 id（**格式**由 schema 的 `id` 约束）。
MATERIAL_ID: str = "cam_song__music_show__edit01"
#: 合成序列的帧数。
FRAME_COUNT: int = 4
#: 包内帧率（**整数** · `AGENTS.md` §3.5）。
FPS: int = 30


def _joint_positions(index: int) -> dict[str, tuple[float, float, float]]:
    """第 `index` 帧的**合成关节**（项目坐标系：米 · `+Y` 向上 · `+X` = 左手）。

    ⚠️ **为什么这样摆**：`hips` 落在**局部原点**（MediaPipe `worldLandmarks` 的口径）
    → 「root ≡ 髋部在地面上的投影」这个前提**恒成立** → 组包的走位断言**过得去**；
    头在髋部**上方**、脚在**下方** → 身高估计与接地都拿得到样本。

    :param index: 帧号
    :returns: 关节名 → 坐标
    """
    return {
        "hips": (0.0, 0.0, 0.0),
        "spine": (0.0, 0.15, 0.0),
        "chest": (0.0, 0.3, 0.0),
        "neck": (0.0, 0.42, 0.0),
        "head": (0.0, 0.55, 0.0),
        "l_shoulder": (0.2, 0.35, 0.0),
        "l_elbow": (0.25, 0.05, 0.0),
        "l_wrist": (0.28, -0.2, 0.0),
        "r_shoulder": (-0.2, 0.35, 0.0),
        "r_elbow": (-0.25, 0.05, 0.0),
        "r_wrist": (-0.28, -0.2, 0.0),
        "l_hip": (0.1, 0.0, 0.0),
        "l_knee": (0.1, -0.45, 0.0),
        "l_ankle": (0.1, -0.9, 0.0),
        "l_toe": (0.1, -0.9, 0.15),
        "r_hip": (-0.1, 0.0, 0.0),
        "r_knee": (-0.1, -0.45, 0.0),
        "r_ankle": (-0.1, -0.9, 0.0),
        "r_toe": (-0.1, -0.9, 0.15),
    }


def _pose_job_dict() -> dict[str, Any]:
    """造一份**合成**的 `pose.json` 内容（**作业侧**记录）。

    :returns: 记录字典
    """
    frames: list[dict[str, Any]] = []
    for index in range(FRAME_COUNT):
        positions = _joint_positions(index)
        frames.append(
            {
                "index": index,
                "timestamp": index / FPS,
                "timestamp_ms": int(index * 1000 / FPS),
                "detected": True,
                "joints": [
                    {
                        "name": name,
                        "position": list(positions[name]),
                        "confidence": 0.9,
                        "visibility": 0.9,
                        "presence": 0.9,
                    }
                    for name in JOINT_NAMES
                ],
            }
        )
    return {
        "fps": FPS,
        "frame_count": FRAME_COUNT,
        "model": "synthetic",
        "model_url": None,
        "model_sha256": None,
        "model_source": None,
        "source": "synthetic://pose",
        "joint_names": list(JOINT_NAMES),
        "frames": frames,
    }


def _beat_grid() -> BeatGrid:
    """造一个**最小**的节拍网格（**能过 schema**）。

    :returns: 节拍网格
    """
    return BeatGrid(
        bpm=120.0,
        offset=0.0,
        beats=(0.0, 0.5, 1.0, 1.5),
        downbeats=(0.0, 1.0),
        eight_counts=(EightCount(index=1, start=0.0, end=2.0, beat_start=0, beat_end=2),),
        cues=(BeatCue(t=0.25, type="cue", note="半拍"),),
    )


def _seed_material(
    db_path: Path,
    material_id: str,
    *,
    status: str = "draft",
    content_kind: str | None = "editorial",
) -> None:
    """建一条素材（状态位默认 `draft`）。

    :param db_path: 库文件
    :param material_id: 素材 id
    :param status: 状态位（**可注入** → 用来验「状态位不可迁移」那条）
    :param content_kind: **素材内容类型**（**登记真值** · `None` = 没登记）
    """
    with db.session(db_path) as conn:
        conn.execute(
            "INSERT INTO materials (id, song, artist, version_type, status, path, source_url,"
            " license, license_evidence, reviewer, reviewed_at, source_captured_at,"
            " content_kind, stage_rotation, created_at, updated_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                material_id,
                "cam_song",
                "某组合",
                "music_show",
                status,
                f"materials/{material_id}",
                "https://example.com/source",
                "owned",
                "license/authorization.eml",
                "tester",
                "2026-12-27T12:00:00+00:00",
                "2026-12-27T12:00:00+00:00",
                # ⚠️ **素材内容类型**（审计 **BV1** · **P2**）：**登记真值**（组包时原样使用）。
                content_kind,
                0.0,
                "2026-12-27T12:00:00+00:00",
                "2026-12-27T12:00:00+00:00",
            ),
        )


def _write_job_products(workspace: Workspace, job_id: str, material_id: str) -> Path:
    """把**合成**的中间产物写进作业目录（姿态 / 节拍 / 导入元数据）。

    :param workspace: 工作区
    :param job_id: 作业 id
    :param material_id: 素材 id
    :returns: 作业目录
    """
    job_dir = workspace.ensure_job(job_id)
    (job_dir / "pose.json").write_text(
        json.dumps(_pose_job_dict(), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    grid = _beat_grid()
    (job_dir / "beats.json").write_text(
        json.dumps(grid.to_job_dict(), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    (job_dir / "ingest.json").write_text(
        json.dumps(
            {
                "job_id": job_id,
                "material_id": material_id,
                "source_kind": "local",
                "source_url": None,
                "source_path": "synthetic://clip.mp4",
                "source_fps": 30.0,
                "target_fps": FPS,
                "stage_rotation": 0.0,
                "stage_rotation_preset": "front",
                "acquired_at": "2026-12-27T12:00:00+00:00",
                "proxy_path": f"jobs/{job_id}/proxy.mp4",
                "original_disposal": {},
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
        newline="\n",
    )
    return job_dir


def _context(db_path: Path, workspace: Workspace, job_id: str, material_id: str) -> Any:
    """造一个**阶段上下文**（组包那一格）。

    :param db_path: 库文件
    :param workspace: 工作区
    :param job_id: 作业 id
    :param material_id: 素材 id
    :returns: 上下文
    """
    from tool_worker.contracts import JobContext

    return JobContext(
        job={"id": job_id, "material_id": material_id},
        job_id=job_id,
        queue="inference",
        stage="candidates_done",
        lease_epoch=0,
        workspace=workspace,
        job_dir=workspace.ensure_job(job_id),
        db_path=db_path,
        now="2026-12-27T12:00:00+00:00",
        stage_rotation=0.0,
    )


# ── 阶段机 ──────────────────────────────────────────────────────────────


def test_the_inference_plan_ends_with_the_assemble_step() -> None:
    """**推理轨的最后一格 = 组包**（`candidates_done` → `reviewed` · **T21-B1**）。

    ⚠️ **反例**：把这一格删掉 → 素材**永远停在 `draft`** → 导出轨**无从起跑**
    → 本用例**红**。
    """
    assert INFERENCE_STEPS[-1].stage == "candidates_done"
    assert INFERENCE_STEPS[-1].next_stage == "reviewed"
    assert INFERENCE_STEPS[-1].handler == "assemble"


def test_the_stage_machine_accepts_the_assemble_transition_and_refuses_the_others() -> None:
    """**只许前进一格**：`candidates_done → reviewed` **能走**；**跳级 / 回退**被拒。

    :raises StageTransitionError: 跳级 / 回退时
    """
    from tool_api.stages import StageTransitionError, assert_stage_transition

    assert_stage_transition("candidates_done", "reviewed")
    with pytest.raises(StageTransitionError):
        assert_stage_transition("candidates_done", "exported")
    with pytest.raises(StageTransitionError):
        assert_stage_transition("reviewed", "candidates_done")


# ── assemble 处理器 ─────────────────────────────────────────────────────


def test_the_assemble_handler_writes_the_package_into_the_material_directory(
    db_path: Path, workspace: Workspace
) -> None:
    """**产物落 `materials/<material_id>/`**（**与 T22 / T23 同一处**）。

    ⚠️ **为什么承重**：落点写错 → 「两份包」= 两处各说各话 = 本项目最贵的那类洞
    → 读端点读的是 `materials/<id>/` → 组包写到别处 → **素材永远读不出来**。

    :param db_path: 库文件
    :param workspace: 工作区
    """
    _seed_material(db_path, MATERIAL_ID)
    _write_job_products(workspace, "job_assemble", MATERIAL_ID)

    handle_assemble(_context(db_path, workspace, "job_assemble", MATERIAL_ID))

    material_root = workspace.root / "materials" / MATERIAL_ID
    package_path = material_root / PACKAGE_FILE_NAME
    assert package_path.is_file(), "组包产物必须落在 materials/<material_id>/ 里"
    assert (material_root / "motion" / f"{DEFAULT_MEMBER_ID}.bin").is_file()
    # ⚠️ **写入侧保证**：产物**经由** `assert_material_artifacts` → 本用例直接验它。
    assert_material_artifacts(workspace, MATERIAL_ID)
    package = json.loads(package_path.read_text(encoding="utf-8"))
    assert package["id"] == MATERIAL_ID, "包内的 id 必须等于素材 id（写入侧保证）"
    assert package["choreo"]["frame_count"] == FRAME_COUNT
    assert package["choreo"]["fps"] == FPS
    assert package["song"]["version_type"] == "music_show"
    assert package["source"]["license"] == "owned"


def test_the_assemble_handler_moves_the_material_status_to_reviewed(
    db_path: Path, workspace: Workspace
) -> None:
    """**组包成功 → 状态位 `draft` → `reviewed`**（走**既有状态机**）。

    :param db_path: 库文件
    :param workspace: 工作区
    """
    _seed_material(db_path, MATERIAL_ID)
    _write_job_products(workspace, "job_assemble", MATERIAL_ID)

    handle_assemble(_context(db_path, workspace, "job_assemble", MATERIAL_ID))

    with db.session(db_path) as conn:
        material = repository.get_material(conn, MATERIAL_ID)
    assert material is not None
    assert material["status"] == "reviewed", (
        "组包成功后素材状态位必须是 reviewed（审计 BM1：状态标签不许与事实不符）"
    )


def test_a_failed_assembly_leaves_the_material_status_untouched(
    db_path: Path, workspace: Workspace
) -> None:
    """**组包失败 → 状态位**不变**（**不许**先改状态再组装）。

    ⚠️ **反例**：先改状态再组装 → 组装失败 → 素材状态说「已审核」而**其实没有包**
    → **状态标签与事实不符**且**不报错**。

    :param db_path: 库文件
    :param workspace: 工作区
    """
    _seed_material(db_path, MATERIAL_ID)
    job_dir = workspace.ensure_job("job_assemble")
    # ⚠️ **故意不给 `pose.json`** → 组包必然失败。
    (job_dir / "beats.json").write_text("{}", encoding="utf-8", newline="\n")

    with pytest.raises(StageInputMissingError):
        handle_assemble(_context(db_path, workspace, "job_assemble", MATERIAL_ID))

    with db.session(db_path) as conn:
        material = repository.get_material(conn, MATERIAL_ID)
    assert material is not None
    assert material["status"] == "draft", "组包失败时状态位不许变（审计 BM1）"


def test_the_assemble_handler_refuses_a_job_directory_of_another_material(
    db_path: Path, workspace: Workspace
) -> None:
    """**作业目录属于别的素材** → **当场拒**（不把别的素材的数据装进包里）。

    :param db_path: 库文件
    :param workspace: 工作区
    """
    _seed_material(db_path, MATERIAL_ID)
    _write_job_products(workspace, "job_assemble", "other_song__music_show__edit01")

    with pytest.raises(StageInputMissingError):
        handle_assemble(_context(db_path, workspace, "job_assemble", MATERIAL_ID))

    material_root = workspace.root / "materials" / MATERIAL_ID
    assert not (material_root / PACKAGE_FILE_NAME).exists(), "作业目录串了 → 不许产出任何包"


# ── 素材内容类型（登记真值 · 审计 BV1 · P2）──────────────────────────


def test_the_assemble_handler_uses_the_registered_content_kind(
    db_path: Path, workspace: Workspace
) -> None:
    """**组包用【登记的真值】**（审计 **BV1** · **P2**）。

    ⚠️ **为什么承重**：旧写法按 `version_type` **推导**（`music_show` → `editorial`）
    → 登记的是 `ugc`、包里的却是 `editorial` → **编造的权属记录**且**不报错**。

    :param db_path: 库文件
    :param workspace: 工作区
    """
    _seed_material(db_path, MATERIAL_ID, content_kind="ugc")
    _write_job_products(workspace, "job_assemble", MATERIAL_ID)

    handle_assemble(_context(db_path, workspace, "job_assemble", MATERIAL_ID))

    package_path = workspace.root / "materials" / MATERIAL_ID / PACKAGE_FILE_NAME
    package = json.loads(package_path.read_text(encoding="utf-8"))
    assert package["source"]["kind"] == "ugc", (
        "组包必须**原样用登记的真值**（旧写法按 version_type 推导 → 会得到 'editorial'）"
    )


def test_the_assemble_handler_refuses_a_material_without_a_registered_content_kind(
    db_path: Path, workspace: Workspace
) -> None:
    """**没登记真值 → 明确报错**（**不许推导** · **不许默认值**）。

    ⚠️ **反例**：把「缺真值 → 报错」改回「按 `version_type` 推导」
    → 本用例**红**（包被写出来了）。

    :param db_path: 库文件
    :param workspace: 工作区
    """
    _seed_material(db_path, MATERIAL_ID, content_kind=None)
    _write_job_products(workspace, "job_assemble", MATERIAL_ID)

    with pytest.raises(StageInputMissingError):
        handle_assemble(_context(db_path, workspace, "job_assemble", MATERIAL_ID))

    material_root = workspace.root / "materials" / MATERIAL_ID
    assert not (material_root / PACKAGE_FILE_NAME).exists(), (
        "缺真值 → **一个字节都不许写**（不许编一个出来）"
    )


# ── 状态位：先校验 → 再落盘（审计 BV4 · P3）───────────────────────────


def test_the_assemble_handler_writes_nothing_when_the_status_cannot_move(
    db_path: Path, workspace: Workspace
) -> None:
    """**状态位不可迁移 → 明确失败、且一个字节都不写**（审计 **BV4** · **P3**）。

    ⚠️ **病灶**：旧写法「先落盘、后推进状态位」→ 状态位不可迁移时
    **包已经写好了** → **包被改写、状态未动、作业报失败**（三者各说各话）。

    ⚠️ **反例**：把状态位校验挪回落盘之后 → 本用例**红**（包落盘了）。

    :param db_path: 库文件
    :param workspace: 工作区
    """
    # ⚠️ **`exported → reviewed` 是回退**（状态机不许）→ 不可迁移。
    _seed_material(db_path, MATERIAL_ID, status="exported")
    _write_job_products(workspace, "job_assemble", MATERIAL_ID)

    with pytest.raises(MaterialStatusTransitionError):
        handle_assemble(_context(db_path, workspace, "job_assemble", MATERIAL_ID))

    material_root = workspace.root / "materials" / MATERIAL_ID
    assert not (material_root / PACKAGE_FILE_NAME).exists(), (
        "状态位不可迁移 → **一个字节都不许写**（审计 BV4）"
    )
    assert not (material_root / "motion").exists(), "轨迹也不许落盘"

    with db.session(db_path) as conn:
        material = repository.get_material(conn, MATERIAL_ID)
    assert material is not None
    assert material["status"] == "exported", "状态位不许变（失败时）"


def test_the_assemble_handler_goes_through_the_shared_artifact_assertion(
    db_path: Path,
    workspace: Workspace,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """**写入侧保证 = 经由 `assert_material_artifacts`**（**不许**另写一份校验）。

    ⚠️ **为什么承重**：「组出来的包合不合法」**只能有一个真相源**
    → 组包那一格若自己再写一份校验 → 两份口径迟早分叉 → **一个说合格、另一个说不合格**
    → 且**不报错**（只是某一条素材读不出来）。

    ⚠️ **反例**：把 `assert_material_artifacts(...)` 换成自写的校验 → 本用例**红**。

    :param db_path: 库文件
    :param workspace: 工作区
    :param monkeypatch: pytest 的 monkeypatch
    """
    _seed_material(db_path, MATERIAL_ID)
    _write_job_products(workspace, "job_assemble", MATERIAL_ID)

    calls: list[tuple[str, str]] = []
    real = handlers.assert_material_artifacts

    def spy(ws: Workspace, material_id: str) -> None:
        """记下这一次调用（**故障注入探针**）。

        :param ws: 工作区
        :param material_id: 素材 id
        """
        calls.append((str(ws.root), material_id))
        real(ws, material_id)

    monkeypatch.setattr(handlers, "assert_material_artifacts", spy)
    handle_assemble(_context(db_path, workspace, "job_assemble", MATERIAL_ID))

    assert calls == [(str(workspace.root), MATERIAL_ID)], (
        "组包那一格必须**经由** assert_material_artifacts（审计 BM7 / BM8）"
    )


def test_a_failing_artifact_assertion_leaves_the_material_status_untouched(
    db_path: Path,
    workspace: Workspace,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """**写入侧保证不过 → 状态位不变**（**不许**先改状态再落盘）。

    ⚠️ **反例**：先改状态、后校验 → 校验不过 → 状态位说「已审核」而**其实没有合格产物**
    → 状态标签与事实不符，且**不报错**（审计 BM1）。

    :param db_path: 库文件
    :param workspace: 工作区
    :param monkeypatch: pytest 的 monkeypatch
    """
    _seed_material(db_path, MATERIAL_ID)
    _write_job_products(workspace, "job_assemble", MATERIAL_ID)

    def boom(ws: Workspace, material_id: str) -> None:
        """写入侧保证不过（**故障注入探针**）。

        :param ws: 工作区
        :param material_id: 素材 id
        :raises AssembleError: 产物不合格时
        """
        raise AssembleError("产物不合格（故障注入探针）")

    monkeypatch.setattr(handlers, "assert_material_artifacts", boom)
    with pytest.raises(AssembleError):
        handle_assemble(_context(db_path, workspace, "job_assemble", MATERIAL_ID))

    with db.session(db_path) as conn:
        material = repository.get_material(conn, MATERIAL_ID)
    assert material is not None
    assert material["status"] == "draft", (
        "写入侧保证不过 → 状态位不许变（不许先改状态再落盘 · 审计 BM1）"
    )


def test_the_assemble_handler_copies_the_candidates_into_the_material_directory(
    db_path: Path, workspace: Workspace
) -> None:
    """**候选被复制到素材目录**（`jobs/` **用完即删** → 不复制候选就没了 · **T26**）。

    ⚠️ **为什么承重**：候选只落在 `jobs/<job_id>/candidates.json` → 作业目录一清
    → 素材审完后**候选就没了** → 抽屉**恒空**（那正是本任务要消灭的那个洞）。

    ⚠️ **反例**：不复制 → 素材目录里没有 candidates.json → 本用例**红**。

    :param db_path: 库文件
    :param workspace: 工作区
    """
    _seed_material(db_path, MATERIAL_ID)
    job_dir = _write_job_products(workspace, "job_assemble", MATERIAL_ID)
    (job_dir / "candidates.json").write_text(
        json.dumps(
            {
                "status": "candidate",
                "count": 1,
                "candidates": [
                    {
                        "kind": "facing_block",
                        "start": 0.0,
                        "end": 0.5,
                        "reason": "facing_block_change",
                        "status": "candidate",
                        "confirmed": False,
                        "detail": {"from_label": "1 点", "to_label": "3 点"},
                    }
                ],
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
        newline="\n",
    )

    handle_assemble(_context(db_path, workspace, "job_assemble", MATERIAL_ID))

    material_root = workspace.root / "materials" / MATERIAL_ID
    copied = material_root / "candidates.json"
    assert copied.is_file(), "候选必须复制到素材目录（jobs/ 用完即删）"
    payload = json.loads(copied.read_text(encoding="utf-8"))
    assert payload["count"] == 1
    assert payload["candidates"][0]["kind"] == "facing_block"

    # ⚠️ **不进包**：package.json 里不许多这个键（schema 是 additionalProperties: false）
    #   → **契约零变化**（schema_version 仍为 1）。
    package = json.loads((material_root / PACKAGE_FILE_NAME).read_text(encoding="utf-8"))
    assert "candidates" not in package
    assert "candidates.json" not in json.dumps(package, ensure_ascii=False)

    # ⚠️ **素材目录守卫不许把它判成「无法判定的文件」**（`.json` 在允许集里）。
    assert_materials_clean(workspace.materials_root)
