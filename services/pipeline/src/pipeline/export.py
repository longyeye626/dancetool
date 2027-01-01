"""**导出那一格**（实施计划 **§11** · 阶段 ⑧）的**产物计划**。

⚠️ **产物落点 = `workspace/staging/<material_id>/`**（计划 §5.3 + §11.5）
→ **不是** `materials/<id>/`（那是**发布后**的形态）。
→ 导出产物**待人工确认后 publish**（发布属 **T28** · 本棒**不碰**）。

⚠️ **这一份是「导出产出哪些文件」的**唯一真相源**（Python 侧）
→ `tool_worker` 的**产物登记**（`job_files`）与**断点续跑判据**都按它
→ 改这里 → 登记与判据**同时**变（不会分叉成两份）。
→ ⚠️ **前端那一份**（`tool-web/src/export/plan.ts` 的文件名）由**跨层用例**逐条核对
（**两份不许分叉**）。

⚠️ **规格来源**（逐条对着做）：

* **R7**：视频**无音频**（ffmpeg 参数里的 `-an`）；
* **R14**：**双版本** 16:9 + 9:16；
* **R15**：视频里**只烧画面**（标记 / 高亮 / 队形图**不烧**）；
* **§11.2**：**必须**走共享渲染器（**不许**另写一套离屏渲染）。
"""

from __future__ import annotations

from pathlib import Path
from typing import Final

from pipeline.store import Workspace

__all__ = [
    "EXPORT_ARTIFACTS",
    "EXPORT_ASPECT_ORDER",
    "EXPORT_ASPECT_SIZES",
    "EXPORT_COVER_FILENAME",
    "EXPORT_FORMATION_FILENAME",
    "EXPORT_VIDEO_FILENAMES",
    "delete_export_artifacts",
    "export_artifact_paths",
    "export_run_stamp_path",
    "export_staging_dir",
    "find_stale_export_artifacts",
    "touch_export_run_stamp",
]

#: **两个版本的顺序**（导出顺序）。
EXPORT_ASPECT_ORDER: Final[tuple[str, ...]] = ("16:9", "9:16")

#: **两个版本的尺寸**（**像素** · 计划 §11.2：16:9 → 1920×1080 · 9:16 → 1080×1920）。
EXPORT_ASPECT_SIZES: Final[dict[str, tuple[int, int]]] = {
    "16:9": (1920, 1080),
    "9:16": (1080, 1920),
}

#: **两个版本的视频文件名**（R14 的双版本）。
EXPORT_VIDEO_FILENAMES: Final[dict[str, str]] = {
    "16:9": "landscape.mp4",
    "9:16": "portrait.mp4",
}

#: **队形图**的文件名（§11.3 · 计划 §9.3 的**共享层** `drawFormation`）。
EXPORT_FORMATION_FILENAME: Final[str] = "formation.png"

#: **封面**的文件名（§11.4）。
EXPORT_COVER_FILENAME: Final[str] = "cover.jpg"

#: **导出这一格产出哪些文件**（类别 → 文件名）。
#:
#: ⚠️ **类别名 = `job_files` 的 `kind`**（登记与断点续跑判据都按它）
#: → **反查表**（`tool_worker.handlers.ARTIFACT_HANDLERS`）从这一份派生
#: → 「产物 → 产出它的那一格」**查得到**（审计 **CA3** 的硬条件）。
EXPORT_ARTIFACTS: Final[tuple[tuple[str, str], ...]] = (
    ("landscape_video", EXPORT_VIDEO_FILENAMES["16:9"]),
    ("portrait_video", EXPORT_VIDEO_FILENAMES["9:16"]),
    ("formation", EXPORT_FORMATION_FILENAME),
    ("cover", EXPORT_COVER_FILENAME),
)


def export_staging_dir(workspace: Workspace, material_id: str) -> Path:
    """**导出产物的落点** = `staging/<material_id>/`（**纯函数**）。

    ⚠️ **不是 `materials/<id>/`**（那是**发布后**的形态）→ 导出**不碰**素材目录。

    :param workspace: 工作区
    :param material_id: 素材 id
    :returns: 目录路径（不创建）
    """
    return workspace.staging_root / material_id


def export_artifact_paths(
    workspace: Workspace,
    material_id: str,
) -> tuple[tuple[str, Path], ...]:
    """**导出这一格的产物路径**（类别 → 路径）。

    :param workspace: 工作区
    :param material_id: 素材 id
    :returns: （类别 · 路径）元组
    """
    base = export_staging_dir(workspace, material_id)
    return tuple((kind, base / filename) for kind, filename in EXPORT_ARTIFACTS)


