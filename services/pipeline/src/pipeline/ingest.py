"""导入 / 转码 / 原片处置 / 机位选择（阶段 ② · T11 · `pipeline/ingest.py`）。

对应方案 §5.5 的 **① 导入**（「链接下载 / 本地拷贝 → 统一转码（H.264, 720p，帧率按 §5.5.0）」）
与实施计划 §5.3 的「① 导入（ingest）」。

**本模块的四条可测口径**：

1. **帧率策略**（方案 §5.5.0；**纯函数** `resolve_target_fps`；**产出整数**）：

   | 源视频帧率 | 包内 `choreo.fps`（**整数**） | 说明 |
   |---|---|---|
   | ≥ 50 fps | 60 | K-pop 快速脚步必须保留 |
   | 25 ≤ fps < 50 | 最近整数（29.97 → 30 / 40 → 40） | 只取整，**不改档** |
   | fps < 25 | 最近整数（23.976 → 24 / 24.9 → 25） | 不插帧 |

   ⚠️ **目标帧率必须是整数**（审计 **AM2 · P2**）：`choreo.fps` 是**整数契约**
   （schema：`{"type": "integer"}`；Pydantic：`int`）→ 源帧率非整数时**取整**。
   **取整不产生漂移**：转码由 ffmpeg 的 `fps=` 滤镜**重采样**到目标帧率 →
   **代理视频本身就是该帧率**，包与视频**同源**（**不是**「拉伸时间轴」）。
   ⚠️ **25 ~ 50 fps 的空档**（29.97 / 40 / 48 等）→ **归「原样」档**：
   §5.5.0 只在「≥ 50」一档规定了改动，其余各档都是「原样」；
   把空档也判成「原样」是**唯一不引入无意义转帧**的读法（**只取整、不改档**）。

2. **机位选择 = `stage_rotation`**（`AGENTS.md` §3.1）：取值 = **镜头相对舞台前方的方位角**
   （俯视逆时针为正）。⚠️ 档位名一律写「**舞者左侧 / 舞者右侧**」——
   **「舞台左侧 / 舞台右侧」**最自然被读成**观众视角**的左 / 右（= 舞者右手边 / 左手边），
   与本定义**正好相反**，读反则 8 点方位整体差 180° **且不报错**。

3. **不静默降级**：ffmpeg 缺失 / 转码失败 → **明确抛错**
   （`FfmpegNotFoundError` / `TranscodeError`）。
   ffmpeg 的位置**可配置 / 可发现**（显式参数 > 环境变量 `DANCETOOL_FFMPEG` > PATH），
   **代码里不写死任何机器绝对路径**。

4. **原片不进素材包**：本模块只往 `jobs/<job_id>/` 写东西；原片在**转码成功后**按
   `pipeline/store.py` 的口径处置（默认**用完即删**）。

**导入产物** = 转码后的 `jobs/<job_id>/proxy.mp4` + `jobs/<job_id>/ingest.json`
（导入元数据：来源类型 / 源 URL / 源 fps / 目标 fps / `stage_rotation` / 获取日期 / 本地路径 /
原片处置留痕），供后续步骤（节拍 / 姿态 / 组装）消费。
"""

from __future__ import annotations

import json
import math
import os
import shutil
import subprocess
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Final

from pipeline.source_kinds import SOURCE_KINDS
from pipeline.store import (
    DisposalRecord,
    OriginalRetentionPolicy,
    Workspace,
    assert_source_not_in_materials,
    assert_workspace_invariants,
    dispose_original,
    validate_job_id,
)

__all__ = [
    "HIGH_FPS_TARGET",
    "HIGH_FPS_THRESHOLD",
    "PROXY_FILENAME",
    "SOURCE_KINDS",
    "STAGE_ROTATION_PRESETS",
    "FfmpegNotFoundError",
    "IngestMetadata",
    "IngestResult",
    "SourceFetchError",
    "SourceSpec",
    "StageRotationPreset",
    "TranscodeError",
    "build_transcode_argv",
    "ingest",
    "normalize_angle",
    "resolve_stage_rotation",
    "resolve_target_fps",
    "run_ffmpeg",
    "stage_rotation_preset",
    "validate_stage_rotation",
]

