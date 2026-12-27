"""**阶段处理器**（真管线那套）—— 每个阶段**做什么**都在这里。

⚠️ **这一层只做「产物」**：把上一阶段的产物读进来 → 跑管线 → 把产物写出去
→ **状态回写是 worker 循环的活**（`runner.py`）→ 两者**不混**。

⚠️ **红线守卫全部在管线里**（`pipeline.ingest` / `pipeline.store`）：
本模块**不另写一套**（例如「原片用完即删」「凭证不进 `jobs/`」都由管线守）。

**产物落点**（方案 §5.3）：

| 阶段 | 产物 |
|---|---|
| 导入 | `jobs/<job_id>/proxy.mp4` + `jobs/<job_id>/ingest.json` |
| 音频 + 节拍 | `jobs/<job_id>/audio.wav` + `jobs/<job_id>/beats.json` |
| 姿态 | `jobs/<job_id>/pose.json` |
| 候选 | `jobs/<job_id>/candidates.json` |

⚠️ **中间产物只在 `jobs/`**（**不进包**、**不进 CDN** · R7）。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import av
from pipeline.audio import extract_audio
from pipeline.beats import build_beat_grid, write_beat_job
from pipeline.candidates import build_candidates
from pipeline.confidence import run_self_consistency_checks
from pipeline.facing import resolve_facing
from pipeline.formation import PIXEL_PROXY_SOURCE, build_root_track, root_from_hips
from pipeline.ingest import SourceSpec, download_file, ingest
from pipeline.joints import JOINT_NAMES, JointFrame, JointReading
from pipeline.pose import extract_pose, write_pose_job
from pipeline.stage_rotation import apply_stage_rotation
from pipeline.transform import compute_hip_height, compute_scale, to_world

from .contracts import JobContext, StageHandler, StageInputMissingError, StageNotImplementedError

__all__ = [
    "DEFAULT_MEMBER_ID",
    "build_default_handlers",
    "handle_beats",
    "handle_candidates",
    "handle_export",
    "handle_ingest",
    "handle_pose",
    "load_joint_frames",
    "probe_source_fps",
]

#: **单人素材**的成员 id（v1 的走位只有单人像素代理一条路 · 方案 §5.5.4）。
DEFAULT_MEMBER_ID: str = "center"

#: **代理视频**的文件名（`pipeline.ingest` 的转码产物 · 方案 §5.3）。
PROXY_FILENAME: str = "proxy.mp4"

#: **导入元数据**的文件名。
INGEST_FILENAME: str = "ingest.json"

#: **音频**的文件名（`pipeline.audio` 的产物）。
AUDIO_FILENAME: str = "audio.wav"

#: **节拍网格**的文件名。
BEATS_FILENAME: str = "beats.json"

#: **姿态记录**的文件名。
POSE_FILENAME: str = "pose.json"

#: **候选标注**的文件名。
CANDIDATES_FILENAME: str = "candidates.json"

#: **URL 源**时 worker 自己下的那一份（抽完音频就删 · 不留第二份原片）。
DOWNLOAD_FILENAME: str = "source_download.mp4"


def build_default_handlers() -> dict[str, StageHandler]:
    """**默认的处理器映射**（阶段计划里的键 → 处理器）。

    :returns: 处理器映射
    """
    return {
        "ingest": handle_ingest,
        "beats": handle_beats,
        "pose": handle_pose,
        "candidates": handle_candidates,
        "export": handle_export,
    }


def probe_source_fps(target: Path | str) -> float:
    """**探测源帧率**（PyAV · 不依赖外部二进制）。

    ⚠️ **为什么需要它**：`pipeline.ingest.ingest()` 要的是**源**帧率
    → 包内帧率由 `resolve_target_fps` 按 §5.5.0 映射 → **调用方必须先知道源帧率**。

    ⚠️ **为什么用 PyAV 而不是 ffprobe**：PyAV **本来就是管线的依赖**
    （`services/pipeline` 的 `av`）→ **不新增依赖**（`uv.lock` 不动）
    → 也不依赖「本机装了 ffprobe」（**很多机器只装了 ffmpeg**）。

    ⚠️ **本地文件与 URL 都行**：PyAV 走的是 ffmpeg 的协议层 → 对 URL 只读头
    → 「① 导入」按用户给的地址取源片这条**例外**仍然成立（阶段 ② 其余步骤零网络）。

    :param target: 源片路径或 URL
    :returns: 源帧率（fps · 浮点）
    :raises StageInputMissingError: 探测失败 / 帧率非法时
    """
    try:
        with av.open(str(target)) as container:
            streams = container.streams.video
            if not streams:
                raise StageInputMissingError(f"源片里没有视频轨：{target}")
            stream = streams[0]
            rate = stream.average_rate or stream.base_rate or stream.guessed_rate
    except StageInputMissingError:
        raise
    except (OSError, ValueError, av.error.FFmpegError) as exc:
        raise StageInputMissingError(f"探测源帧率失败（{target}）：{exc}") from exc
    if rate is None:
        raise StageInputMissingError(f"源帧率读不出来：{target}")
    value = float(rate)
    if value <= 0:
        raise StageInputMissingError(f"源帧率非法：{value!r}")
    return value


def handle_ingest(context: JobContext) -> None:
    """**导入**（方案 §5.5 ① ②）：取源片 → **抽音频** → 统一转码 → **原片用完即删**。

    ⚠️ **音频必须在这一格抽**（**管线设计的必然结果**，不是随手放的）：
    · 代理视频是**无声**的（转码 argv 里的 `-an` · 计划 §5.3「统一转码（无声）」）
      → **音频不能从代理视频抽**；
    · 原片在**转码之后立刻被处置**（**用完即删** · `AGENTS.md` §5 规则 6）
      → **原片也不能留到下一格再抽**；
    → **唯一能抽到音频的时刻 = 源片还在手上的时候** → 所以抽音频**排在处置之前**。

    ⚠️ **原片处置由管线守**（`pipeline.store.dispose_original` · 审计 **AM3**）：
    「**先写日志再删**」→ 删除动作**留痕**。

    ⚠️ **机位角**：`stage_rotation` 是**素材级**字段（落在 `materials` 表 · 方案 §5.4）
    → 它由**作业关联的素材行**带来（`context.stage_rotation` · **T21** 落地）
    → 导入时选的那一档**真的被用上**（不再拿 0 顶替）。
    ⚠️ **没有关联素材** → **0**（镜头正对舞台前方）→ **不许猜**。

    :param context: 阶段上下文
    :raises StageInputMissingError: 源片探测不到帧率 / 音频抽不出来时
    """
    source_kind = str(context.job["source_kind"])
    source_value = str(context.job["source"])
    downloaded: Path | None = None
    if source_kind == "local":
        source = SourceSpec.local(source_value)
        audio_source: Path | str = Path(source_value)
    else:
        # ⚠️ **URL 源**：先把源片**下载一份**到作业目录（音频要从**源片**抽）
        # → 音频抽完后**这一份也要删**（原片用完即删 · 不留第二份）。
        downloaded = context.workspace.job_file(context.job_id, DOWNLOAD_FILENAME)
        download_file(source_value, downloaded)
        source = SourceSpec.local(str(downloaded))
        audio_source = downloaded
    try:
        source_fps = probe_source_fps(audio_source)
        extract_audio(
            workspace=context.workspace,
            job_id=context.job_id,
            source_path=Path(str(audio_source)),
        )
        ingest(
            workspace=context.workspace,
            job_id=context.job_id,
            source=source,
            source_fps=source_fps,
            stage_rotation=context.stage_rotation,
            # ⚠️ **处置口径不传** → 走 `ingest()` 的默认（`DELETE` = **原片用完即删**，
            # `AGENTS.md` §5 规则 6）→ **显式传 `None` 会把处置记录写成空的**。
        )
    finally:
        if downloaded is not None:
            downloaded.unlink(missing_ok=True)


def handle_beats(context: JobContext) -> None:
    """**节拍**（方案 §5.5 ③）：从**已抽好的音频**出 8 拍网格。

    ⚠️ **音频在导入那一格就抽好了**（见 `handle_ingest` 的说明：代理视频无声、
    原片用完即删 → **只有源片还在手上时**能抽）→ 这一格只**做节拍**。

    :param context: 阶段上下文
    :raises StageInputMissingError: 音频不在时
    """
    audio = context.job_dir / AUDIO_FILENAME
    if not audio.is_file():
        raise StageInputMissingError(f"缺少音频：{audio}（导入阶段没跑过？）")
    grid = build_beat_grid(audio)
    write_beat_job(workspace=context.workspace, job_id=context.job_id, grid=grid)


def handle_pose(context: JobContext) -> None:
    """**姿态**（方案 §5.5 ④）：MediaPipe VIDEO 模式 → 逐帧 19 关节。

    ⚠️ **权重缺失 → 明确失败**（不静默跳过）：`pipeline.pose` 会抛
    `ModelNotFoundError` / `ModelDownloadError` → worker 把它**原样**写进 `error`
    → 用户看得见「为什么没跑」。

    :param context: 阶段上下文
    :raises StageInputMissingError: 代理视频 / 导入元数据不在时
    """
    proxy = context.job_dir / PROXY_FILENAME
    if not proxy.is_file():
        raise StageInputMissingError(f"缺少代理视频：{proxy}（导入阶段没跑过？）")
    metadata = _read_json(context.job_dir / INGEST_FILENAME)
    source_fps = float(metadata["source_fps"])
    track = extract_pose(
        proxy,
        source_fps=source_fps,
        workspace=context.workspace,
    )
    write_pose_job(workspace=context.workspace, job_id=context.job_id, track=track)


def handle_candidates(context: JobContext) -> None:
    """**坐标转换 + 朝向 + 走位 + 舞台对齐 + 候选标注**（方案 §5.5 ⑤ ~ ⑪）。

    ⚠️ **root 的口径**（红线 §3.1）：`root` = 髋部在地面上的**水平投影**
    → 用 `formation.root_from_hips` 从**世界帧**取 → **不回灌**给 `to_world`
    （审计 **AT6** 的回灌禁令）。

    :param context: 阶段上下文
    :raises StageInputMissingError: 姿态 / 音频产物不在时
    """
    frames, fps = load_joint_frames(context.job_dir / POSE_FILENAME)
    audio = context.job_dir / AUDIO_FILENAME
    if not audio.is_file():
        raise StageInputMissingError(f"缺少音频：{audio}（节拍阶段没跑过？）")
    grid = build_beat_grid(audio)
    metadata = _read_json(context.job_dir / INGEST_FILENAME)
    stage_rotation = float(metadata.get("stage_rotation") or 0.0)

    scale_result = compute_scale(frames)
    hip_result = compute_hip_height(frames, scale=scale_result.scale)
    world_frames = tuple(
        to_world(frame, root=(0.0, 0.0, 0.0), hip_height=hip, scale=scale_result.scale)
        for frame, hip in zip(frames, hip_result.heights, strict=True)
    )
    facing_track = resolve_facing(frames, member_id=DEFAULT_MEMBER_ID, fps=fps)
    facings = tuple(facing_track.facings)
    roots = tuple(root_from_hips(world_frame) for world_frame in world_frames)
    root_xy = [(root[0], root[2]) for root in roots]

    apply_stage_rotation(
        world_frames=world_frames,
        roots=roots,
        facings=facings,
        radians=stage_rotation,
    )
    build_root_track(
        member_id=DEFAULT_MEMBER_ID,
        roots=root_xy,
        facings=facings,
        source=PIXEL_PROXY_SOURCE,
    )
    report = run_self_consistency_checks(
        frames,
        hip_result.heights,
        fps=fps,
        height=scale_result.height,
    )
    candidates = build_candidates(
        beat_grid=grid,
        facings=facings,
        roots=root_xy,
        confidence_report=report,
        frames=frames,
        fps=fps,
    )
    path = context.job_dir / CANDIDATES_FILENAME
    path.write_text(
        json.dumps(candidates.to_job_dict(), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )


def handle_export(context: JobContext) -> None:
    """**导出**（方案 §5.5 ⑧ 导出轨）—— **本棒未实现**（属 **T27**）。

    ⚠️ **明确失败，不许假装做完**：渲染 / ffmpeg 合成 / 队形图 / 封面**都还没写**
    → 标成「完成」= **撒谎**（且**不报错**）→ 这里抛 `StageNotImplementedError`
    → worker 把它写进 `error` → 用户看得见。

    :param context: 阶段上下文
    :raises StageNotImplementedError: **总是**（本棒未实现）
    """
    raise StageNotImplementedError(
        "导出阶段（渲染 / ffmpeg 合成 / 队形图 / 封面）尚未实现 —— 属 T27；"
        "本棒只交导出轨的领取与调度骨架"
    )


def load_joint_frames(pose_path: Path) -> tuple[tuple[JointFrame, ...], int]:
    """**从 `pose.json` 读回逐帧关节**（断点续跑要靠**盘上的产物**，不靠内存）。

    ⚠️ **为什么要有这个读取口**：worker **可能重启**（崩溃恢复）→ 阶段之间的中间状态
    **必须落在盘上** → 否则「从上次继续」只是同一进程内的事。

    :param pose_path: `jobs/<job_id>/pose.json`
    :returns: （逐帧关节 · 包内帧率）
    :raises StageInputMissingError: 文件不在 / 关节顺序不对时
    """
    data = _read_json(pose_path)
    names = tuple(str(name) for name in (data.get("joint_names") or ()))
    if names != tuple(JOINT_NAMES):
        raise StageInputMissingError(f"{pose_path} 的关节顺序与规范 19 名不一致（{len(names)} 项）")
    fps = int(data["fps"])
    frames: list[JointFrame] = []
    for record in data.get("frames") or ():
        entries = {str(entry["name"]): entry for entry in record.get("joints") or ()}
        readings: list[JointReading] = []
        for name in JOINT_NAMES:
            entry = entries.get(name) or {}
            position = entry.get("position")
            readings.append(
                JointReading(
                    position=(
                        None
                        if position is None
                        else (float(position[0]), float(position[1]), float(position[2]))
                    ),
                    confidence=_optional_float(entry.get("confidence")),
                    visibility=_optional_float(entry.get("visibility")),
                    presence=_optional_float(entry.get("presence")),
                )
            )
        frames.append(JointFrame(joints=tuple(readings)))
    return tuple(frames), fps


def _read_json(path: Path) -> dict[str, Any]:
    """读一个 JSON 文件。

    :param path: 文件路径
    :returns: 字典
    :raises StageInputMissingError: 文件不在 / 读不出来时
    """
    if not path.is_file():
        raise StageInputMissingError(f"缺少产物：{path}")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise StageInputMissingError(f"产物读不出来：{path}（{exc}）") from exc
    if not isinstance(data, dict):
        raise StageInputMissingError(f"产物格式不对（要对象）：{path}")
    return data


def _optional_float(value: Any) -> float | None:
    """把一个值转成 `float | None`（**缺失用 None 表达，绝不用 0 冒充**）。

    :param value: 原值
    :returns: 浮点数或 `None`
    """
    if value is None:
        return None
    return float(value)