def export_run_stamp_path(workspace: Workspace, job_id: str) -> Path:
    """「**本次导出开始**」的戳文件（**落在专用临时目录** · **不进产物目录**）。

    ⚠️ **为什么要有它**（审计 **CC1 · P1**）：导出产物**已存在**时（重导出）
    → ffmpeg 拒覆盖 → **旧产物冒充新产物** → 素材状态位被推进到 `exported`
    而内容根本没重导（**不报错**）→ 「四件产物齐全」这条判据**抓不到**。
    → 判据改成「产物**是不是本次导出的**」→ 需要一个「本次导出开始」的**参照时刻**。

    ⚠️ **为什么落在 `.tmp/`**：产物目录**只许有那四件**（审计 T27 的 T7 判据）
    → 戳**不许**落进产物目录；作业目录也**不许**留东西（审计 BF5）。

    :param workspace: 工作区
    :param job_id: 作业 id
    :returns: 戳文件路径
    """
    return workspace.tmp_root / f"export_run_{job_id}.stamp"


def touch_export_run_stamp(workspace: Workspace, job_id: str) -> Path:
    """写下「**本次导出开始**」的戳（**文件系统时间戳** = 现在）。

    ⚠️ **为什么用文件系统时间戳、而不是业务时钟**：业务时钟是**注入**的
    （`tool_api.clock` · 测试里固定在某个假时刻）→ 与磁盘上的时间戳**不可比**；
    而「产物是不是本次导出的」这个问题**本来就是文件系统的问题**。

    :param workspace: 工作区
    :param job_id: 作业 id
    :returns: 戳文件路径
    """
    path = export_run_stamp_path(workspace, job_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"")
    return path


def delete_export_artifacts(workspace: Workspace, material_id: str) -> tuple[str, ...]:
    """**导出前**删掉上一轮留下的那四件产物（审计 **CF1 · P3**）。

    ⚠️ **为什么要有它**（审计 **CF1 · P3** 的缝）：新鲜度判据原来靠
      「产物的 mtime **早于**『导出开始』的戳」→ **漏过窗口 = 一个 mtime 粒度**
      （本机实测 ≈ **1 ms**）→ 旧产物与戳**落在同一粒度**时**判成新鲜**
      → **旧产物冒充新产物**（素材状态位说谎 · **不报错**）。
    → 现在**导出前先删** → 导出后「**在不在**」就等于「**是不是本轮的**」
      （**根本不看时间** → **没有粒度窗口**）。

    ⚠️ **代价**（**明写** · 审计方点名过）：导出失败时**上一轮的产物没了**
      → 但旧产物**本来就不该**被当成「本次导出的」（那正是 **CC1** 要堵的）
      → 作业**明确失败**、素材状态位**不推进** → 操作者**重跑**即可。

    ⚠️ **删不掉就当场失败**（不许「删失败但继续导出」）
      → 否则旧产物**原地不动** → 「在不在」那条判据**又**会被旧产物骗过。

    :param workspace: 工作区
    :param material_id: 素材 id
    :returns: 删掉的类别（**空元组** = 上一轮没有产物）
    :raises OSError: 删不掉时（**当场失败** · 调用方**必须**转成作业失败）
    """
    removed: list[str] = []
    for kind, path in export_artifact_paths(workspace, material_id):
        try:
            path.unlink()
        except FileNotFoundError:
            continue
        removed.append(kind)
    return tuple(removed)


def find_stale_export_artifacts(
    workspace: Workspace,
    material_id: str,
    *,
    reference_mtime_ns: int,
) -> tuple[str, ...]:
    """**哪些产物不是本次导出的**（缺失 / 比「导出开始」还旧）。

    ⚠️ **判据分型**：**拒绝型**（这些形态**必须**判成不合格 → 作业**明确失败**）。
    ⚠️ **为什么比「文件在不在」更强**：重导出时旧文件**照样在**
    → 「在不在」这条判据对着**上一轮**的旧产物**照样通过** → 状态位说谎（**不报错**）。

    ⚠️ **它现在是「第二道」**（审计 **CF1 · P3**）：主判据已改成
      「**导出前先删**四件产物」（`delete_export_artifacts`）→ 导出后「在不在」
      就等于「是不是本轮的」→ **没有 mtime 粒度窗口**。
      这一条**留着**当**兜底**（哪天删产物的动作被去掉 → 它**还能**抓住明显更旧的产物）。

    :param workspace: 工作区
    :param material_id: 素材 id
    :param reference_mtime_ns: 「本次导出开始」的文件系统时间戳（纳秒）
    :returns: 不合格的类别（**空元组** = 四件都是本次导出的）
    """
    stale: list[str] = []
    for kind, path in export_artifact_paths(workspace, material_id):
        try:
            stat = path.stat()
        except OSError:
            stale.append(kind)
            continue
        if stat.st_mtime_ns < reference_mtime_ns:
            stale.append(kind)
    return tuple(stale)