#: ffmpeg 的环境变量名（**唯一**的可配置入口；不写死机器路径）。
FFMPEG_ENV_VAR: Final[str] = "DANCETOOL_FFMPEG"
#: ffprobe 的环境变量名。
FFPROBE_ENV_VAR: Final[str] = "DANCETOOL_FFPROBE"

#: 转码输出的高度（720p，方案 §5.5 的「统一转码」）。
TARGET_HEIGHT: Final[int] = 720
#: 转码的 CRF（实施计划 §5.3：`crf=18`）。
TARGET_CRF: Final[str] = "18"
#: 源帧率 ≥ 此值 → 包内 60 fps（方案 §5.5.0）。
HIGH_FPS_THRESHOLD: Final[float] = 50.0
#: 高帧率源统一转成的包内帧率（方案 §5.5.0；**整数** —— `choreo.fps` 是整数契约）。
HIGH_FPS_TARGET: Final[int] = 60
#: **代理视频的文件名**（落在 `jobs/<job_id>/` 下 · 方案 §5.3）。
#:
#: ⚠️ **唯一出处**：写入侧（这里）与读取侧（`tool-api` 的编辑台代理视频端点）
#:   **必须**是同一个文件名 → 两处各写一份字面量 → 改名时**读取侧静默 404**
#:   （界面只显示「源视频不可用」，**不报错**）→ 所以立成常量、由两侧共同引用。
PROXY_FILENAME: Final[str] = "proxy.mp4"


class FfmpegNotFoundError(RuntimeError):
    """ffmpeg / ffprobe **找不到**（缺失即报错，**不静默降级**）。"""


class TranscodeError(RuntimeError):
    """转码**失败**（ffmpeg 退出码非 0 / 超时）。"""


class SourceFetchError(RuntimeError):
    """来源**取不到**（下载失败 / 本地文件不存在）。"""


@dataclass(frozen=True)
class StageRotationPreset:
    """机位档位 → `stage_rotation`（弧度）。

    :param key: 档位标识（ASCII，供 UI / API 用）
    :param label: 档位中文名（**必须**写「舞者左侧 / 舞者右侧」）
    :param radians: `stage_rotation`（弧度，俯视逆时针为正）
    """

    key: str
    label: str
    radians: float


#: 四个机位档位（方案 §3.1 的四行表 + 实施计划 §5.3 的「4 档选择器 + 自定义角度」）。
#:
#: ⚠️ **档位名的措辞是红线**：一律「**舞者**左侧 / 舞者**右侧**」，
#: **禁止**「舞台左侧 / 舞台右侧」（会被读成观众视角 → 8 点方位整体差 180° 且不报错）。
STAGE_ROTATION_PRESETS: Final[tuple[StageRotationPreset, ...]] = (
    StageRotationPreset("front", "正面机位（镜头在舞台正前方）", 0.0),
    StageRotationPreset("dancer_left", "舞者左侧机位（镜头在舞者左手边）", math.pi / 2),
    StageRotationPreset("back", "背面机位（镜头在舞台正后方）", math.pi),
    StageRotationPreset("dancer_right", "舞者右侧机位（镜头在舞者右手边）", -math.pi / 2),
)


def stage_rotation_preset(key: str) -> StageRotationPreset:
    """按档位标识取档位。

    :param key: 档位标识（`front` / `dancer_left` / `back` / `dancer_right`）
    :returns: 档位
    :raises KeyError: 标识不存在时
    """
    for preset in STAGE_ROTATION_PRESETS:
        if preset.key == key:
            return preset
    raise KeyError(f"未知的机位档位：{key!r}")


