"""**请求 / 响应模型**（实施计划 §6.3：「请求/响应模型手写在 `tool_api/models.py`」）。

⚠️ **审核字段必填**（`AGENTS.md` §5.4）→ 这里用**必填字段**表达 →
**缺任何一个 → FastAPI 直接 422**（**拒绝型**，不是警告）。

⚠️ **取值机用 `Literal` 表达** → 非法值**进不来**（库里的 CHECK 约束是第二道）。
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

#: 一整圈（弧度）—— `stage_rotation` 的取值域是 ±2π。
TWO_PI: float = 6.283185307179586

__all__ = [
    "BatchTakedown",
    "Health",
    "JobClearErrorRequest",
    "JobCreate",
    "JobOut",
    "JobProgressUpdate",
    "JobRetryRequest",
    "MaterialOut",
    "MaterialRegister",
    "MaterialStatusUpdate",
    "RequestCreate",
    "RequestOut",
    "RequestUpdate",
    "SettingOut",
    "SettingPut",
    "TakedownResult",
]

#: `jobs.queue` 的取值机（**两条轨**）。
QueueName = Literal["inference", "export"]

#: `jobs.status` 的取值机。
JobStatusName = Literal["queued", "running", "done", "failed", "canceled"]

#: `jobs.stage` 的取值机（**有序**）。
StageName = Literal[
    "imported",
    "decoded",
    "beats_done",
    "pose_done",
    "candidates_done",
    "reviewed",
    "exported",
]

#: `materials.status` 的取值机。
MaterialStatusName = Literal["draft", "reviewed", "exported", "published", "taken_down"]

#: `requests.status` 的取值机。
RequestStatusName = Literal["open", "planned", "fulfilled", "declined"]

#: `jobs.source_kind` 的取值机。
SourceKindName = Literal["url", "local"]


class Health(BaseModel):
    """健康检查的响应。"""

    status: str
    version: str


class JobCreate(BaseModel):
    """**新建作业**的请求体（实施计划 §6.3 的 `POST /api/jobs`）。

    ⚠️ **`stage_rotation` 不在这里**（它是**素材级**字段，实施计划 §6.1 的
    `materials.stage_rotation`）→ 机位在**素材登记**时写 → 本棒不做导入弹窗（T21）。
    """

    source_kind: SourceKindName
    source: str = Field(min_length=1)
    queue: QueueName = "inference"
    title: str = ""


class JobOut(BaseModel):
    """作业行（对外形状 = 库里的列）。"""

    id: str
    title: str
    source_kind: str
    source: str
    queue: str
    status: str
    stage: str
    progress: float
    error: str | None = None
    out_dir: str
    material_id: str | None = None
    created_at: str
    updated_at: str
    # ⚠️ **租约世代**（审计 **BE2**）：客户端要写 `status` / `stage` 就得**带上它**
    # → 「同一条作业永不被两个 worker 同时持有」需要客户端**知道当前世代号**。
    lease_epoch: int = 0


class JobProgressUpdate(BaseModel):
    """**回写作业状态与进度**的请求体（**stage 机在这里生效**）。

    ⚠️ **写 `status` 必须带 `expected_status`**（审计 **BD1** · P2）：
    它是**调用方读到的旧值** → 回写的**比较基准** → 跨调用间隙的陈旧回写**当场被拒**
    （否则 `status` 可从 `running` 倒退到 `queued` → **同一条作业被两个 worker 同时持有**）。
    """

    stage: StageName | None = None
    progress: float | None = Field(default=None, ge=0, le=1)
    status: JobStatusName | None = None
    # ⚠️ **期望旧值**（写 `status` 时必填 · 审计 **BD1**）—— 缺它 → **400**（当场拒）。
    expected_status: JobStatusName | None = None
    # ⚠️ **租约世代**（写 `status` / `stage` 时必填 · 审计 **BE2**）——
    # 「本次领用的凭据」→ 缺它 → **400**（作业已被领用过时）。
    expected_lease_epoch: int | None = Field(default=None, ge=0)
    # ⚠️ **「未提供」≠「显式 null」**（审计 **BA5**）：路由层用 `model_fields_set` 区分
    # → `{"error": null}` = **清空**；**没写 `error`** = **不改**。
    error: str | None = None


class JobRetryRequest(BaseModel):
    """**重试**的请求体（`POST /api/jobs/{id}/retry` · 审计 **BE3**）。

    ⚠️ **必须带 `expected_status`**（调用方读到的旧值）→ 比较基准 = **调用方看到的旧值**
    → 别人刚改过状态 → **409**（当场拒，不静默覆盖）。
    ⚠️ **只许** `failed` / `canceled`（终态出边保持为空 → 重试是**显式入口**）。
    """

    expected_status: Literal["failed", "canceled"]


class JobClearErrorRequest(BaseModel):
    """**人工清错**的请求体（`POST /api/jobs/{id}/clear-error` · 审计 **BG1**）。

    ⚠️ **为什么是独立端点**（审计 **BG1** 的要害）：作业**已被领用**时，
    普通回写（`PATCH /api/jobs/{id}`）**必须**带「本次领用的凭据」
    （`expected_lease_epoch`）→ **人工拿不出凭据** → 「清掉失败原因」**无路可走**
    → 所以**显式化**（与「重试」`POST /api/jobs/{id}/retry` **同款**）。

    ⚠️ **必须带 `expected_status`**（调用方读到的旧值）→ 比较基准 = **调用方看到的旧值**
    → 别人刚改过状态 → **409**（当场拒，不静默覆盖）。
    ⚠️ **只许** `failed`（起点白名单）→ 别的状态 **422**（拒绝型）。
    ⚠️ **它**不改 `status`** → **不碰状态机** → **终态出边保持为空**。
    """

    expected_status: Literal["failed"]


class MaterialRegister(BaseModel):
    """**素材登记**的请求体（**审核字段必填** · `AGENTS.md` §5.4）。

    ⚠️ **凭证以 base64 传入** → 服务端**落盘**到
    `workspace/materials/<id>/license/`（`pipeline.store.attach_license`）
    → 库里只记**包内相对路径**（`license/<文件名>`）→ **凭证不进包、不进 CDN**。
    """

    id: str = Field(min_length=1)
    song: str = Field(min_length=1)
    version_type: str = Field(min_length=1)
    source_url: str = Field(min_length=1)
    license: str = Field(min_length=1)
    license_evidence_filename: str = Field(min_length=1)
    license_evidence_base64: str = Field(min_length=1)
    reviewer: str = Field(min_length=1)
    reviewed_at: str = Field(min_length=1)
    source_kind: str | None = None
    source_captured_at: str = Field(min_length=1)
    # ⚠️ **取值域 = ±2π**（审计 **BA9**）：它是**机位角** → 施加错 = **8 点方位系统性错位且不报错**。
    stage_rotation: float = Field(default=0.0, ge=-TWO_PI, le=TWO_PI)


class MaterialOut(BaseModel):
    """素材行（对外形状 = 库里的列）。"""

    id: str
    song: str
    version_type: str
    status: str
    path: str
    source_url: str
    license: str
    license_evidence: str
    reviewer: str
    reviewed_at: str
    source_kind: str | None = None
    source_captured_at: str
    stage_rotation: float
    created_at: str
    published_at: str | None = None


class MaterialStatusUpdate(BaseModel):
    """**改素材状态位**的请求体（发布 / 下架）。"""

    status: MaterialStatusName


class BatchTakedown(BaseModel):
    """**批量下架**的请求体（`AGENTS.md` §5 规则 5）。"""

    ids: list[str] = Field(min_length=1)


class TakedownResult(BaseModel):
    """批量下架的结果。"""

    taken_down: list[str]
    count: int


class RequestCreate(BaseModel):
    """新建需求的请求体（反馈闭环 · 方案 §5.4）。"""

    song: str = Field(min_length=1)
    requester: str = Field(min_length=1)
    source_channel: str = Field(min_length=1)
    status: RequestStatusName = "open"
    material_id: str | None = None


class RequestUpdate(BaseModel):
    """更新需求的请求体。"""

    status: RequestStatusName | None = None
    material_id: str | None = None
    notified_at: str | None = None


class RequestOut(BaseModel):
    """需求行。"""

    id: int
    song: str
    requester: str
    source_channel: str
    status: str
    material_id: str | None = None
    created_at: str
    notified_at: str | None = None


class SettingPut(BaseModel):
    """写一条设置的请求体。"""

    value: str


class SettingOut(BaseModel):
    """一条设置。"""

    key: str
    value: str
