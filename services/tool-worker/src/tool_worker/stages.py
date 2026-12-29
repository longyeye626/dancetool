"""**两条轨的阶段计划**（`jobs.stage` 机 · 方案 §5.4 / 计划 §6.2）。

⚠️ **stage 机只许一格一格往前挪**（`tool_api.stages.assert_stage_transition`）：
**不许跳级**（假装做完没做的事）· **不许回退**（状态标签与事实不符）。

**两条轨的阶段切分**（`jobs.stage` 的 7 格 ↔ 方案 §5.5 的 12 步）：

| 轨 | 起点 → 终点 | 这一格做什么 |
|---|---|---|
| `inference` | `imported` → `decoded` | ① 导入 + ② 音频（取源片 + 抽音频 + 转码 + **用完即删**） |
| `inference` | `decoded` → `beats_done` | ③ 节拍（8 拍网格） |
| `inference` | `beats_done` → `pose_done` | ④ 姿态（MediaPipe VIDEO 模式） |
| `inference` | `pose_done` → `candidates_done` | ⑤ ~ ⑪ 转换 / 朝向 / 走位 / 舞台对齐 / 候选 |
| `inference` | `candidates_done` → `reviewed` | ⑫ **组包**（**T21-B1**） |
| `export` | `reviewed` → `exported` | 渲染 / 合成 / 队形图 / 封面（**T27** · 本棒**未实现**） |

⑫ 这一格 = **组包**：产物落 `materials/<material_id>/`
（`package.json` + `motion/*.bin`）
+ 素材状态位 `draft → reviewed`（走状态机 · **失败则状态位不变**）。
⚠️ 产物落点是**素材目录**（与编辑台的读写端点一致）
→ `jobs/<job_id>/` 只留中间产物与代理视频。

⚠️ **导出轨从 `reviewed` 起跑**（它的素材已经过人工审核）→ 导出作业**由谁创建、
从哪一格起跑**属 **T21** —— **端点已实现**（`POST /api/materials/{id}/export` · T21 落地）。
⚠️ **导出的「处理器」已实现**（**T27** · 实施计划 §11）：`handle_export` 起**导出驱动**
（Node + Playwright → **共享渲染器** → ffmpeg）→ 产物落 **`staging/<material_id>/`**
（`landscape.mp4` + `portrait.mp4` + `formation.png` + `cover.jpg`）
→ 素材状态位走**既有状态机** `reviewed → exported`（跳级 / 回退**一律被拒**）。
⚠️ **发布仍是 T28**（本棒**不碰**）：导出产物**待人工确认后** publish。
"""

from __future__ import annotations

from dataclasses import dataclass

__all__ = [
    "EXPORT_STEPS",
    "INFERENCE_STEPS",
    "QUEUE_STEPS",
    "StageStep",
    "step_index_for_stage",
    "steps_for",
]


@dataclass(frozen=True)
class StageStep:
    """**一格**阶段（起点 → 终点 + 用哪个处理器）。

    :param stage: **起点** stage（作业当前停在这一格 → 这一格还没做）
    :param next_stage: 这一格**做完之后**进入的 stage
    :param handler: 处理器的键（在 `handlers` 映射里查）
    """

    stage: str
    next_stage: str
    handler: str


#: **推理轨**的阶段计划（方案 §5.2 的 inference 队列：导入 → 解码 → 节拍 → 姿态 →
#: 朝向 → 走位 → 候选标注 → **组包**）。
INFERENCE_STEPS: tuple[StageStep, ...] = (
    StageStep("imported", "decoded", "ingest"),
    StageStep("decoded", "beats_done", "beats"),
    StageStep("beats_done", "pose_done", "pose"),
    StageStep("pose_done", "candidates_done", "candidates"),
    # ⚠️ **组包这一格**（**T21-B1** · 写死的落点）：`candidates_done` → `reviewed`
    # → 产物落在 `materials/<material_id>/`（`package.json` + `motion/*.bin`）
    # → 素材状态位跟着走（`draft` → `reviewed` · 走**既有状态机**）。
    StageStep("candidates_done", "reviewed", "assemble"),
)

#: **导出轨**的阶段计划（方案 §5.2「export 队列 = 渲染 → ffmpeg 合成 → 队形图 → 封面」）。
#:
#: ⚠️ **处理器已实现**（**T27** · 实施计划 §11）：渲染 / ffmpeg 合成 / 队形图 / 封面
#:   → 产物落 **`staging/<material_id>/`** → 素材状态位 `reviewed → exported`（既有状态机）。
EXPORT_STEPS: tuple[StageStep, ...] = (StageStep("reviewed", "exported", "export"),)

#: **队列 → 阶段计划**（两条轨**各领各的** · 方案 §5.2「分轨必须真的有并发」）。
QUEUE_STEPS: dict[str, tuple[StageStep, ...]] = {
    "inference": INFERENCE_STEPS,
    "export": EXPORT_STEPS,
}


def steps_for(queue: str) -> tuple[StageStep, ...]:
    """取一条队列的阶段计划。

    :param queue: 队列（`inference` / `export`）
    :returns: 阶段计划
    :raises ValueError: 队列不在取值机里时
    """
    if queue not in QUEUE_STEPS:
        raise ValueError(f"queue 不合法：{queue!r}（取值机 = {tuple(QUEUE_STEPS)}）")
    return QUEUE_STEPS[queue]


def step_index_for_stage(steps: tuple[StageStep, ...], stage: str) -> int | None:
    """某个 stage 在阶段计划里的下标（= **从这一格继续**）。

    ⚠️ **找不到 = 这一格不属于本轨** → 返回 `None`（调用方据此**明确失败**，
    **不许**假装做完了）。

    :param steps: 阶段计划
    :param stage: 当前 stage
    :returns: 下标（不在计划里时为 `None`）
    """
    for index, step in enumerate(steps):
        if step.stage == stage:
            return index
    return None