def normalize_angle(radians: float) -> float:
    """把角度规约到 `(-π, π]`（旋转等价类：相差 2π 是同一个朝向）。

    :param radians: 角度（弧度）
    :returns: 规约后的角度
    :raises ValueError: 不是有限数时
    """
    value = float(radians)
    if not math.isfinite(value):
        raise ValueError(f"角度必须是有限数：{radians!r}")
    wrapped = (value + math.pi) % (2 * math.pi) - math.pi
    if wrapped == -math.pi:
        return math.pi
    return wrapped


#: `stage_rotation` 的**取值域**（弧度）：一整圈。
#: ⚠️ 超出 ±2π 的入参**一定是上游传错了量纲**（例如把「毫秒」当弧度）→ **报错**，不静默规约。
STAGE_ROTATION_LIMIT: Final[float] = 2 * math.pi


def validate_stage_rotation(radians: float) -> float:
    """校验并规约 `stage_rotation`（弧度）—— **编排路径的唯一入口校验**。

    ⚠️ **为什么编排路径也要校验**（审计 **AM6 · P3**）：
    `resolve_stage_rotation()` 的非有限数校验**只覆盖「走档位 / 自定义角度那个函数」的调用方**；
    `ingest()` 收的是**裸浮点数** → `NaN` 能直达 `ingest.json` →
    Python 的 `json.loads` 接受（宽松）而 **JS 的 `JSON.parse` 直接崩**（几层各说各话），
    再往后还会把 `NaN` 带进坐标 / 朝向计算。

    :param radians: 机位角（弧度，俯视逆时针为正）
    :returns: 规约到 `(-π, π]` 的角度
    :raises ValueError: 非有限数（NaN / ±inf）/ 超出取值域（|radians| > 2π）时
    """
    value = float(radians)
    if not math.isfinite(value):
        raise ValueError(f"机位角必须是有限数：{radians!r}")
    if abs(value) > STAGE_ROTATION_LIMIT:
        raise ValueError(
            f"机位角超出取值域（±2π = ±{STAGE_ROTATION_LIMIT:.6f} 弧度）：{radians!r}"
            "（多半是把毫秒 / 度当成了弧度）"
        )
    return normalize_angle(value)


def resolve_stage_rotation(preset: str | None = None, custom_radians: float | None = None) -> float:
    """机位选择 → `stage_rotation`（弧度）。

    **档位与自定义角度二选一**（都给或都不给 → 报错，避免「两个真相源」）。

    :param preset: 档位标识（见 `STAGE_ROTATION_PRESETS`）
    :param custom_radians: 自定义角度（斜侧机位）
    :returns: `stage_rotation`（弧度，俯视逆时针为正）
    :raises ValueError: 参数组合非法 / 自定义角度非有限数或越界时
    :raises KeyError: 档位标识不存在时
    """
    if (preset is None) == (custom_radians is None):
        raise ValueError("机位必须二选一：给出档位（preset）或自定义角度（custom_radians）")
    if preset is not None:
        return stage_rotation_preset(preset).radians
    assert custom_radians is not None
    return validate_stage_rotation(custom_radians)


