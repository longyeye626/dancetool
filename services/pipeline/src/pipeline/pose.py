"""姿态抽取（阶段 ② · T13 · `pipeline/pose.py`）。

对应方案 §5.5 处理管线的 **④ 姿态**：「MediaPipe PoseLandmarker **VIDEO 模式**
→ 逐帧 19 关节 + 置信度」。

**本棒只做「读帧 + 解算 + 映射」**：

* **PyAV 解码** → 逐帧 RGB 图像；
* **MediaPipe `PoseLandmarker`（VIDEO 模式）** → 逐帧 33 个 world landmark；
* **`pipeline/joints.py`** → 33 → 19 映射 + 轴映射 + 派生关节 + 置信度。

**不属于本棒**（别顺手做）：身高归一化 / 脚着地假设（**T14**）、180° 消歧（**T15**）、
走位与队形（**T16**）、舞台整帧旋转（**T17**）、组包（**T18**）。

**两条硬口径**：

1. **VIDEO 模式，不是 IMAGE 模式**：VIDEO 模式**按时间戳推进**（内部维护时序状态），
   IMAGE 模式每帧**独立** → **两种模式的结果不同** → **别用错**。
   本模块对 landmarker 的调用**只经由 `landmarks_at(image, timestamp_ms)`**，
   时间戳**严格递增**（毫秒）。
2. **帧率只有一个真相源**：包内帧率**必须**来自 `pipeline.ingest.resolve_target_fps`
   （方案 §5.5.0 / 审计 **AM2 · AM5**）→ 本模块**只调用它**，**不另写一份帧率映射**。
   帧 *i* 的时间 = `i / fps` 秒 → 与包内 `choreo.frame_count / fps` **同源**。

**联网口径**（审计 **AO9 · P3** + 本棒登记的**唯一例外**）：

* 阶段 ② 的**分析步骤零网络行为** —— 本模块**不调用任何库自带的「下载示例数据」接口**；
* **唯一例外 = 模型权重**：MediaPipe 的 `.task` 权重**必须**从 Google 取一次
  （否则本模块无从启动）→ 它**只落本机缓存目录**（**不进仓库 / 不进素材包 / 不进 CDN**），
  **缓存命中即不联网**；未命中时**明确下载**，下载失败**明确抛错**（不静默）。
  ⚠️ 该例外的登记见 `实施方案.md` §5.5。
* **权重身份要可追**（第四十四轮 **AQ4**）：URL **钉版本化路径**（`float16/1/`，**不写 `latest`**）
  + 缓存文件名**带版本段**（缓存命中即意味着字节来自那条 URL）+ 作业记录
  （`jobs/<id>/pose.json`）里记 **`model_url`** 与 **`model_sha256`**
  → 「当时用的哪份权重」**查得到**（`scale` 会写进 `.bin` → 权重不可复现 = 数据不可复现）。

**依赖**：`mediapipe`（**Apache-2.0**，姿态估计模型，R1 / R2 无冲突）、`av`（PyAV，
BSD 类，**纯解码**，不含任何模型权重）、`numpy`（BSD-3-Clause）。
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import urllib.request
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import Any, Final, Protocol

import numpy as np
import numpy.typing as npt

from pipeline.ingest import resolve_target_fps
from pipeline.joints import JOINT_NAMES, JointFrame, MpLandmark, map_frame
from pipeline.store import Workspace, assert_source_not_in_materials, validate_job_id

__all__ = [
    "DEFAULT_MODEL_NAME",
    "MODEL_ASSET_URLS",
    "MODEL_CACHE_ENV_VAR",
    "MODEL_VERSION",
    "DecodedFrame",
    "FrameLandmarker",
    "MediaPipeFrameLandmarker",
    "ModelDownloadError",
    "ModelNotFoundError",
    "PoseDependencyError",
    "PoseExtractionError",
    "PoseFrameRecord",
    "PoseModelError",
    "PoseTrack",
    "VideoDecodeError",
    "build_mediapipe_landmarker",
    "ensure_model",
    "extract_pose",
    "iter_decoded_frames",
    "model_asset_filename",
    "model_cache_dir",
    "model_file_sha256",
    "resolve_model_path",
    "write_pose_job",
]

#: 模型权重的**版本段**（URL 里的那一段）—— **写死**，**不写 `latest`**（第四十四轮 **AQ4**）。
#:
#: ⚠️ **为什么不能写 `latest`**：`latest` 会随时间指向**不同的权重** → 同一段素材
#: **跨时间 / 跨机器**可能用**不同的权重** → 关节坐标不同 → 而 `scale` **会写进 `.bin`**
#: → **包里查不到当时用的哪份权重**（**不报错**）。
#: ⚠️ **实测**（2026-12-27）：`float16/latest/` 与 `float16/1/` 的**字节不同**（大小相同、哈希不同）
#: → 「钉版本」不是形式主义，它**真的**换了权重。
MODEL_VERSION: Final[str] = "1"

#: MediaPipe PoseLandmarker 的**模型档位** → 官方下载地址（`float16` + **版本段**）。
#:
#: ⚠️ **权重只进本机缓存**（`model_cache_dir`）：**不进仓库 / 不进素材包 / 不进 CDN**
#: （`AGENTS.md` §5 规则 2 / §6）。
MODEL_ASSET_URLS: Final[Mapping[str, str]] = MappingProxyType(
    {
        "lite": (
            "https://storage.googleapis.com/mediapipe-models/pose_landmarker/"
            f"pose_landmarker_lite/float16/{MODEL_VERSION}/pose_landmarker_lite.task"
        ),
        "full": (
            "https://storage.googleapis.com/mediapipe-models/pose_landmarker/"
            f"pose_landmarker_full/float16/{MODEL_VERSION}/pose_landmarker_full.task"
        ),
        "heavy": (
            "https://storage.googleapis.com/mediapipe-models/pose_landmarker/"
            f"pose_landmarker_heavy/float16/{MODEL_VERSION}/pose_landmarker_heavy.task"
        ),
    }
)

#: 默认档位（`full` = 精度与速度的折中；`heavy` 更准但更慢）。
DEFAULT_MODEL_NAME: Final[str] = "full"

#: 模型缓存目录的**环境变量名**（**唯一**的可配置入口；不写死机器路径）。
MODEL_CACHE_ENV_VAR: Final[str] = "DANCETOOL_MODEL_CACHE"

#: 允许的帧率偏差（fps）：视频实际帧率与包内帧率的差超过它 → **明确报错**。
_FPS_TOLERANCE: Final[float] = 0.5

#: 下载超时（秒）。
_DOWNLOAD_TIMEOUT_SECONDS: Final[float] = 120.0


class ModelNotFoundError(RuntimeError):
    """模型权重**不在缓存里**且**不允许下载**（缺失即报错，**不静默**）。"""


class ModelDownloadError(RuntimeError):
    """模型权重**下载失败**（网络不通 / HTTP 错误 / 写盘失败）。"""


class PoseDependencyError(RuntimeError):
    """**依赖不可用**（`mediapipe` 没装 / 装不上）。"""


class PoseModelError(RuntimeError):
    """模型**加载失败**（权重损坏 / 版本不兼容 / 加载器报错）。"""


class VideoDecodeError(RuntimeError):
    """视频**解不了**（打不开 / 没有视频轨 / 没有帧 / 帧率对不上）。"""


class PoseExtractionError(RuntimeError):
    """姿态抽取**中途失败**（解算器报错等）。"""


@dataclass(frozen=True, slots=True)
class DecodedFrame:
    """**一帧**解码结果。

    :param index: 帧序号（0 起，**解码顺序**）
    :param timestamp: 帧时间（秒）= `index / fps`
    :param timestamp_ms: 帧时间（**毫秒**，喂给 MediaPipe VIDEO 模式）
    :param image: RGB 图像（H × W × 3，uint8）
    """

    index: int
    timestamp: float
    timestamp_ms: int
    image: npt.NDArray[np.uint8]


@dataclass(frozen=True, slots=True)
class PoseFrameRecord:
    """**一帧**的姿态读数。

    :param index: 帧序号（0 起）
    :param timestamp: 帧时间（秒）
    :param timestamp_ms: 帧时间（毫秒）
    :param detected: 本帧**是否检出人**
    :param joints: 19 个关节读数（顺序 = `JOINT_NAMES`）；**`None` = 本帧没检出人**
    """

    index: int
    timestamp: float
    timestamp_ms: int
    detected: bool
    joints: JointFrame | None


def _joints_to_json(frame: JointFrame | None) -> list[dict[str, Any]]:
    """一帧的 19 个关节 → **作业侧** JSON。

    :param frame: 关节读数（`None` = 本帧**没检出人**）
    :returns: JSON 列表（每项一个关节）
    """
    if frame is None:
        return []
    return [
        {
            "name": name,
            "position": None if reading.position is None else list(reading.position),
            "confidence": reading.confidence,
            "visibility": reading.visibility,
            "presence": reading.presence,
        }
        for name, reading in zip(JOINT_NAMES, frame.joints, strict=True)
    ]


@dataclass(frozen=True, slots=True)
class PoseTrack:
    """整段视频的姿态结果。

    :param fps: **包内**帧率（整数；来自 `resolve_target_fps`）
    :param frames: 逐帧读数
    :param model_name: 用的模型档位
    :param source: 源视频路径（**仅记录**，不进素材包）
    :param model_url: 权重下载 URL（**版本化**；`None` = 本机没有那份权重）
    :param model_sha256: 权重字节的 sha256（**身份登记**；`None` = 没拿到权重）
    :param model_source: 权重字节的**来源**（`"download"` = **本次由本工具下载**
        → 字节**来自那条 URL**；`"cache"` = **缓存里已存在**（**可能是离线放入的**）
        → 字节来源**不可断言**，以 `model_sha256` 为准；`None` = 没拿到权重）
    """

    fps: int
    frames: tuple[PoseFrameRecord, ...]
    model_name: str
    source: str
    model_url: str | None = None
    model_sha256: str | None = None
    model_source: str | None = None

    @property
    def frame_count(self) -> int:
        """帧数。"""
        return len(self.frames)

    def to_job_dict(self) -> dict[str, Any]:
        """转成**作业侧**记录（`jobs/<job_id>/pose.json` 的内容）。

        ⚠️ 这份记录**不进素材包**（R7）：素材包里只留编排数据。

        :returns: 记录字典
        """
        return {
            "fps": self.fps,
            "frame_count": self.frame_count,
            "model": self.model_name,
            # 权重身份（第四十四轮 AQ4）：**当时用的哪份权重**要查得到 → URL + sha256
            "model_url": self.model_url,
            "model_sha256": self.model_sha256,
            # 权重字节的**来源**（第四十五轮 AR7）：`model_url` 只是**标称值** ——
            # **离线放入**的权重不代表字节来自那条 URL → 以 `model_sha256` 为准。
            "model_source": self.model_source,
            "source": self.source,
            "joint_names": list(JOINT_NAMES),
            "frames": [
                {
                    "index": frame.index,
                    "timestamp": frame.timestamp,
                    "timestamp_ms": frame.timestamp_ms,
                    "detected": frame.detected,
                    "joints": _joints_to_json(frame.joints),
                }
                for frame in self.frames
            ],
        }


class FrameLandmarker(Protocol):
    """**逐帧**姿态解算器（VIDEO 模式语义：按时间戳推进）。

    ⚠️ 这是一个**接缝**：生产实现是 `MediaPipeFrameLandmarker`（真 MediaPipe），
    单测可用**假实现**喂合成 landmark → **核心逻辑不必依赖真模型**。
    """

    def landmarks_at(self, image: npt.NDArray[np.uint8], timestamp_ms: int) -> Sequence[MpLandmark]:
        """解算一帧。

        :param image: RGB 图像（H × W × 3，uint8）
        :param timestamp_ms: 帧时间（毫秒，**严格递增**）
        :returns: 该帧的 33 个 landmark（**空元组** = 本帧没检出人）
        """
        ...


def model_cache_dir(explicit: Path | str | None = None) -> Path:
    """模型权重的**本机缓存目录**。

    **优先级**：显式参数 > 环境变量 `DANCETOOL_MODEL_CACHE` > `~/.cache/dancetool/models`。

    ⚠️ 默认落在**用户目录**（**不在仓库里**）→ `.task` 权重**不可能**被 `git add` 带进去
    （另见仓根 `.gitignore` 的 `*.task` 兜底）。

    :param explicit: 显式指定的缓存目录（可选）
    :returns: 缓存目录路径（**不创建**）
    """
    if explicit is not None:
        return Path(explicit)
    env_value = os.environ.get(MODEL_CACHE_ENV_VAR)
    if env_value:
        return Path(env_value)
    return Path.home() / ".cache" / "dancetool" / "models"


def model_asset_filename(name: str) -> str:
    """模型档位 → 缓存里的文件名（**带版本段**）。

    ⚠️ **为什么文件名要带版本段**（第四十四轮 **AQ4**）：缓存命中即意味着**字节来自那条 URL**
    → 作业记录里记的 `model_url` 与**实际用的字节**永远对得上（不各说各话）。
    ⚠️ 代价：旧缓存（无版本段的文件名）**不再命中** → 首次运行会重下一次权重。

    :param name: 档位（`lite` / `full` / `heavy`）
    :returns: 文件名
    :raises KeyError: 档位不存在时
    """
    if name not in MODEL_ASSET_URLS:
        raise KeyError(f"未知的模型档位：{name!r}（可选：{sorted(MODEL_ASSET_URLS)}）")
    return f"pose_landmarker_{name}_v{MODEL_VERSION}.task"


def model_file_sha256(path: Path) -> str:
    """权重文件的 **sha256**（十六进制）—— 权重身份登记用。

    :param path: 权重文件路径
    :returns: sha256（十六进制）
    :raises OSError: 读不动文件时
    """
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def resolve_model_path(
    name: str = DEFAULT_MODEL_NAME, *, cache_dir: Path | str | None = None
) -> Path | None:
    """查模型权重**是否已在缓存里**（**不联网**）。

    :param name: 档位
    :param cache_dir: 缓存目录（可选）
    :returns: 缓存里的路径；**没缓存到**时 `None`
    :raises KeyError: 档位不存在时
    """
    path = model_cache_dir(cache_dir) / model_asset_filename(name)
    return path if path.is_file() else None


def _download_model(url: str, target: Path, *, timeout: float) -> None:
    """把模型权重下载到 `target`（**先写临时文件再改名** → 不会留下半个文件）。

    :param url: 下载地址
    :param target: 目标路径
    :param timeout: 超时（秒）
    :raises ModelDownloadError: 下载失败时
    """
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_name(target.name + ".part")
    try:
        with urllib.request.urlopen(url, timeout=timeout) as response, partial.open("wb") as handle:
            shutil.copyfileobj(response, handle)
    except OSError as exc:
        partial.unlink(missing_ok=True)
        raise ModelDownloadError(f"模型权重下载失败（{url}）：{exc}") from exc
    partial.replace(target)


def ensure_model(
    name: str = DEFAULT_MODEL_NAME,
    *,
    cache_dir: Path | str | None = None,
    allow_download: bool = True,
    timeout: float = _DOWNLOAD_TIMEOUT_SECONDS,
) -> Path:
    """确保模型权重**可用**（缓存命中 → **不联网**；未命中 → 明确下载）。

    ⚠️ **下载是「阶段 ② 不联网」条款的唯一例外**（登记见 `实施方案.md` §5.5）：
    权重**只落本机缓存**，可离线复用，**不进仓库 / 不进素材包 / 不进 CDN**。

    :param name: 档位
    :param cache_dir: 缓存目录（可选）
    :param allow_download: 允许下载（`False` = **只查缓存**，缺了就报错）
    :param timeout: 下载超时（秒）
    :returns: 权重文件路径
    :raises ModelNotFoundError: 缓存未命中且**不允许下载**时
    :raises ModelDownloadError: 下载失败时
    :raises KeyError: 档位不存在时
    """
    cached = resolve_model_path(name, cache_dir=cache_dir)
    if cached is not None:
        return cached
    target = model_cache_dir(cache_dir) / model_asset_filename(name)
    if not allow_download:
        raise ModelNotFoundError(
            f"模型权重不在缓存里：{target}"
            f"（档位 {name!r}）—— 允许下载时用 ensure_model(..., allow_download=True)"
        )
    _download_model(MODEL_ASSET_URLS[name], target, timeout=timeout)
    return target


class MediaPipeFrameLandmarker:
    """真 MediaPipe 的 **VIDEO 模式**解算器。

    ⚠️ **VIDEO 模式**（`RunningMode.VIDEO`）：按**时间戳**推进，
    内部维护时序状态 → 与 IMAGE 模式**结果不同** → **别用错模式**。
    """

    def __init__(self, detector: Any, mediapipe_module: Any) -> None:
        """包装一个已建好的 MediaPipe 检测器。

        :param detector: `mediapipe.tasks.python.vision.PoseLandmarker` 实例
        :param mediapipe_module: `mediapipe` 模块（用来造 `Image`）
        """
        self._detector = detector
        self._mediapipe = mediapipe_module

    def landmarks_at(self, image: npt.NDArray[np.uint8], timestamp_ms: int) -> Sequence[MpLandmark]:
        """解算一帧（VIDEO 模式）。

        :param image: RGB 图像（H × W × 3，uint8）
        :param timestamp_ms: 帧时间（毫秒）
        :returns: 该帧的 33 个 world landmark（**空元组** = 没检出人）
        """
        mp_image = self._mediapipe.Image(
            image_format=self._mediapipe.ImageFormat.SRGB,
            data=image,
        )
        result = self._detector.detect_for_video(mp_image, timestamp_ms)
        world_landmarks = getattr(result, "pose_world_landmarks", None)
        if not world_landmarks:
            return ()
        return tuple(
            MpLandmark(
                x=float(landmark.x),
                y=float(landmark.y),
                z=float(landmark.z),
                visibility=_optional_float(getattr(landmark, "visibility", None)),
                presence=_optional_float(getattr(landmark, "presence", None)),
            )
            for landmark in world_landmarks[0]
        )

    def close(self) -> None:
        """释放底层资源。"""
        close = getattr(self._detector, "close", None)
        if callable(close):
            close()


def _optional_float(value: Any) -> float | None:
    """把「可能没给」的值转成 `float | None`。

    :param value: 原始值
    :returns: 浮点数或 `None`
    """
    if value is None:
        return None
    return float(value)


def build_mediapipe_landmarker(
    *,
    model_name: str = DEFAULT_MODEL_NAME,
    cache_dir: Path | str | None = None,
    allow_download: bool = True,
) -> MediaPipeFrameLandmarker:
    """建一个**真 MediaPipe** 的 VIDEO 模式解算器。

    :param model_name: 模型档位
    :param cache_dir: 模型缓存目录（可选）
    :param allow_download: 允许下载权重
    :returns: 解算器
    :raises PoseDependencyError: `mediapipe` 不可用时
    :raises ModelNotFoundError: 权重缺失且不允许下载时
    :raises ModelDownloadError: 权重下载失败时
    :raises PoseModelError: 权重加载失败时
    """
    asset_path = ensure_model(model_name, cache_dir=cache_dir, allow_download=allow_download)
    try:
        import mediapipe as mp
        from mediapipe.tasks.python import BaseOptions
        from mediapipe.tasks.python.vision import (
            PoseLandmarker,
            PoseLandmarkerOptions,
            RunningMode,
        )
    except ImportError as exc:
        raise PoseDependencyError(
            f"mediapipe 不可用：{exc}（本模块需要 mediapipe 的 PoseLandmarker VIDEO 模式）"
        ) from exc

    options = PoseLandmarkerOptions(
        base_options=BaseOptions(model_asset_path=str(asset_path)),
        running_mode=RunningMode.VIDEO,
        num_poses=1,
    )
    try:
        detector = PoseLandmarker.create_from_options(options)
    except Exception as exc:
        raise PoseModelError(f"MediaPipe 模型加载失败（{asset_path}）：{exc}") from exc
    return MediaPipeFrameLandmarker(detector, mp)


def _stream_rate(stream: Any) -> float | None:
    """取视频流的帧率（fps）。

    :param stream: PyAV 视频流
    :returns: 帧率；取不到时 `None`
    """
    for attribute in ("average_rate", "guessed_rate"):
        rate = getattr(stream, attribute, None)
        if rate:
            return float(rate)
    return None


def iter_decoded_frames(video_path: Path, *, fps: int) -> Iterator[DecodedFrame]:
    """用 **PyAV** 解码视频，逐帧产出 RGB 图像。

    ⚠️ **帧号 / 时间戳只在这里产生**：帧 *i* 的时间 = `i / fps` 秒 →
    与包内 `choreo.frame_count / fps` **同源**（§5.5.0）。

    :param video_path: 视频路径
    :param fps: **包内**帧率（整数 fps）
    :returns: 逐帧解码结果
    :raises VideoDecodeError: 打不开 / 没有视频轨 / 帧率对不上 / 没有帧时
    """
    import av

    try:
        container = av.open(str(video_path))
    except av.FFmpegError as exc:
        raise VideoDecodeError(f"视频打不开（{video_path}）：{exc}") from exc
    except OSError as exc:
        raise VideoDecodeError(f"视频打不开（{video_path}）：{exc}") from exc

    with container:
        if not container.streams.video:
            raise VideoDecodeError(f"视频里没有视频轨：{video_path}")
        stream = container.streams.video[0]
        rate = _stream_rate(stream)
        if rate is not None and abs(rate - fps) > _FPS_TOLERANCE:
            raise VideoDecodeError(
                f"视频帧率（{rate:.3f} fps）与包内帧率（{fps} fps）对不上：{video_path}"
                "（姿态必须跑在**转码后的代理视频**上，或传入正确的源帧率）"
            )
        stream.thread_type = "AUTO"
        decoded = 0
        for index, frame in enumerate(container.decode(stream)):
            image = frame.to_ndarray(format="rgb24")
            yield DecodedFrame(
                index=index,
                timestamp=index / fps,
                timestamp_ms=round(index * 1000 / fps),
                image=image,
            )
            decoded += 1
        if decoded == 0:
            raise VideoDecodeError(f"视频里一帧都没有：{video_path}")


def extract_pose(
    video_path: Path,
    *,
    source_fps: float,
    landmarker: FrameLandmarker | None = None,
    model_name: str = DEFAULT_MODEL_NAME,
    cache_dir: Path | str | None = None,
    allow_download: bool = True,
    workspace: Workspace | None = None,
) -> PoseTrack:
    """从视频里抽**逐帧 19 关节 + 置信度**。

    :param video_path: 视频路径（通常是 `jobs/<job_id>/proxy.mp4`）
    :param source_fps: **源**视频帧率（fps）→ 包内帧率由 `resolve_target_fps` 决定
    :param landmarker: 解算器（`None` = 现建一个真 MediaPipe 的）
    :param model_name: 模型档位
    :param cache_dir: 模型缓存目录（可选）
    :param allow_download: 允许下载权重
    :param workspace: 工作区（给了就**沿用 `store.py` 的源片守卫**）
    :returns: 姿态结果
    :raises VideoDecodeError: 解码失败时
    :raises PoseExtractionError: 解算失败时
    """
    if workspace is not None:
        assert_source_not_in_materials(video_path, workspace.materials_root)

    fps = resolve_target_fps(source_fps)
    detector = landmarker
    asset_path: Path | None
    # 权重在**本次调用之前**是否已经在缓存里（→ 决定字节来源是「下载」还是「缓存」）。
    cached_before = resolve_model_path(model_name, cache_dir=cache_dir)
    if detector is None:
        # 先把权重落定（缓存命中即不联网；未命中则明确下载）→ 下面据此登记**权重身份**。
        asset_path = ensure_model(model_name, cache_dir=cache_dir, allow_download=allow_download)
        # **本次下载的** ⇒ 字节来自那条 URL；**本来就缓存着的** ⇒ 可能是离线放入的
        # → 字节来源**不可断言**（第四十五轮 AR7）。
        model_source = "cache" if cached_before is not None else "download"
        detector = build_mediapipe_landmarker(
            model_name=model_name,
            cache_dir=cache_dir,
            allow_download=allow_download,
        )
    else:
        # 注入解算器（单测的接缝）→ 权重若在本机缓存里就登记它的身份，否则记 `None`。
        asset_path = cached_before
        model_source = "cache" if cached_before is not None else None

    model_url = MODEL_ASSET_URLS.get(model_name)
    model_sha256 = model_file_sha256(asset_path) if asset_path is not None else None

    frames: list[PoseFrameRecord] = []
    for decoded in iter_decoded_frames(video_path, fps=fps):
        try:
            landmarks = detector.landmarks_at(decoded.image, decoded.timestamp_ms)
        except Exception as exc:
            raise PoseExtractionError(
                f"第 {decoded.index} 帧姿态解算失败（t = {decoded.timestamp:.3f} s）：{exc}"
            ) from exc
        if not landmarks:
            frames.append(
                PoseFrameRecord(
                    index=decoded.index,
                    timestamp=decoded.timestamp,
                    timestamp_ms=decoded.timestamp_ms,
                    detected=False,
                    joints=None,
                )
            )
            continue
        frames.append(
            PoseFrameRecord(
                index=decoded.index,
                timestamp=decoded.timestamp,
                timestamp_ms=decoded.timestamp_ms,
                detected=True,
                joints=map_frame(landmarks),
            )
        )

    return PoseTrack(
        fps=fps,
        frames=tuple(frames),
        model_name=model_name,
        source=str(video_path),
        model_url=model_url,
        model_sha256=model_sha256,
        model_source=model_source,
    )


def write_pose_job(*, workspace: Workspace, job_id: str, track: PoseTrack) -> Path:
    """把姿态结果写进 `jobs/<job_id>/pose.json`（**作业侧**记录）。

    ⚠️ 这份记录**不进素材包**（R7 / §5.5）：素材包里只留编排数据。

    :param workspace: 工作区
    :param job_id: 作业 id
    :param track: 姿态结果
    :returns: 记录文件路径
    """
    validate_job_id(job_id)
    workspace.ensure_layout()
    workspace.ensure_job(job_id)
    path = workspace.job_file(job_id, "pose.json")
    path.write_text(
        json.dumps(track.to_job_dict(), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    return path
