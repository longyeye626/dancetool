"""**请求 / 响应模型**（实施计划 §6.3：「请求/响应模型手写在 `tool_api/models.py`」）。

⚠️ **审核字段必填**（`AGENTS.md` §5.4）→ 这里用**必填字段**表达 →
**缺任何一个 → FastAPI 直接 422**（**拒绝型**，不是警告）。

⚠️ **取值机用 `Literal` 表达** → 非法值**进不来**（库里的 CHECK 约束是第二道）。
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from .candidates import CANDIDATE_KINDS, DECISIONS
from .stages import CONTENT_KINDS, JOB_STATUSES, SOURCE_KINDS

#: 一整圈（弧度）—— `stage_rotation` 的取值域是 ±2π。
TWO_PI: float = 6.283185307179586

__all__ = [
    "AnnotationPatchIn",
    "BatchTakedown",
    "CandidateDecisionIn",
    "CandidateDecisionOut",
    "CandidateKindOut",
    "CandidateListOut",
    "CandidateOut",
    "ContentKindOut",
    "FormationFacingPointIn",
    "FormationMemberEditIn",
    "FormationRootEditIn",
    "FormationRootPointIn",
    "Health",
    "ImportFieldOut",
    "ImportRequest",
    "ImportResult",
    "JobClearErrorRequest",
    "JobCreate",
    "JobOut",
    "JobProgressUpdate",
    "JobRetryRequest",
    "JobStatusRulesOut",
    "MaterialContentKindUpdate",
    "MaterialOut",
    "MaterialRegister",
    "MaterialStatusUpdate",
    "MotionBatchIn",
    "MotionBatchMemberIn",
    "RequestCreate",
    "RequestOut",
    "RequestUpdate",
    "SettingOut",
    "SettingPut",
    "StageRotationPresetOut",
    "TakedownResult",
]

#: `jobs.queue` 的取值机（**两条轨**）。
QueueName = Literal["inference", "export"]

#: `jobs.status` 的取值机（**从 `stages.JOB_STATUSES` 派生** · 审计 **BK4** · P3）。
#:
#: ⚠️ **为什么不另抄一份**：前端要按状态**分流**（可重试 / 可取消）→ 状态集合**只有一份**
#: → 库层 CHECK / API 层 `Literal` / 前端拿到的端点**都从它派生**。
JobStatusName = Literal[tuple(JOB_STATUSES)]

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

#: `source_kind` 的取值机（**来源类型**）。
#:
#: ⚠️ **从 `stages.SOURCE_KINDS` 派生**（审计 **BK1** · **P2**）：**不另抄一份**
#: → 抄一份 = 两处各说各话（改了一处、另一处还在）→ 素材那一侧就会落**任意字符串**。
SourceKindName = Literal[tuple(SOURCE_KINDS)]

#: `source.kind` 的取值机（**素材内容类型** · 审计 **BV1** · **P2**）。
#:
#: ⚠️ **从 `stages.CONTENT_KINDS` 派生**（它**逐字取自** schema 生成物）
#: → 不许在这里抄一份字面量（抄一份 = 两处各说各话 → schema 改了一个取值、
#: 这边还在 → **组包时写出一个 schema 不认的值**）。
#:
#: ⚠️ **为什么它必须由人登记**（BV1 的原病灶）：旧写法按 `version_type` **推导**
#: → **编造的权属记录**（`AGENTS.md` §5 规则 4）→ 现在**登记真值**。
ContentKindName = Literal[tuple(CONTENT_KINDS)]


class Health(BaseModel):
    """健康检查的响应。"""

    status: str
    version: str


#: **候选类别**的取值机（**从管线那一份派生** · 唯一真相源）。
#:
#: ⚠️ **为什么不另抄一份**：候选类别决定「**接受**写回包的哪一块」
#: → 前端 / 后端各写一份 = **各说各话**（界面能选、后端不认 · **不报错**）。
CandidateKindName = Literal[tuple(CANDIDATE_KINDS)]

#: **候选决策**的取值机（**接受 / 改后接受 / 拒绝**）。
CandidateDecisionName = Literal[tuple(DECISIONS)]


class CandidateKindOut(BaseModel):
    """**候选类别**的一项（取值机 · 唯一真相源 = 管线那一份）。"""

    key: str
    label: str


class CandidateEditKeysOut(BaseModel):
    """**某个候选类别支持的改稿键**（唯一真相源 = 后端 · 审计 **CA1 · P3**）。

    ⚠️ **前端不许自带一份**（与候选类别 / 作业状态同款口径）：
    自带 = **两处各说各话** → 界面能填、后端**当场拒**（422 · **不报错**地失败）。
    """

    kind: str
    keys: list[str]


class CandidateOut(BaseModel):
    """**一条候选**（对外形状）。

    ⚠️ **`id` 由后端派生**（客户端**不许**自己拼 → 拼错就是「找不到这条」）。
    """

    id: str
    kind: str
    label: str
    start: float
    end: float
    reason: str
    detail: dict[str, Any]
    decision: str | None = None
    decided_at: str | None = None
    elapsed_ms: int | None = None
    written: bool | None = None
    # ⚠️ **留痕的四个字段**（审计 **CE1 · P2** / **CD5 · P2**）：
    #   · `edits` = **人工改稿**（**人工备注**在里面）
    #   · `original_start` / `original_end` = **改前**的区间（秒）
    #   · `note` = **说明**（写进了哪里 / **为什么没写**）
    # ⚠️ **不许省**：FastAPI 的 `response_model` 会**丢掉模型里没有的字段**
    #   → 只在 `candidates.py` 里多投影几个键 → **读接口照样没有**（静默失效）。
    edits: dict[str, Any] | None = None
    original_start: float | None = None
    original_end: float | None = None
    note: str | None = None


class CandidateListOut(BaseModel):
    """**一条素材的候选**（待处理 / 已接受 / 已拒绝 三段）。

    ⚠️ **拒绝过的不在待处理段里**（计划 §10.2 第 5 条：避免下次又被提出来）。
    """

    pending: list[CandidateOut]
    accepted: list[CandidateOut]
    rejected: list[CandidateOut]
    count: int


class CandidateDecisionIn(BaseModel):
    """**候选决策**的请求体（接受 / 改后接受 / 拒绝）。

    ⚠️ **`elapsed_ms` 必填**：计划 §10.3 的验收指标是「**人工耗时**」
    → 每条决策都**必须**带耗时（不许「有时候记一下」）。

    ⚠️ **`extra="forbid"`**（审计 **BZ1 · P2**）：请求体里**不认识的键当场拒**
    （**422**）→ 拼错的字段名（`sart` 写成 `start`）**不许**被静默丢掉
    → 旧写法（pydantic 缺省 `extra="ignore"`）→ 拼错的键**当场消失**
    → 服务端按**原值**写回并**返回成功** → 「人以为改了、其实没改」
    → **且全程不报错**（本项目最贵的那类洞）。
    """

    model_config = ConfigDict(extra="forbid")

    decision: CandidateDecisionName
    elapsed_ms: int = Field(ge=0)
    start: float | None = None
    end: float | None = None
    note: str | None = None


class CandidateDecisionOut(BaseModel):
    """**候选决策**的结果（**写了什么 / 没写什么**都如实报）。"""

    candidate_id: str
    kind: str
    decision: str
    written: bool
    package_updated: bool
    decided_at: str
    elapsed_ms: int
    note: str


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
    # ⚠️ **取值机与 `ImportRequest.source_kind` 同一份**（审计 **BK1** · **P2**）：
    # 旧写法这里是**自由 `str`** → 素材自带的 `source_kind` **不受约束**
    # → 来源记录可落**任意字符串**（**不报错**）→ 现在**非法值进不来**（422）。
    source_kind: SourceKindName | None = None
    source_captured_at: str = Field(min_length=1)
    # ⚠️ **素材内容类型**（包内 `source.kind` · 审计 **BV1** · **P2**）：**必填**。
    # → 它是**权属记录字段**（`AGENTS.md` §5 规则 4）→ 旧写法按 `version_type`
    # **推导**（`fancam` → `ugc`，其余 → `editorial`）= **编造的权属记录**
    # → 现在**由人登记**：取值机 = `ContentKindName`（**逐字取自 schema 生成物**）
    # → 非法值**当场拒**（422）；**缺这一项也拒**（不许「先记着以后补」）。
    content_kind: ContentKindName
    # ⚠️ **取值域 = ±2π**（审计 **BA9**）：它是**机位角** → 施加错 = **8 点方位系统性错位且不报错**。
    stage_rotation: float = Field(default=0.0, ge=-TWO_PI, le=TWO_PI)
    # ⚠️ **艺人**（素材包 `song.artist` · **可选**）：导入弹窗采集它 → 落这一列
    # → 组包时进 `song.artist`（**不许**只在浏览器里待着 · 方案 §5.4）。
    artist: str = ""


class JobStatusRulesOut(BaseModel):
    """**作业状态的取值机 + 两个派生集合**（唯一真相源 = `stages` · 审计 **BK4** · P3）。

    ⚠️ **为什么前端不许自带一份**：作业的「可重试 / 可取消」是**状态机**的事
    → 前端写死一份 = **界面比后端宽 / 窄**（审计 **BI5** 的同一族病灶）→ **从后端取**。
    """

    #: `jobs.status` 的取值机。
    statuses: list[str]
    #: **可以重试**的起点（= `stages.REQUEUE_SOURCES`）。
    retryable: list[str]
    #: **可以取消**的状态（= `stages.CANCELLABLE_JOB_STATUSES`）。
    cancellable: list[str]
    #: **「取消」写入的目标状态**（= `stages.JOB_STATUS_CANCELLED`）。
    cancel_status: str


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
    content_kind: str | None = None
    stage_rotation: float
    artist: str | None = None
    created_at: str
    updated_at: str
    published_at: str | None = None


class ImportRequest(BaseModel):
    """**导入**的请求体（**一次导入 = 登记素材 + 建一条作业** · **T21**）。

    ⚠️ **为什么素材那一半是嵌套的**：素材登记的字段**就是** `MaterialRegister`
    → **不另抄一份**（抄一份 = 两处各说各话）→ 登记层与导入层**同一套必填口径**。

    ⚠️ **来源记录与机位在这一刻就必须齐**（方案 §5.4）：它们**落在素材行上**
    → 不许「先记在浏览器里，等登记时再手填一遍」。
    """

    source_kind: SourceKindName
    source: str = Field(min_length=1)
    material: MaterialRegister
    queue: QueueName = "inference"
    title: str = ""


class ImportResult(BaseModel):
    """**导入**的结果（一条作业 + 一条素材）。"""

    job: JobOut
    material: MaterialOut


class ImportFieldOut(BaseModel):
    """**必填来源字段**的一项（前端**按它渲染** · **不自带清单**）。

    ⚠️ **唯一真相源 = `tool_api.stages.REVIEW_FIELDS`** → 前端拿到什么就渲染什么
    → 后端加一项必填 → 前端**自动**多一个输入框（不靠人去同步两处）。
    """

    name: str
    label: str
    kind: Literal["text", "file"]
    required: bool


class ContentKindOut(BaseModel):
    """**素材内容类型**的一项（唯一真相源 = **schema 生成物** · 审计 **BV1** · **P2**）。

    ⚠️ **前端不许自带取值机**：自带 = **两处各说各话**（schema 改了这里没改）
    → 界面能选、后端不认（**不报错**）→ 现在**从后端取**。

    :param key: 取值机里的那一个（**逐字取自 schema**）
    :param label: 显示用标签（**后端给的措辞**）
    """

    key: str
    label: str


class StageRotationPresetOut(BaseModel):
    """**机位档位**的一项（唯一真相源 = `pipeline.ingest.STAGE_ROTATION_PRESETS`）。

    ⚠️ **措辞只许「舞者左侧 / 舞者右侧」**（`AGENTS.md` §3.1）
    → 写成「舞台左侧 / 舞台右侧」= 观众视角 → 8 点方位整体差 180° 且**不报错**。
    """

    key: str
    label: str
    radians: float


class MaterialStatusUpdate(BaseModel):
    """**改素材状态位**的请求体（发布 / 下架）。"""

    status: MaterialStatusName


class MaterialContentKindUpdate(BaseModel):
    """**补录素材内容类型**的请求体（审计 **BW3** · **P3**）。

    ⚠️ **取值机用 `Literal` 表达** → **非法值当场 422**（进不来）
    （它从 `stages.CONTENT_KINDS` 派生 → **逐字取自 schema 生成物** · 审计 **BV1**）。

    ⚠️ **只带这一个字段**：这个端点**只改那一列**（外加 `updated_at`）
    → **不许**顺带改别的（顺手改别的 = 一次请求改两件事 → 说不清是哪一件改坏的）。
    """

    content_kind: ContentKindName


class AnnotationPatchIn(BaseModel):
    """**写回标注**的请求体（实施计划 **T23** · 标注台）。

    ⚠️ **每一块都可缺省**：缺省 = **那一块不动**（合并语义 · 计划 §7.4）。
    ⚠️ **块内是原始字段**（dict）→ **形状与取值域的判定在落盘层**
      （tool_api.annotation_write · 那里有一份**逐字段**的校验 + 拒因码）。
    ⚠️ **extra="allow"**：**不认识的键不许被静默丢掉**
      → 交给落盘层判（400 + 拒因码 annotations_unknown_field）。
      （Pydantic 的缺省是「忽略」→ 那会让拼错的字段名**静默消失**。）
    """

    model_config = ConfigDict(extra="allow")

    beats: list[float] | None = None
    downbeats: list[float] | None = None
    eight_counts: list[dict[str, Any]] | None = None
    sections: list[dict[str, Any]] | None = None
    point_part: dict[str, Any] | None = None
    cues: list[dict[str, Any]] | None = None
    facing_overrides: list[dict[str, Any]] | None = None
    formation_events: list[dict[str, Any]] | None = None


class MotionBatchMemberIn(BaseModel):
    """**批量写回**里的**一个成员**（实施计划 **T24** · 审计 **BU2 / BU3**）。

    ⚠️ **二进制走 base64**：批量写回是 **JSON** 请求体（多个成员 + 朝向登记）
    → 二进制只能编码进 JSON → **解不开就是请求体坏了** → 落盘层**当场拒**
    （`motion_invalid_payload`）。

    :param member_id: 成员 id（**必须在包内 `choreo.tracks[]` 里**）
    :param data_base64: 新的轨数据（base64）
    """

    member_id: str = Field(min_length=1)
    data_base64: str = Field(min_length=1)


class MotionBatchIn(BaseModel):
    """**批量写回运动数据**的请求体（实施计划 **T24** · 审计 **BU2 / BU3**）。

    ⚠️ **登记与写回是同一个请求**（审计 **BU3 · P3**）：登记**不是**另一条请求
    → 数据已改、登记未写 → 不变式 ⑧ **假红** → 现在**同一个请求里一起落盘**。

    ⚠️ **`facing_overrides` 是「新的完整列表」**（**整块替换**语义）
    → 重做同一次批量写回**不会重复登记**（替换 ≠ 追加）。

    :param members: 要写的成员（**同一成员不许出现两次**）
    :param facing_overrides: 新的**完整**朝向覆盖登记（`None` = 这次不登记）
    """

    # ⚠️ **不写 `min_length=1`**：空批次要**走到落盘层**去拿**机器可读的拒因码**
    # （`motion_batch_empty`）→ FastAPI 的 422 只会给一条**没有码**的校验错误。
    members: list[MotionBatchMemberIn] = Field(default_factory=list)
    facing_overrides: list[dict[str, Any]] | None = None


class FormationRootPointIn(BaseModel):
    """**走位的一个帧**（队形图拖拽 → 落库）。

    ⚠️ **帧号 = 全局帧号**（`AGENTS.md` §3.3）；越界 → 后端 **400 + 拒因码**。
    """

    frame: int = Field(ge=0)
    x: float
    z: float


class FormationRootEditIn(BaseModel):
    """**走位编辑**的请求体（实施计划 **T25** · 队形图拖拽）。

    ⚠️ **逐帧的值由前端算好**（关键点之间的折线插值只有**一份实现**
    —— 共享层的 `sampleFormationTrack`）→ 后端**只写**、**不另算一套**。
    """

    points: list[FormationRootPointIn] = Field(default_factory=list)


class FormationFacingPointIn(BaseModel):
    """**朝向的一个帧**（队形图拖箭头 → 落库）。

    ⚠️ **朝向落成 8 点整数档**（计划 §9.4）→ 写进来的是**扇区中心角**。
    """

    frame: int = Field(ge=0)
    facing: float


class FormationMemberEditIn(BaseModel):
    """**成员位置 / 朝向编辑**的请求体（实施计划 **T25**）。

    ⚠️ **登记与数据同一个请求**（审计 **BU3**）→ `facing_overrides` 随请求一起落盘
    → 数据改了、登记没改 → 不变式 ⑧ **假红** → 现在**不会分叉**。
    """

    facing: list[FormationFacingPointIn] = Field(default_factory=list)
    facing_overrides: list[dict[str, Any]] | None = None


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