def resolve_target_fps(source_fps: float) -> int:
    """源帧率 → 包内帧率（方案 §5.5.0；**纯函数**；**产出整数**）。

    | 源视频帧率 | 包内 `choreo.fps`（**整数**） |
    |---|---|
    | ≥ 50 fps | 60 |
    | 25 ≤ fps < 50 | 最近整数（29.97 → 30 / 40 → 40 / 48 → 48） |
    | fps < 25 | 最近整数（23.976 → 24 / 24.9 → 25） |

    ⚠️ **目标帧率必须是整数**（审计 AM2 · P2）：`choreo.fps` 是**整数契约**
    （schema：`{"type": "integer", "minimum": 1, "maximum": 240}`；
    生成的 Pydantic 模型同样要求 `int`）→ 源帧率非整数时**取整**（四舍五入到最近整数）。
    **取整不产生漂移**：转码由 ffmpeg 的 `fps=` 滤镜**重采样**到目标帧率 →
    **代理视频本身就是该帧率**，包与视频**同源**（**不是**「拉伸时间轴」）。

    ⚠️ **25 ~ 50 fps 的空档**（29.97 / 40 / 48…）**归「原样」档**：
    方案 §5.5.0 只在「≥ 50」一档规定了改动（→ 60），其余各档都是「原样」
    → 把空档也判成「原样」是**唯一不引入无意义转帧**的读法（只取整、不改档）。

    :param source_fps: 源帧率（fps）
    :returns: 包内帧率（**整数**，fps）
    :raises ValueError: 帧率非正数 / 非有限数时
    """
    value = float(source_fps)
    if not math.isfinite(value) or value <= 0:
        raise ValueError(f"源帧率必须是正数：{source_fps!r}")
    if value >= HIGH_FPS_THRESHOLD:
        return HIGH_FPS_TARGET
    return _round_to_int(value)


def _round_to_int(value: float) -> int:
    """四舍五入到**最近整数**（**0.5 向上**，不用 Python 的「银行家舍入」）。

    ⚠️ **为什么不用 `round()`**：Python 的 `round()` 是**银行家舍入**
    （`round(0.5) == 0`、`round(1.5) == 2`）→ 同一个「四舍五入」在两处实现会**差一档**
    → 「源 24.5 → 24 / 25」这种边界在不同机器上不一致 → **跨机器不可复现**。

    :param value: 待取整的数（**必须已是正有限数**）
    :returns: 最近整数
    """
    return math.floor(value + 0.5)


def _format_fps(value: int) -> str:
    """把帧率格式化成 ffmpeg 能吃的字符串（**整数**，不带小数点）。

    :param value: 帧率（整数 fps）
    :returns: 字符串
    """
    return str(int(value))


def build_transcode_argv(
    *,
    ffmpeg: Path | str,
    source: Path,
    target: Path,
    target_fps: int,
) -> list[str]:
    """构造转码命令（**纯函数**：只返回 argv，不执行）。

    规格（实施计划 §5.3）：`scale=-2:720` + `libx264` + `crf=18` + `-an`（无声），
    帧率按方案 §5.5.0；额外补 `-pix_fmt yuv420p`（浏览器兼容）。

    :param ffmpeg: ffmpeg 可执行文件路径
    :param source: 源片路径
    :param target: 输出路径（`proxy.mp4`）
    :param target_fps: 目标帧率（**整数** fps —— 方案 §5.5.0）
    :returns: argv 列表（可直接交给 `subprocess`）
    """
    return [
        str(ffmpeg),
        "-hide_banner",
        "-nostdin",
        "-y",
        "-i",
        str(source),
        "-vf",
        f"scale=-2:{TARGET_HEIGHT},fps={_format_fps(target_fps)}",
        "-c:v",
        "libx264",
        "-crf",
        TARGET_CRF,
        "-preset",
        "medium",
        "-pix_fmt",
        "yuv420p",
        "-an",
        str(target),
    ]


def resolve_binary(
    name: str,
    *,
    explicit: Path | str | None = None,
    env_var: str | None = None,
) -> Path:
    """发现外部可执行文件（ffmpeg / ffprobe）。

    **优先级**：显式参数 > 环境变量 > PATH。
    ⚠️ 显式参数与环境变量是**权威**的：给了但**指不到文件** → **直接报错**
    （不静默回退到 PATH —— 否则「我明明指定了却跑的是另一个」且**不报错**）。

    :param name: 可执行文件名（如 `ffmpeg`）
    :param explicit: 显式路径（可选）
    :param env_var: 环境变量名（可选）
    :returns: 可执行文件路径
    :raises FfmpegNotFoundError: 找不到时
    """
    tried: list[str] = []
    if explicit is not None:
        candidate = Path(explicit)
        tried.append(str(candidate))
        if candidate.is_file():
            return candidate
        raise FfmpegNotFoundError(f"{name} 不存在：{candidate}（显式指定，**不回退**到 PATH）")
    if env_var is not None:
        env_value = os.environ.get(env_var)
        if env_value:
            candidate = Path(env_value)
            tried.append(f"{env_var}={env_value}")
            if candidate.is_file():
                return candidate
            raise FfmpegNotFoundError(
                f"{name} 不存在：{candidate}（由 {env_var} 指定，**不回退**到 PATH）"
            )
    found = shutil.which(name)
    if found:
        return Path(found)
    tried.append(f"PATH 里的 {name}")
    raise FfmpegNotFoundError(f"找不到 {name}（已试：{'、'.join(tried)}）")


