"""**导出那一格的编排**（起 **Node 驱动** → 共享渲染器 → ffmpeg）。

⚠️ **为什么驱动在 Node 那边**：**不许**另写一套离屏渲染（`AGENTS.md` §7.2）
→ 画面**必须**由 `@material/player` 出 → 而它跑在**浏览器**里
→ 驱动浏览器的是 **Playwright**（仓里已有 `playwright-core` · **不新增依赖**）
→ 驱动脚本 = `tool-web/scripts/export/render.ts`。
⚠️ **不新增依赖**（`uv.lock` / `pnpm-lock.yaml` **不动**）→ Python 侧**只**起子进程。

⚠️ **产物落点** = `staging/<material_id>/`（计划 §5.3 + §11.5）→ **不碰** `materials/`。

⚠️ **失败不许静默**：驱动脚本非零退出 → **抛错**（作业**明确失败** + 留痕）
→ 绝不把「没导出」标成「导出完成」。
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

from pipeline.export import export_staging_dir
from pipeline.store import Workspace

__all__ = [
    "ExportRunnerError",
    "build_export_command",
    "export_script_path",
    "ffmpeg_executable",
    "node_executable",
    "repo_root",
    "run_export",
]

#: **仓根**的环境变量（换机器 / 打包部署时用）。
REPO_ROOT_ENV: str = "DANCETOOL_REPO_ROOT"

#: **ffmpeg** 的环境变量（不装在 PATH 上时用）。
FFMPEG_ENV: str = "DANCETOOL_FFMPEG_PATH"

#: **Node** 的环境变量（不装在 PATH 上时用）。
NODE_ENV: str = "DANCETOOL_NODE_PATH"


class ExportRunnerError(RuntimeError):
    """**导出驱动跑不起来**（Node / ffmpeg / 驱动脚本缺一不可）。"""


def repo_root() -> Path:
    """**仓根**（驱动脚本在仓里）。

    ⚠️ **优先环境变量** → 否则按**本文件的位置**推（`services/tool-worker/src/tool_worker/`）。

    :returns: 仓根路径
    """
    override = os.environ.get(REPO_ROOT_ENV, "").strip()
    if override != "":
        return Path(override).resolve()
    return Path(__file__).resolve().parents[4]


def export_script_path() -> Path:
    """**导出驱动脚本**的路径。

    :returns: 脚本路径
    :raises ExportRunnerError: 脚本不在位时
    """
    path = repo_root() / "tool-web" / "scripts" / "export" / "render.ts"
    if not path.is_file():
        raise ExportRunnerError(f"找不到导出驱动脚本：{path}（仓根 = {repo_root()}）")
    return path


def node_executable() -> str:
    """**Node** 可执行文件（驱动浏览器要用它）。

    :returns: 可执行文件路径
    :raises ExportRunnerError: 找不到时
    """
    override = os.environ.get(NODE_ENV, "").strip()
    if override != "":
        return override
    found = shutil.which("node")
    if found is None:
        raise ExportRunnerError(
            f"找不到 node（导出驱动要用它跑 Playwright）（可用环境变量 {NODE_ENV} 指定）"
        )
    return found


def ffmpeg_executable() -> str:
    """**ffmpeg** 可执行文件（合成视频要用它）。

    :returns: 可执行文件路径
    :raises ExportRunnerError: 找不到时
    """
    override = os.environ.get(FFMPEG_ENV, "").strip()
    if override != "":
        return override
    found = shutil.which("ffmpeg")
    if found is None:
        raise ExportRunnerError(
            f"找不到 ffmpeg（导出要合成视频）（可用环境变量 {FFMPEG_ENV} 指定）"
        )
    return found


def build_export_command(
    *,
    script: Path,
    node: str,
    ffmpeg: str,
    material_id: str,
    workspace_root: Path,
    out_dir: Path,
) -> list[str]:
    """**导出驱动的命令行**（**纯函数** · 可断言）。

    :param script: 驱动脚本路径
    :param node: Node 可执行文件
    :param ffmpeg: ffmpeg 可执行文件
    :param material_id: 素材 id
    :param workspace_root: 工作区根
    :param out_dir: 产物目录（`staging/<material_id>/`）
    :returns: argv
    """
    return [
        node,
        str(script),
        "--material",
        material_id,
        "--workspace",
        str(workspace_root),
        "--out",
        str(out_dir),
        "--ffmpeg",
        ffmpeg,
    ]


def run_export(
    *,
    workspace: Workspace,
    material_id: str,
    script: Path | None = None,
    node: str | None = None,
    ffmpeg: str | None = None,
    timeout_seconds: float = 3600.0,
) -> None:
    """**跑一次导出**（起驱动 → 等它跑完）。

    ⚠️ **失败不许静默**：驱动非零退出 → **抛错**（作业**明确失败**）。
    ⚠️ **超时也抛错**（不留半截产物当成功）。

    :param workspace: 工作区
    :param material_id: 素材 id
    :param script: 驱动脚本路径（**测试可注入**）
    :param node: Node 可执行文件（**测试可注入**）
    :param ffmpeg: ffmpeg 可执行文件（**测试可注入**）
    :param timeout_seconds: 超时（秒）
    :raises ExportRunnerError: 驱动跑不起来 / 失败 / 超时时
    """
    resolved_script = script if script is not None else export_script_path()
    resolved_node = node if node is not None else node_executable()
    resolved_ffmpeg = ffmpeg if ffmpeg is not None else ffmpeg_executable()
    out_dir = export_staging_dir(workspace, material_id)
    out_dir.mkdir(parents=True, exist_ok=True)
    command = build_export_command(
        script=resolved_script,
        node=resolved_node,
        ffmpeg=resolved_ffmpeg,
        material_id=material_id,
        workspace_root=workspace.root,
        out_dir=out_dir,
    )
    try:
        completed = subprocess.run(
            command,
            capture_output=True,
            text=True,
            # ⚠️ **编码必须写死 utf-8**（审计 **CC1 · P1** 的连带病灶）：
            #   `text=True` 不带 `encoding` → 用的是**系统默认编码**（本机 = GBK）
            #   → 驱动写的 **UTF-8** 中文报错**解不出来** → 读取线程崩
            #   → `completed.stderr` 变成 `None` → 报错正文**整个丢掉**
            #   → 只剩一句 `AttributeError: 'NoneType' object has no attribute 'strip'`
            #   （**看不出真因** · 与「失败不许静默」直接冲突）。
            encoding="utf-8",
            errors="replace",
            timeout=timeout_seconds,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise ExportRunnerError(f"导出超时（{timeout_seconds}s）：{material_id}") from exc
    if completed.returncode != 0:
        raise ExportRunnerError(
            f"导出驱动失败（退出码 {completed.returncode} · {material_id}）："
            f"{completed.stderr.strip()[-800:]}"
        )
