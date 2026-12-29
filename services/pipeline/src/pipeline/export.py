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
    "export_artifact_paths",
    "export_staging_dir",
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