def resolve_ffmpeg_path(explicit: Path | str | None = None) -> Path:
    """发现 ffmpeg（显式参数 > `DANCETOOL_FFMPEG` > PATH）。

    :param explicit: 显式路径（可选）
    :returns: ffmpeg 路径
    :raises FfmpegNotFoundError: 找不到时
    """
    return resolve_binary("ffmpeg", explicit=explicit, env_var=FFMPEG_ENV_VAR)


def run_ffmpeg(argv: list[str], *, timeout: float | None = None) -> str:
    """执行 ffmpeg 命令（**执行与构造分离**：构造见 `build_transcode_argv`）。

    :param argv: 命令行
    :param timeout: 超时秒数（可选）
    :returns: ffmpeg 的 stderr（成功时通常是一些统计信息）
    :raises FfmpegNotFoundError: 可执行文件不存在时
    :raises TranscodeError: 退出码非 0 或超时
    """
    try:
        completed = subprocess.run(
            argv,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
        )
    except FileNotFoundError as exc:
        raise FfmpegNotFoundError(f"可执行文件不存在：{argv[0] if argv else '<空命令>'}") from exc
    except subprocess.TimeoutExpired as exc:
        raise TranscodeError(f"ffmpeg 超时（{timeout} 秒）") from exc
    if completed.returncode != 0:
        tail = (completed.stderr or "").strip().splitlines()[-12:]
        detail = "\n".join(tail)
        raise TranscodeError(f"ffmpeg 退出码 {completed.returncode}：\n{detail}")
    return completed.stderr or ""


@dataclass(frozen=True)
class SourceSpec:
    """导入来源。

    :param kind: `url`（链接）/ `local`（本地文件）
    :param value: URL 或本地路径
    """

    kind: str
    value: str

    def __post_init__(self) -> None:
        # ⚠️ **从取值机派生**（审计 **BL1** · **P3**）：**不许**在这里另写一份字面量
        # → 改口径只改 `pipeline.source_kinds.SOURCE_KINDS` **一处**。
        if self.kind not in SOURCE_KINDS:
            allowed = " / ".join(SOURCE_KINDS)
            raise ValueError(f"来源类型只能是 {allowed}：{self.kind!r}")
        if self.kind == "url" and not self.value.startswith(("http://", "https://", "file://")):
            raise ValueError(f"只接受 http / https / file 链接：{self.value!r}")

    @classmethod
    def url(cls, value: str) -> SourceSpec:
        """构造一个链接来源。

        :param value: URL
        :returns: 来源
        """
        return cls(kind="url", value=value)

    @classmethod
    def local(cls, value: Path | str) -> SourceSpec:
        """构造一个本地文件来源。

        :param value: 本地路径
        :returns: 来源
        """
        return cls(kind="local", value=str(value))


def download_file(
    url: str,
    dest: Path,
    *,
    opener: Callable[[str], Any] | None = None,
    timeout: float = 60.0,
) -> Path:
    """下载一个直链到本地（**可注入 opener**，单测因此**不联网**）。

    :param url: URL
    :param dest: 目标文件
    :param opener: 打开 URL 的可调用对象（**默认** `urllib.request.urlopen`；
        测试注入假下载器 → **不联网**）
    :param timeout: 超时秒数
    :returns: 目标文件路径
    :raises SourceFetchError: 下载失败时
    """
    if opener is None:
        opener = urllib.request.urlopen
    dest.parent.mkdir(parents=True, exist_ok=True)
    try:
        response = opener(url)
    except OSError as exc:
        raise SourceFetchError(f"下载失败：{url}（{exc}）") from exc
    try:
        data = response.read()
    except OSError as exc:
        raise SourceFetchError(f"下载失败：{url}（{exc}）") from exc
    finally:
        close = getattr(response, "close", None)
        if callable(close):
            close()
    dest.write_bytes(data)
    return dest


def acquire_source(
    workspace: Workspace,
    job_id: str,
    source: SourceSpec,
    *,
    filename: str = "source.mp4",
    opener: Callable[[str], Any] | None = None,
) -> Path:
    """取得源片，落到 `jobs/<job_id>/`（**本地拷贝** 或 **链接下载**）。

    :param workspace: 工作区
    :param job_id: 作业 id
    :param source: 来源
    :param filename: 落盘文件名（默认 `source.mp4`，方案 §5.3 的作业目录布局）
    :param opener: 下载器（可注入 → 单测不联网）
    :returns: 源片路径
    :raises SourceFetchError: 取不到时
    """
    validate_job_id(job_id)
    workspace.ensure_job(job_id)
    dest = workspace.job_file(job_id, filename)
    if source.kind == "local":
        origin = Path(source.value)
        if not origin.is_file():
            raise SourceFetchError(f"本地来源不存在：{origin}")
        if origin.resolve() == dest.resolve():
            raise SourceFetchError(f"来源与目标相同（无法拷贝到自身）：{origin}")
        shutil.copy2(origin, dest)
        return dest
    return download_file(source.value, dest, opener=opener)


def transcode_to_proxy(
    workspace: Workspace,
    job_id: str,
    source_path: Path,
    *,
    source_fps: float,
    ffmpeg: Path | str | None = None,
    timeout: float | None = None,
    runner: Callable[[list[str]], str] | None = None,
) -> tuple[Path, int]:
    """统一转码：H.264 + 720p + 帧率按 §5.5.0 → `jobs/<job_id>/proxy.mp4`。

    :param workspace: 工作区
    :param job_id: 作业 id
    :param source_path: 源片路径
    :param source_fps: 源帧率（fps）
    :param ffmpeg: ffmpeg 路径（**可配置 / 可发现**；`None` → 自动发现）
    :param timeout: ffmpeg 超时秒数（可选）
    :param runner: ffmpeg 执行器（**可注入**；`None` → `run_ffmpeg`）—— 单测据此**不依赖真 ffmpeg**
    :returns: `(代理视频路径, 目标帧率（**整数** fps）)`
    :raises FfmpegNotFoundError: ffmpeg 找不到时
    :raises TranscodeError: 转码失败时
    """
    target_fps = resolve_target_fps(source_fps)
    ffmpeg_path = resolve_ffmpeg_path(ffmpeg)
    proxy = workspace.job_file(job_id, PROXY_FILENAME)
    argv = build_transcode_argv(
        ffmpeg=ffmpeg_path, source=source_path, target=proxy, target_fps=target_fps
    )
    execute = run_ffmpeg if runner is None else runner
    execute(argv)
    return proxy, target_fps


@dataclass(frozen=True)
class IngestMetadata:
    """导入元数据（落盘为 `jobs/<job_id>/ingest.json`）。

    :param job_id: 作业 id
    :param material_id: 关联的素材 id（可空 —— 素材可能尚未登记）
    :param source_kind: `url` / `local`
    :param source_url: 源 URL（`local` 时为 `None`）
    :param source_path: 源本地路径（`url` 时为 `None`）
    :param source_fps: 源帧率（fps，**原样记录**，可以是 29.97 这类非整数）
    :param target_fps: 包内帧率（**整数** fps —— 方案 §5.5.0 / 审计 AM2）
    :param stage_rotation: 机位角（弧度，俯视逆时针为正）
    :param stage_rotation_preset: 机位档位标识（自定义角度时为 `None`）
    :param acquired_at: 获取日期（ISO 8601，UTC）
    :param proxy_path: 转码产物路径
    :param original_disposal: 原片处置留痕
    """

    job_id: str
    material_id: str | None
    source_kind: str
    source_url: str | None
    source_path: str | None
    source_fps: float
    target_fps: int
    stage_rotation: float
    stage_rotation_preset: str | None
    acquired_at: str
    proxy_path: str
    original_disposal: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        """转成可 JSON 序列化的字典。

        :returns: 字典
        """
        return {
            "job_id": self.job_id,
            "material_id": self.material_id,
            "source_kind": self.source_kind,
            "source_url": self.source_url,
            "source_path": self.source_path,
            "source_fps": self.source_fps,
            "target_fps": int(self.target_fps),
            "stage_rotation": self.stage_rotation,
            "stage_rotation_preset": self.stage_rotation_preset,
            "acquired_at": self.acquired_at,
            "proxy_path": self.proxy_path,
            "original_disposal": self.original_disposal,
        }


@dataclass(frozen=True)
class IngestResult:
    """一次导入的结果。

    :param metadata: 导入元数据
    :param proxy_path: 转码产物路径
    :param disposal: 原片处置留痕
    """

    metadata: IngestMetadata
    proxy_path: Path
    disposal: DisposalRecord


def ingest(
    *,
    workspace: Workspace,
    job_id: str,
    source: SourceSpec,
    source_fps: float,
    stage_rotation: float,
    material_id: str | None = None,
    stage_rotation_preset: str | None = None,
    policy: OriginalRetentionPolicy = OriginalRetentionPolicy.DELETE,
    ffmpeg: Path | str | None = None,
    opener: Callable[[str], Any] | None = None,
    actor: str = "tool",
    now: datetime | None = None,
    timeout: float | None = None,
    runner: Callable[[list[str]], str] | None = None,
) -> IngestResult:
    """完整导入：取源片 → 统一转码 → **处置原片** → 写导入元数据。

    ⚠️ **顺序不可颠倒**：**转码失败时原片一律保留**（不删）——
    否则失败一次就再也回不到源片。

    ⚠️ **红线守卫在这里执行**（审计 **AM1 · P2** / **AN1 · P2**）：守卫此前**只有测试在调**
    → §6「源片绝不进 `materials/`」在**生产路径上没有牙**。现在本编排路径**真的调用**它们：
    ① **开工前**查 `materials/` 里没有视频（**后缀或文件头**判据）、没有无法判定的文件
    （**「无法判定 ⇒ 拒绝放行」**）、`jobs/` 里没有 `license/`（**fail fast**，
    不把源片拷进来才发现）；② **拷贝之前**查**源片的原始路径**（用户给的那个路径）
    **不在** `materials/` 里 —— ⚠️ **不是**查「我们自己将要写出去的那个路径」
    （那个路径由 `job_file()` 构造 → **必然**在 `jobs/` 下 → **恒真**，审计 AN1）；
    ②' **拷贝之后**查落点（**防御性冗余**：万一路径构造被改坏时兜住）；
    ③ **转码后**查代理视频也不在 `materials/` 里（同样是**防御性冗余**）；
    ④ **收工时**再查一遍（**后置条件**：这一遍查的是「我们自己的产物没跑错地方」）。

    :param workspace: 工作区
    :param job_id: 作业 id
    :param source: 来源（链接 / 本地文件）
    :param source_fps: 源帧率（fps）
    :param stage_rotation: 机位角（弧度，**必须是有限数且在 ±2π 内** —— 审计 AM6）
    :param material_id: 关联素材 id（可选）
    :param stage_rotation_preset: 机位档位标识（可选）
    :param policy: 原片处置口径
    :param ffmpeg: ffmpeg 路径（可选 → 自动发现）
    :param opener: 下载器（可注入 → 单测不联网）
    :param actor: 谁做的（写进处置留痕）
    :param now: 获取日期（可注入 → 单测可复现）
    :param timeout: ffmpeg 超时秒数（可选）
    :param runner: ffmpeg 执行器（**可注入**；`None` → `run_ffmpeg`）
    :returns: 导入结果
    :raises ValueError: `stage_rotation` 非有限数 / 越界时
    :raises FfmpegNotFoundError: ffmpeg 找不到时
    :raises TranscodeError: 转码失败时
    :raises SourceFetchError: 取不到源片时
    :raises SourceLeakError: 源片 / 代理视频落在 `materials/` 里时（红线 §6）
    :raises LicensePlacementError: `jobs/` 里出现 `license/` 目录时
    """
    validate_job_id(job_id)
    # ⚠️ **先校验机位角**（审计 AM6）：否则 `NaN` 会直达 `ingest.json`
    #   → Python 的 `json.loads` 接受、**JS 的 `JSON.parse` 直接崩**（几层各说各话）。
    stage_rotation_value = validate_stage_rotation(stage_rotation)
    workspace.ensure_layout()
    workspace.ensure_job(job_id)
    # ⚠️ **红线守卫 ①（开工前）**：fail fast —— 不把源片拷进来才发现 materials/ 已被污染。
    assert_workspace_invariants(workspace)

    # ⚠️ **红线守卫 ②（开工前 · 源片的原始路径）**：检**用户给的那个路径** ——
    #   **不是**「我们自己将要写出去的那个路径」（后者由 `workspace.job_file()` 构造
    #   → **结构上必然**在 `jobs/` 下 → **恒真**，审计 **AN1 · P2**）。
    #   「源片本来就在 `materials/` 里」这件事，**必须在拷贝之前**发现。
    if source.kind == "local":
        assert_source_not_in_materials(Path(source.value), workspace.materials_root)

    source_path = acquire_source(workspace, job_id, source, opener=opener)
    # ⚠️ **红线守卫 ②'（落点 · 防御性冗余）**：拷贝的落点由 `job_file()` 构造 → 必然在 `jobs/` 下；
    #   保留它是为了「万一路径构造被改坏」时仍能兜住（审计 AN1：③ 标注为**防御性冗余**）。
    assert_source_not_in_materials(source_path, workspace.materials_root)
    proxy_path, target_fps = transcode_to_proxy(
        workspace,
        job_id,
        source_path,
        source_fps=source_fps,
        ffmpeg=ffmpeg,
        timeout=timeout,
        runner=runner,
    )
    # ⚠️ **红线守卫 ③（转码后）**：代理视频同样不得落在 `materials/` 里。
    assert_source_not_in_materials(proxy_path, workspace.materials_root)
    disposal = dispose_original(
        source_path,
        workspace=workspace,
        job_id=job_id,
        policy=policy,
        actor=actor,
        now=now,
    )
    acquired_at = (now or datetime.now(UTC)).astimezone(UTC).isoformat(timespec="seconds")
    metadata = IngestMetadata(
        job_id=job_id,
        material_id=material_id,
        source_kind=source.kind,
        source_url=source.value if source.kind == "url" else None,
        source_path=source.value if source.kind == "local" else None,
        source_fps=float(source_fps),
        target_fps=target_fps,
        stage_rotation=stage_rotation_value,
        stage_rotation_preset=stage_rotation_preset,
        acquired_at=acquired_at,
        proxy_path=str(proxy_path),
        original_disposal=disposal.to_dict(),
    )
    metadata_path = workspace.job_file(job_id, "ingest.json")
    metadata_path.write_text(
        json.dumps(metadata.to_dict(), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    # ⚠️ **红线守卫 ④（收工时 · 后置条件）**：我们自己的产物没跑错地方。
    assert_workspace_invariants(workspace)
    return IngestResult(metadata=metadata, proxy_path=proxy_path, disposal=disposal)
