"""**FastAPI 应用**（实施计划 §6.3 · 方案 §5.1「本地 web 工具」）。

**路由**（本棒覆盖）：

* `/api/health` —— 存活；
* `/api/jobs` —— 建作业 / 列作业 / 看作业 / **回写状态与进度**；
* `/api/materials` —— **素材登记**（审核字段必填 + **凭证落盘**）/ 列 / 看 / 改状态位 /
  **批量下架**；
* `/api/requests` —— 需求（反馈闭环的记录 · 方案 §5.4：记录必须从第一天开始）；
* `/api/settings` —— 工具设置。

⚠️ **R16 红线**：绑定地址**只允许回环**（`config.assert_loopback_host`）·
**不做公网部署、不做多用户、不做账号**（本文件里**没有任何鉴权分支**）。
⚠️ **CORS 只放行工具前端那两个本地源**（不写 `*`）。
⚠️ **时钟是注入的** → 测试可断言时间字段。
"""

from __future__ import annotations

import json
import secrets
import sqlite3
from datetime import UTC
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, HTTPException, Query, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from pipeline.ingest import STAGE_ROTATION_PRESETS
from pipeline.store import InvalidIdentifierError, NonAsciiFilenameError, Workspace

from . import annotation_write, candidates, db, editor, formation_write, motion_write, repository
from .clock import Clock, SystemClock, iso_timestamp
from .config import ALLOWED_CORS_ORIGINS, Settings
from .models import (
    AnnotationPatchIn,
    BatchTakedown,
    CandidateDecisionIn,
    CandidateDecisionOut,
    CandidateEditKeysOut,
    CandidateKindOut,
    CandidateListOut,
    ContentKindOut,
    FormationMemberEditIn,
    FormationRootEditIn,
    Health,
    ImportFieldOut,
    ImportRequest,
    ImportResult,
    JobClearErrorRequest,
    JobCreate,
    JobOut,
    JobProgressUpdate,
    JobRetryRequest,
    JobStatusRulesOut,
    MaterialContentKindUpdate,
    MaterialOut,
    MaterialRegister,
    MaterialStatusUpdate,
    MotionBatchIn,
    RequestCreate,
    RequestOut,
    RequestUpdate,
    SettingOut,
    SettingPut,
    StageRotationPresetOut,
    TakedownResult,
)
from .stages import (
    CANCELLABLE_JOB_STATUSES,
    CONFLICT_REASON_CATEGORIES,
    CONFLICT_REASON_DUPLICATE_MATERIAL,
    CONFLICT_REASON_INTEGRITY_CONFLICT,
    CONFLICT_REASON_LICENSE_UNKNOWN,
    CONFLICT_REASON_MATERIAL_STATE_CONFLICT,
    CONTENT_KIND_LABELS,
    CONTENT_KINDS,
    EXPORTABLE_MATERIAL_STATUSES,
    JOB_STATUS_CANCELLED,
    JOB_STATUSES,
    REQUEUE_SOURCES,
    REVIEW_FIELD_KINDS,
    REVIEW_FIELD_LABELS,
    REVIEW_FIELDS,
    JobStatusTransitionError,
    MaterialStatusTransitionError,
    StageTransitionError,
    UnknownLicenseError,
    resolve_source_kind,
)

__all__ = ["API_VERSION", "CONTENT_KIND_INVALID_REASON", "create_app", "run"]

#: **API 版本**（工具端自己的版本号；**与素材包的 `schema_version` 无关**）。
API_VERSION: str = "0.1.0"

#: **内容类型非法**的拒因码（**422** · 审计 **BW3** · **P3**）。
#:
#: ⚠️ **不是 409 族**：它是「**你写错了**」（取值机外）→ 走 **422**，
#:   不进 `CONFLICT_REASON_CATEGORIES`（那一族全是 **409** 的冲突码）。
CONTENT_KIND_INVALID_REASON: str = "material_content_kind_invalid"


class ConflictError(HTTPException):
    """**409**（**带机器可读的拒因码** · 审计 **BK3** · P3）。

    ⚠️ **为什么要有它**：以前 409 的响应体只有 `{"detail": "[<码>] …"}`
    → 码只是**字符串前缀**（**半结构化**）→ 前端要**解析字符串**才能分流
    → 任何改文案 / 改格式的改动都会**静默打断**分流。
    → 现在响应体 = `{"detail": …, "reason": "<码>"}` → **前端读字段**。

    ⚠️ **`detail` 里的前缀保留**（审计 **BI2** 的守门**打的就是它**）
    → **不破坏**既有契约 → 但**前端不再依赖它**。
    """

    def __init__(self, detail: str, *, reason: str) -> None:
        """建一条带拒因码的冲突。

        :param detail: 诊断正文（**给人看** · 措辞可以改）
        :param reason: **拒因码**（**给机器看** · 前端按它分流）
        """
        super().__init__(status_code=status.HTTP_409_CONFLICT, detail=detail)
        self.reason = reason


class ReasonedError(HTTPException):
    """**带机器可读拒因码**的 HTTP 错误（**响应体 = `{detail, reason}`**）。

    ⚠️ **为什么要码**：前端要**按码分流**（「素材没了」/「包还没组好」/「源视频被清理了」
    是三件不同的事）→ 只给一句中文措辞 → 改文案就**静默打断**分流（审计 **BK3** 的同款口径）。
    """

    def __init__(self, status_code: int, detail: str, *, reason: str) -> None:
        """建一条带拒因码的错误。

        :param status_code: HTTP 状态码
        :param detail: 诊断正文（**给人看** · 措辞可以改）
        :param reason: **拒因码**（**给机器看** · 前端按它分流）
        """
        super().__init__(status_code=status_code, detail=detail)
        self.reason = reason


class NotFoundError(ReasonedError):
    """**404**（**带拒因码** · 编辑台的只读端点）。"""

    def __init__(self, detail: str, *, reason: str) -> None:
        """建一条带拒因码的 404。

        :param detail: 诊断正文（**给人看** · 措辞可以改）
        :param reason: **拒因码**（**给机器看** · 前端按它分流）
        """
        super().__init__(status.HTTP_404_NOT_FOUND, detail, reason=reason)


def _read_error(exc: editor.EditorReadError) -> HTTPException:
    """把编辑台只读端点的读取失败映射成 HTTP 响应（**带拒因码**）。

    :param exc: 读取失败
    :returns: HTTP 异常
    """
    if exc.status_code == status.HTTP_404_NOT_FOUND:
        return NotFoundError(exc.detail, reason=exc.reason)
    return ReasonedError(exc.status_code, exc.detail, reason=exc.reason)


def _write_error(exc: annotation_write.AnnotationWriteError) -> HTTPException:
    """把标注写回的失败映射成 HTTP 响应（**带拒因码**）。

    :param exc: 写回失败
    :returns: HTTP 异常
    """
    if exc.status_code == status.HTTP_404_NOT_FOUND:
        return NotFoundError(exc.detail, reason=exc.reason)
    return ReasonedError(exc.status_code, exc.detail, reason=exc.reason)


async def _reject_unknown_candidate_fields(request: Request) -> None:
    """**候选决策请求体里不许有不认识的键**（审计 **BZ1 · P2**）。

    ⚠️ **为什么模型之外还要这一层**：模型 `extra="forbid"` → FastAPI 抛
    `RequestValidationError` → 响应体是 pydantic 的**通用**形状（**没有拒因码**）
    → 前端**分流不了**（本项目的口径：4xx 必须带**机器可读的拒因码**）
    → 这一层是**依赖** → **先于**请求体校验跑 → **422 + `candidate_unknown_field`**。

    ⚠️ **为什么必须当场拒**：拼错的字段名（`sart` 写成 `start`）被静默丢掉
    → 服务端按**原值**写回并**返回成功** → 「人以为改了、其实没改」
    → **且全程不报错**。

    :param request: 请求
    :raises ReasonedError: 请求体里有不认识的键时
    """
    raw = await request.body()
    try:
        parsed = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        # ⚠️ **不是合法 JSON** → 交给 pydantic 报 422（**不重复诊断**）。
        return
    if not isinstance(parsed, dict):
        return
    unknown = sorted(set(parsed) - set(CandidateDecisionIn.model_fields))
    if unknown:
        raise ReasonedError(
            # ⚠️ **422**（不是 409 族 · 那是「你写错了」）
            422,
            f"请求体里有不认识的键：{unknown}"
            f"（允许的键：{sorted(CandidateDecisionIn.model_fields)}）",
            reason=candidates.REASON_UNKNOWN_FIELD,
        )


def _settings(request: Request) -> Settings:
    """从应用状态里取配置。

    :param request: 请求
    :returns: 配置
    """
    return request.app.state.settings


def _clock(request: Request) -> Clock:
    """从应用状态里取时钟。

    :param request: 请求
    :returns: 时钟
    """
    return request.app.state.clock


def _now(request: Request) -> str:
    """当前时间戳（**由注入的时钟提供** → 可断言）。

    :param request: 请求
    :returns: ISO 8601 时间戳
    """
    return iso_timestamp(_clock(request).now())


def _http_error(exc: Exception) -> HTTPException:
    """把领域异常映射成 HTTP 状态码。

    :param exc: 领域异常
    :returns: HTTP 异常
    """
    if isinstance(exc, repository.JobNotFoundError | repository.MaterialNotFoundError):
        return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    if isinstance(exc, repository.DuplicateMaterialError):
        # ⚠️ **冲突一律带结构化的拒因码**（审计 **BK3** · P3）→ 前端**读字段**。
        return ConflictError(str(exc), reason=CONFLICT_REASON_DUPLICATE_MATERIAL)
    if isinstance(exc, repository.MaterialStateConflictError):
        # ⚠️ **素材的状态位不允许做这件事**（如：没审核过就导出）→ **409**。
        return ConflictError(str(exc), reason=CONFLICT_REASON_MATERIAL_STATE_CONFLICT)
    if isinstance(exc, repository.ReviewFieldMissingError):
        return HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc))
    if isinstance(exc, UnknownLicenseError):
        return ConflictError(str(exc), reason=CONFLICT_REASON_LICENSE_UNKNOWN)
    if isinstance(exc, StageTransitionError):
        # ⚠️ **stage 类冲突也要带机器可读的拒因码**（审计 **BI2** · P3）：
        # 以前 stage 类 409 **一个码都没有** → 前端只能按**中文措辞**分流
        # （「别人改过」与「你写错了阶段」分不开）→ 现在打**码**（**不锁措辞**）。
        # ⚠️ **响应体是结构化的**（审计 **BK3** · P3）→ `reason` **单独成字段**。
        return ConflictError(f"[{exc.reason}] {exc}", reason=exc.reason)
    if isinstance(exc, MaterialStatusTransitionError):
        # ⚠️ **素材状态的迁移不合法**（跳级 / 回退 / 复活）→ **409** + 机器可读的拒因码
        # （审计 **BM1** · 与 `jobs.status` 族**分开** → 前端能分辨两族语义）。
        return ConflictError(f"[{exc.reason}] {exc}", reason=exc.reason)
    if isinstance(exc, JobStatusTransitionError):
        # ⚠️ **status 迁移不合法也要有语义**（审计 **BD1** · P2）：
        # 「把终态（done / failed / canceled）覆盖成别的状态」被拒
        # → **409**（**不是** 500 · **不是**静默覆盖）。
        # ⚠️ **也带机器可读的拒因码**（审计 **BI2** · P3 · 与 stage 族**分开**）。
        return ConflictError(f"[{exc.reason}] {exc}", reason=exc.reason)
    if isinstance(exc, repository.JobConflictError):
        # ⚠️ **并发冲突也要有语义**（审计 **BC1** / **BD1** · P2）：「拿陈旧 status 回写」被拒
        # → **409**（**不是** 500 · **不是**静默覆盖）。
        # ⚠️ **detail 带上机器可读的拒因码**（审计 **BH2** · P3）：`[<reason>]` 前缀
        # → 守门断言打**码**（**不锁中文措辞**）→ 措辞打磨不该让守门变红。
        return ConflictError(f"[{exc.reason}] {exc}", reason=exc.reason)
    if isinstance(exc, sqlite3.IntegrityError):
        # ⚠️ **同类冲突要有语义**（审计 **BA3**）：id 撞了 → **409**，**不是** 500。
        return ConflictError(str(exc), reason=CONFLICT_REASON_INTEGRITY_CONFLICT)
    if isinstance(exc, sqlite3.OperationalError):
        # ⚠️ **库结构过旧 → 给一句**人话**（审计 **BI6** · P3）：
        # 旧写法让 `sqlite3.OperationalError` **未捕获** → HTTP **500** + 一句
        # 「table materials has no column named artist」（**用户看不懂**）。
        # → 现在把**原因**与**怎么办**一起说出来（**状态码仍是 500**：这是**服务端**
        # 的数据问题，**不是**调用方的请求问题）。
        return HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=(
                f"库结构与当前版本不符（{exc}）"
                "→ 本项目**没有迁移机制** → 请**重建库**"
                "（删掉 workspace/tool.db 后重启服务；"
                "旧库里的素材**需要重新登记**）"
            ),
        )
    if isinstance(exc, ValueError):
        return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    if isinstance(exc, InvalidIdentifierError | NonAsciiFilenameError):
        return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    raise exc


def create_app(
    settings: Settings | None = None,
    *,
    clock: Clock | None = None,
) -> FastAPI:
    """建应用（**建库 / 建表**在这里做一次）。

    :param settings: 运行配置（**默认**工作区 = `workspace/`、绑定 `127.0.0.1`）
    :param clock: 注入的时钟（**默认**真实时钟；测试注入固定时钟）
    :returns: FastAPI 应用
    """
    resolved_settings = (
        settings if settings is not None else Settings(workspace_root=Path("workspace"))
    )
    resolved_clock = clock if clock is not None else SystemClock()
    db.init_db(resolved_settings.db_path)

    app = FastAPI(title="DanceTool 工具端 API", version=API_VERSION)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(ALLOWED_CORS_ORIGINS),
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.state.settings = resolved_settings
    app.state.clock = resolved_clock

    # ⚠️ **409 的响应体 = 结构化**（审计 **BK3** · P3）：
    # `{"detail": "…", "reason": "<码>"}` → 前端**读字段**、**不解析字符串**。
    @app.exception_handler(ReasonedError)
    async def _handle_reasoned(_request: Request, exc: ReasonedError) -> JSONResponse:
        """把一条带拒因码的错误渲染成**结构化**的响应体。

        :param _request: 请求（**不用**）
        :param exc: 带拒因码的错误
        :returns: 响应
        """
        return JSONResponse(
            status_code=exc.status_code,
            content={"detail": exc.detail, "reason": exc.reason},
        )

    @app.exception_handler(ConflictError)
    async def _handle_conflict(_request: Request, exc: ConflictError) -> JSONResponse:
        """把一条带拒因码的冲突渲染成**结构化**的响应体。

        :param _request: 请求（**不用**）
        :param exc: 带拒因码的冲突
        :returns: 响应
        """
        return JSONResponse(
            status_code=exc.status_code,
            content={"detail": exc.detail, "reason": exc.reason},
        )

    # ── 健康 ────────────────────────────────────────────────────────────
    @app.get("/api/health", response_model=Health)
    def health() -> Health:
        """存活检查。"""
        return Health(status="ok", version=API_VERSION)

    # ── 作业 ────────────────────────────────────────────────────────────
    @app.post("/api/jobs", response_model=JobOut, status_code=status.HTTP_201_CREATED)
    def create_job(body: JobCreate, request: Request) -> dict[str, Any]:
        """**新建作业**（入队即 `queued` · `imported`）。"""
        current_settings = _settings(request)
        moment_dt = _clock(request).now()
        moment = iso_timestamp(moment_dt)
        # ⚠️ **短随机**（实施计划 §6.1 · 审计 **BA3**）：**不许**用进程内自增计数器
        # → 服务**重启**后同秒再建作业会**撞主键** → `sqlite3.IntegrityError` → **HTTP 500**。
        random_part = secrets.token_hex(3)
        job_id = f"job_{moment_dt.astimezone(UTC):%Y%m%dT%H%M%SZ}_{random_part}"
        try:
            with db.session(current_settings.db_path) as conn:
                return repository.create_job(
                    conn,
                    job_id=job_id,
                    title=body.title,
                    source_kind=body.source_kind,
                    source=body.source,
                    queue=body.queue,
                    out_dir=f"jobs/{job_id}",
                    now=moment,
                )
        except Exception as exc:
            raise _http_error(exc) from exc

    @app.post("/api/imports", response_model=ImportResult, status_code=status.HTTP_201_CREATED)
    def create_import(body: ImportRequest, request: Request) -> dict[str, Any]:
        """**导入**（**一次登记素材 + 建一条作业** · **一个事务** · 方案 §5.4）。

        ⚠️ **为什么必须是一次**：不许出现「素材登记了、作业没建」的孤儿
        → 素材登记与作业创建**要么都成立、要么都不成立**。
        """
        current_settings = _settings(request)
        workspace = Workspace(root=current_settings.workspace_root)
        moment_dt = _clock(request).now()
        moment = iso_timestamp(moment_dt)
        # ⚠️ **短随机**（实施计划 §6.1 · 审计 **BA3**）：**不许**用进程内自增计数器
        # → 服务**重启**后同秒再建作业会**撞主键** → **HTTP 500**。
        random_part = secrets.token_hex(3)
        job_id = f"job_{moment_dt.astimezone(UTC):%Y%m%dT%H%M%SZ}_{random_part}"
        material = body.material
        try:
            # ⚠️ **两行的 `source_kind` 必须一致**（审计 **BK1** · **P2**）：
            # 旧写法「素材那份优先、请求级那份丢弃」→ 素材行可以落**任意字符串**
            # （不受取值机约束）→ 而作业行落**受约束**的那一份 → **两行不一致**
            # （来源记录被静默改写 · **不报错**）。
            # → 口径**写死**在 `stages.resolve_source_kind`（**唯一一处**）：
            #   素材**没带** → 两行都用请求级那份；**带了但不一致** → **当场拒**（400）。
            resolved_source_kind = resolve_source_kind(body.source_kind, material.source_kind)
            with db.session(current_settings.db_path) as conn:
                job_row, material_row = repository.create_import(
                    conn,
                    workspace=workspace,
                    job_id=job_id,
                    source_kind=resolved_source_kind,
                    source=body.source,
                    title=body.title or material.song,
                    queue=body.queue,
                    material=repository.ImportMaterial(
                        material_id=material.id,
                        song=material.song,
                        artist=material.artist,
                        version_type=material.version_type,
                        source_url=material.source_url,
                        license=material.license,
                        license_evidence_filename=material.license_evidence_filename,
                        license_evidence_base64=material.license_evidence_base64,
                        reviewer=material.reviewer,
                        reviewed_at=material.reviewed_at,
                        source_captured_at=material.source_captured_at,
                        # ⚠️ **与作业行同值**（审计 **BK1** · **P2**）→ 两行**不许各说各话**。
                        # ⚠️ **素材内容类型**（审计 **BV1** · **P2**）：**登记真值**原样落库
                        # → 组包时**原样使用**（**不许推导**）。
                        content_kind=material.content_kind,
                        source_kind=resolved_source_kind,
                        stage_rotation=material.stage_rotation,
                    ),
                    now=moment,
                )
            return {"job": job_row, "material": material_row}
        except Exception as exc:
            raise _http_error(exc) from exc

    @app.get("/api/import-fields", response_model=list[ImportFieldOut])
    def list_import_fields() -> list[dict[str, Any]]:
        """**必填来源字段清单**（**唯一真相源 = `stages.REVIEW_FIELDS`**）。

        ⚠️ **前端按它渲染**（**不自带清单**）→ 后端加一项必填 → 前端**自动**多一个输入框
        → 「两处各说各话」**不可能**（审计 **BH2** 的同一族病灶）。
        """
        return [
            {
                "name": name,
                "label": REVIEW_FIELD_LABELS[name],
                "kind": REVIEW_FIELD_KINDS.get(name, "text"),
                "required": True,
            }
            for name in REVIEW_FIELDS
        ]

    @app.get("/api/job-statuses", response_model=JobStatusRulesOut)
    def list_job_statuses() -> dict[str, Any]:
        """**作业状态的取值机 + 两个派生集合**（唯一真相源 = `stages` · 审计 **BK4** · P3）。

        ⚠️ **为什么前端不许自带一份**：`JobQueue.tsx` 与 `App.tsx` 曾经**各写一份**
        作业状态字面量（`'failed'` / `'canceled'` / `'done'`）→ **各说各话**
        → 现在**从这一端点取** → **一份真相源**（与导出状态**同款做法**）。

        :returns: 状态集合 + 可重试 / 可取消 + 「取消」的目标状态
        """
        return {
            "statuses": list(JOB_STATUSES),
            "retryable": list(REQUEUE_SOURCES),
            "cancellable": list(CANCELLABLE_JOB_STATUSES),
            "cancel_status": JOB_STATUS_CANCELLED,
        }

    @app.get("/api/conflict-reasons", response_model=dict[str, str])
    def list_conflict_reasons() -> dict[str, str]:
        """**拒因码 → 类别**（唯一真相源 = `stages.CONFLICT_REASON_CATEGORIES`）。

        ⚠️ **为什么前端要这个端点**（审计 **BK3** · P3）：前端要**分流**
        「**别人改过**（请刷新）」与「**你写错了**（改请求）」与「**状态冲突**」
        → 它**不许自带一份码表**（自带 = 两处各说各话）→ **从后端取**。

        :returns: 拒因码 → 类别
        """
        return dict(CONFLICT_REASON_CATEGORIES)

    @app.get("/api/material-exportable-statuses", response_model=list[str])
    def list_exportable_material_statuses() -> list[str]:
        """**允许导出（建导出作业）的素材状态**
        （**唯一真相源 = `stages.EXPORTABLE_MATERIAL_STATUSES`**）。

        ⚠️ **为什么前端不许自带一份**（审计 **BI5** · P3）：前端原来把「导出」按钮
        钉死在 `status === 'reviewed'` → **比后端窄**（后端还许 `exported`）
        → 「两处各说各话」→ 现在前端**从这一端点取** → **一份真相源**。
        """
        return list(EXPORTABLE_MATERIAL_STATUSES)

    @app.get("/api/section-labels", response_model=list[str])
    def list_section_labels() -> list[str]:
        """**段落标签的取值机**（唯一真相源 = schema · **由生成物推导**）。

        ⚠️ **前端不许自带一份**：自带 = **两处各说各话**（schema 改了这里没改）
        → 界面能选、后端不认（**不报错**）。
        """
        return list(annotation_write.section_labels())

    @app.get("/api/content-kinds", response_model=list[ContentKindOut])
    def list_content_kinds() -> list[dict[str, Any]]:
        """**素材内容类型**的取值机（唯一真相源 = **schema 生成物** · 审计 **BV1** · **P2**）。

        ⚠️ **前端不许自带一份**（自带 = **两处各说各话**）：schema 改了一个取值、
        前端还在 → **界面能选、后端不认**（**不报错**）→ 现在**从这一端点取**。

        ⚠️ **为什么它必须是「登记真值」而不是「推导值」**：`source.kind` 是
        **权属记录字段**（`AGENTS.md` §5 规则 4）→ 旧写法按 `version_type` 推导
        → **编造的权属记录** → 现在**由人选**（导入表单里选）。

        :returns: 取值机的一项一项（**键 = 取值机里的那一个** · 标签 = 后端给的措辞）
        """
        return [{"key": key, "label": CONTENT_KIND_LABELS.get(key, key)} for key in CONTENT_KINDS]

    @app.get("/api/stage-rotation-presets", response_model=list[StageRotationPresetOut])
    def list_stage_rotation_presets() -> list[dict[str, Any]]:
        """**机位四档**（**唯一真相源 = `pipeline.ingest.STAGE_ROTATION_PRESETS`**）。

        ⚠️ **档位名的措辞是红线**（`AGENTS.md` §3.1）：一律「**舞者**左侧 / 舞者**右侧**」
        → 写成「舞台左侧 / 舞台右侧」= 观众视角 → 8 点方位整体差 180° 且**不报错**。
        """
        return [
            {"key": preset.key, "label": preset.label, "radians": preset.radians}
            for preset in STAGE_ROTATION_PRESETS
        ]

    @app.get("/api/jobs", response_model=list[JobOut])
    def list_jobs(
        request: Request,
        status_filter: str | None = Query(default=None, alias="status"),
        queue: str | None = None,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        """**列作业**（可按状态 / 队列筛选）。"""
        current_settings = _settings(request)
        with db.session(current_settings.db_path) as conn:
            return repository.list_jobs(conn, status=status_filter, queue=queue, limit=limit)

    @app.get("/api/jobs/{job_id}", response_model=JobOut)
    def get_job(job_id: str, request: Request) -> dict[str, Any]:
        """**看一条作业**（stage / progress / error）。"""
        current_settings = _settings(request)
        with db.session(current_settings.db_path) as conn:
            job = repository.get_job(conn, job_id)
        if job is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail=f"作业不存在：{job_id}"
            )
        return job

    @app.patch("/api/jobs/{job_id}", response_model=JobOut)
    def update_job(job_id: str, body: JobProgressUpdate, request: Request) -> dict[str, Any]:
        """**回写作业的状态与进度**（**stage 机**：不许跳级 / 不许回退）。"""
        current_settings = _settings(request)
        try:
            with db.session(current_settings.db_path) as conn:
                return repository.update_job(
                    conn,
                    job_id,
                    stage=body.stage,
                    progress=body.progress,
                    status=body.status,
                    # ⚠️ **比较基准 = 调用方读到的旧 status**（审计 **BD1** · P2）：
                    # 客户端**必须**带上它读到的旧值 → 跨调用间隙的陈旧回写**当场被拒**。
                    expected_status=body.expected_status,
                    # ⚠️ **租约世代**（审计 **BE2**）：作业**已被领用过**时，
                    # 写 `status` / `stage` **必须**带上「本次领用的凭据」→ 缺它 **400**。
                    expected_lease_epoch=body.expected_lease_epoch,
                    # ⚠️ **「未提供」≠「显式 null」**（审计 **BA5**）→ 显式 null = **清空**。
                    error=(body.error if "error" in body.model_fields_set else repository.UNSET),
                    now=_now(request),
                )
        except Exception as exc:
            raise _http_error(exc) from exc

    @app.post("/api/jobs/{job_id}/retry", response_model=JobOut)
    def retry_job(job_id: str, body: JobRetryRequest, request: Request) -> dict[str, Any]:
        """**重试**：把**终态**作业搬回 `queued`（**显式入口** · 审计 **BE3** · P3）。

        ⚠️ **不许**走普通回写（单调状态机的**终态出边为空** → 普通回写**没有合法迁移**）
        → 这里走 `repository.requeue_job`（与崩溃恢复**同款**的显式入口）。
        ⚠️ **必须带 `expected_status`**（调用方读到的旧值）→ 不匹配 **409**。
        """
        current_settings = _settings(request)
        try:
            with db.session(current_settings.db_path) as conn:
                return repository.requeue_job(
                    conn,
                    job_id,
                    expected_status=body.expected_status,
                    now=_now(request),
                )
        except Exception as exc:
            raise _http_error(exc) from exc

    @app.post("/api/jobs/{job_id}/clear-error", response_model=JobOut)
    def clear_job_error(
        job_id: str, body: JobClearErrorRequest, request: Request
    ) -> dict[str, Any]:
        """**人工清错**：清空一条**失败**作业的 `error`（**显式入口** · 审计 **BG1**）。

        ⚠️ **为什么是独立端点**：作业**已被领用**时，普通回写（`PATCH /api/jobs/{id}`）
        **必须**带「本次领用的凭据」→ **人工拿不出凭据** → 「清掉失败原因」**无路可走**
        → 这里走 `repository.clear_job_error`（与「重试」**同款**的显式入口）。
        ⚠️ **必须带 `expected_status`**（调用方读到的旧值）→ 不匹配 **409**；
        ⚠️ **只许** `failed` → 别的状态 **422**；
        ⚠️ **不改 `status`** → **不碰状态机** → **终态出边保持为空**。
        """
        current_settings = _settings(request)
        try:
            with db.session(current_settings.db_path) as conn:
                return repository.clear_job_error(
                    conn,
                    job_id,
                    expected_status=body.expected_status,
                    now=_now(request),
                )
        except Exception as exc:
            raise _http_error(exc) from exc

    # ── 素材 ────────────────────────────────────────────────────────────
    @app.post("/api/materials", response_model=MaterialOut, status_code=status.HTTP_201_CREATED)
    def register_material(body: MaterialRegister, request: Request) -> dict[str, Any]:
        """**素材登记**（**审核字段必填** + **凭证落盘** → `pipeline.store.attach_license`）。"""
        current_settings = _settings(request)
        workspace = Workspace(root=current_settings.workspace_root)
        try:
            with db.session(current_settings.db_path) as conn:
                return repository.register_material(
                    conn,
                    workspace=workspace,
                    material_id=body.id,
                    song=body.song,
                    # ⚠️ **艺人必须真的落库**（审计 **BI1** · P2）：旧写法**漏传**
                    # → 请求收下了 `artist`、返回 **201**、但库里那一列是空串
                    # → 组包时 `song.artist` 为空 · 素材库**搜不到艺人** → **不报错**。
                    artist=body.artist,
                    version_type=body.version_type,
                    source_url=body.source_url,
                    license=body.license,
                    license_evidence_filename=body.license_evidence_filename,
                    license_evidence_base64=body.license_evidence_base64,
                    reviewer=body.reviewer,
                    reviewed_at=body.reviewed_at,
                    now=_now(request),
                    source_kind=body.source_kind,
                    source_captured_at=body.source_captured_at,
                    # ⚠️ **素材内容类型**（审计 **BV1** · **P2**）：**登记真值**
                    # → 组包时**原样使用**（旧写法按 `version_type` **推导** = 编造权属记录）。
                    content_kind=body.content_kind,
                    stage_rotation=body.stage_rotation,
                )
        except Exception as exc:
            raise _http_error(exc) from exc

    @app.post(
        "/api/materials/{material_id}/export",
        response_model=JobOut,
        status_code=status.HTTP_201_CREATED,
    )
    def create_export_job(material_id: str, request: Request) -> dict[str, Any]:
        """**为一条素材建导出作业**（`queue='export'` · `stage='reviewed'`）。

        ⚠️ **导出的作业由谁创建** = **这里**（方案 §5.4 · 实施计划 §6.3）。
        ⚠️ **前提**：素材**必须已过人工审核** → 否则 **409**。
        ⚠️ **导出轨的处理器仍未实现**（属 **T27**）→ 撞上**明确失败**并留痕（不谎报完成）。
        """
        current_settings = _settings(request)
        moment_dt = _clock(request).now()
        moment = iso_timestamp(moment_dt)
        random_part = secrets.token_hex(3)
        job_id = f"job_{moment_dt.astimezone(UTC):%Y%m%dT%H%M%SZ}_{random_part}"
        try:
            with db.session(current_settings.db_path) as conn:
                return repository.create_export_job(
                    conn,
                    job_id=job_id,
                    material_id=material_id,
                    now=moment,
                )
        except Exception as exc:
            raise _http_error(exc) from exc

    @app.post("/api/materials/takedown", response_model=TakedownResult)
    def takedown_materials(body: BatchTakedown, request: Request) -> TakedownResult:
        """**批量下架**（`AGENTS.md` §5 规则 5）。"""
        current_settings = _settings(request)
        try:
            with db.session(current_settings.db_path) as conn:
                taken = repository.takedown_materials(conn, body.ids, _now(request))
        except Exception as exc:
            raise _http_error(exc) from exc
        return TakedownResult(taken_down=taken, count=len(taken))

    @app.get("/api/materials", response_model=list[MaterialOut])
    def list_materials(
        request: Request,
        status_filter: str | None = Query(default=None, alias="status"),
        version_type: str | None = None,
        q: str | None = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        """**列素材**（筛选 + 搜索）。"""
        current_settings = _settings(request)
        with db.session(current_settings.db_path) as conn:
            return repository.list_materials(
                conn, status=status_filter, version_type=version_type, query=q, limit=limit
            )

    @app.get("/api/materials/{material_id}", response_model=MaterialOut)
    def get_material(material_id: str, request: Request) -> dict[str, Any]:
        """**看一条素材**。"""
        current_settings = _settings(request)
        with db.session(current_settings.db_path) as conn:
            material = repository.get_material(conn, material_id)
        if material is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail=f"素材不存在：{material_id}"
            )
        return material

    @app.get("/api/materials/{material_id}/package")
    def read_material_package(material_id: str, request: Request) -> Response:
        """**取素材包**（**原样**返回 `package.json`）—— 编辑台的数据来源（**只读**）。

        ⚠️ **不许返回空包**：素材不存在 / 包不在位 → **404 + 拒因码**
        （返回一个空壳包 = 前端拿到「看起来正常」的数据 → 后面每一步都错、且**不报错**）。
        """
        current_settings = _settings(request)
        with db.session(current_settings.db_path) as conn:
            if repository.get_material(conn, material_id) is None:
                raise NotFoundError(
                    f"素材不存在：{material_id}",
                    reason=editor.READ_REASON_MATERIAL_NOT_FOUND,
                )
        try:
            raw = editor.read_package_bytes(current_settings.workspace_root, material_id)
        except editor.EditorReadError as exc:
            raise _read_error(exc) from exc
        return Response(content=raw, media_type="application/json")

    @app.get("/api/materials/{material_id}/motion/{member_id}")
    def read_material_motion(material_id: str, member_id: str, request: Request) -> Response:
        """**取某成员的运动二进制**（`application/octet-stream`）—— **只读**。

        ⚠️ **路径只由包内容推导**（`choreo.tracks[].data`）→ 解算后**必须仍在素材目录内**
        → 客户端**不能**借这个端点读工作区里的任意文件。
        """
        current_settings = _settings(request)
        with db.session(current_settings.db_path) as conn:
            if repository.get_material(conn, material_id) is None:
                raise NotFoundError(
                    f"素材不存在：{material_id}",
                    reason=editor.READ_REASON_MATERIAL_NOT_FOUND,
                )
        try:
            payload, _relative = editor.read_motion_bytes(
                current_settings.workspace_root, material_id, member_id
            )
        except editor.EditorReadError as exc:
            raise _read_error(exc) from exc
        return Response(content=payload, media_type="application/octet-stream")

    @app.get("/api/materials/{material_id}/proxy")
    def read_material_proxy(material_id: str, request: Request) -> FileResponse:
        """**取代理视频**（**流式**）—— 编辑台的源视频面板用（**只读**）。

        ⚠️ **代理视频在 `jobs/<job_id>/proxy.mp4`**（**按 `jobs.material_id` 反查**）
        → **绝不**把它复制进 `materials/`（源片不进长期库 · `AGENTS.md` §5 规则 2 / 6）。
        ⚠️ **作业目录已清理** → **404 + 拒因码**（源视频不可用）→ 界面据此提示重导入。
        """
        current_settings = _settings(request)
        with db.session(current_settings.db_path) as conn:
            if repository.get_material(conn, material_id) is None:
                raise NotFoundError(
                    f"素材不存在：{material_id}",
                    reason=editor.READ_REASON_MATERIAL_NOT_FOUND,
                )
            job = repository.find_latest_job_for_material(conn, material_id)
        proxy_path = editor.read_proxy_path(
            current_settings.workspace_root, job["id"] if job is not None else None
        )
        if proxy_path is None:
            raise NotFoundError(
                "源视频不可用（作业产物已清理）",
                reason=editor.READ_REASON_PROXY_UNAVAILABLE,
            )
        return FileResponse(proxy_path, media_type="video/mp4")

    @app.patch("/api/materials/{material_id}/annotations")
    def patch_material_annotations(
        material_id: str, body: AnnotationPatchIn, request: Request
    ) -> dict[str, Any]:
        """**写回标注**（实施计划 **T23** · 标注台）—— 合并进素材包并落盘。

        ⚠️ **只写这一个素材的 package.json**：路径**由 material_id 推导**
        （客户端**不能**指定路径 → 目录穿越在后端就被拒）。
        ⚠️ **合并后过 schema 校验**（复用 pipeline.assemble.validate_package）
        → 不合契约 → **不落盘** + 拒因码。
        ⚠️ **列出的键整块替换**；没列的键**原样保留**。
        """
        current_settings = _settings(request)
        with db.session(current_settings.db_path) as conn:
            if repository.get_material(conn, material_id) is None:
                raise NotFoundError(
                    f"素材不存在：{material_id}",
                    reason=annotation_write.WRITE_REASON_MATERIAL_NOT_FOUND,
                )
        # ⚠️ **每一块都可缺省**：缺省 = **那一块不动**（合并语义 · 计划 §7.4）。
        patch = {
            "beats": body.beats,
            "downbeats": body.downbeats,
            "eight_counts": body.eight_counts,
            "sections": body.sections,
            "point_part": body.point_part,
            "cues": body.cues,
            "facing_overrides": body.facing_overrides,
            "formation_events": body.formation_events,
        }
        provided = body.model_fields_set
        for key in (
            "beats",
            "downbeats",
            "eight_counts",
            "sections",
            "cues",
            "facing_overrides",
            "formation_events",
        ):
            if key not in provided:
                patch.pop(key, None)
        # ⚠️ **point_part 显式传 null = 「取消招牌动作」** → 与「没传」要分得开。
        if "point_part" not in provided:
            patch.pop("point_part", None)
        # ⚠️ **不认识的键**一起交下去 → 落盘层判（400 + 拒因码 · 不静默丢掉）。
        patch.update(body.model_extra or {})
        try:
            merged = annotation_write.write_annotations(
                current_settings.workspace_root, material_id, patch
            )
        except annotation_write.AnnotationWriteError as exc:
            raise _write_error(exc) from exc
        # ⚠️ **刷新 `materials.updated_at`**（审计 **BU5 · P3**）：写回了 → 素材**被编辑过**
        # → 素材库的「最近更新」排序**不许说谎**（时间由宿主注入 → 不引入第二个时间源）。
        with db.session(current_settings.db_path) as conn:
            repository.touch_material(conn, material_id, _now(request))
        return merged

    # ── 候选（阶段 ⑦ · 实施计划 **T26**）────────────────────────────────
    @app.get("/api/candidates/kinds", response_model=list[CandidateKindOut])
    def list_candidate_kinds() -> list[dict[str, Any]]:
        """**候选类别的取值机**（唯一真相源 = **管线那一份** · 实施计划 **T26**）。

        ⚠️ **前端不许自带一份**（与 `content-kinds` / 作业状态同款口径）：
        候选类别决定「**接受**写回包的哪一块」→ 两处各说各话 = 界面能选、后端不认
        （**不报错**）→ 那是本项目最贵的那类洞。
        """
        return [{"key": key, "label": label} for key, label in candidates.candidate_kinds()]

    @app.get("/api/candidates/edit-keys", response_model=list[CandidateEditKeysOut])
    def list_candidate_edit_keys() -> list[dict[str, Any]]:
        """**每个候选类别支持哪些改稿键**（唯一真相源 = 后端 · 审计 **CA1 · P3**）。

        ⚠️ **为什么要有这个出口**：后端**按类别限制**可改的键 → 前端**不知道**
        → 界面上给出的操作**必被 422 拒**（例：给 8 拍组填「备注」）
        → 另一头「8 拍组改 `end`」在界面上**根本不可达**。
        → 现在把**这份清单给出去** → 前端**从它派生**要渲染哪些字段
        → **前端不许自带一份**（自带 = 两处各说各话 · **不报错**）。
        """
        return [
            {"kind": kind, "keys": list(keys)} for kind, keys in candidates.candidate_edit_keys()
        ]

    @app.get("/api/materials/{material_id}/candidates", response_model=CandidateListOut)
    def list_material_candidates(material_id: str, request: Request) -> dict[str, Any]:
        """**列这条素材的候选**（待处理 / 已接受 / 已拒绝）。

        ⚠️ **真实数据**：候选由管线产出 → **组包成功时**复制到
        `materials/<id>/candidates.json`（`jobs/` **用完即删** → 不复制就没了）。

        ⚠️ **拒绝过的不再出现**（计划 §10.2 第 5 条：「避免下次又被提出来」）。
        """
        current_settings = _settings(request)
        with db.session(current_settings.db_path) as conn:
            if repository.get_material(conn, material_id) is None:
                raise NotFoundError(
                    f"素材不存在：{material_id}",
                    reason=candidates.REASON_MATERIAL_NOT_FOUND,
                )
        try:
            return candidates.list_candidates(current_settings.workspace_root, material_id)
        except candidates.CandidateError as exc:
            raise ReasonedError(exc.status_code, exc.detail, reason=exc.reason) from exc

    @app.post(
        "/api/materials/{material_id}/candidates/{candidate_id}/decision",
        response_model=CandidateDecisionOut,
        # ⚠️ **依赖先于请求体校验跑** → 不认识的键 → **422 + 拒因码**
        #   （审计 **BZ1 · P2**；模型层 `extra="forbid"` 是**第二道**）。
        dependencies=[Depends(_reject_unknown_candidate_fields)],
    )
    def decide_material_candidate(
        material_id: str, candidate_id: str, body: CandidateDecisionIn, request: Request
    ) -> dict[str, Any]:
        """**对一条候选做决策**（**接受 / 改后接受 / 拒绝** · 实施计划 **T26**）。

        ⚠️ **写回落点按类别分别对待**（**不许一刀切**）：
        `formation_change` → `choreo.formation_events[]` ·
        `facing_block` → `annotations.cues[]`（⚠️ **不是** sections）·
        `eight_count` → `beats.eight_counts[]`
        （**先查**写回允许集里有没有 **`eight_counts`** —— 守卫查的键 = 真正写回的键 ·
        审计 **BZ6**）·
        `low_confidence` → **没有**写回落点（**只标记已处理**）。

        ⚠️ **候选不许自动变成正式标注**（`AGENTS.md` §7.2）→ 这里是**人的动作**。

        ⚠️ **每条决策都带耗时**（`elapsed_ms` 必填 · 计划 §10.3 的验收指标）。

        :param material_id: 素材 id
        :param candidate_id: 候选 id（**由后端派生** · 客户端不许自己拼）
        :param body: 请求体
        :param request: 请求
        :returns: 决策结果
        """
        current_settings = _settings(request)
        with db.session(current_settings.db_path) as conn:
            if repository.get_material(conn, material_id) is None:
                raise NotFoundError(
                    f"素材不存在：{material_id}",
                    reason=candidates.REASON_MATERIAL_NOT_FOUND,
                )
        try:
            result = candidates.decide_candidate(
                current_settings.workspace_root,
                material_id,
                candidate_id,
                decision=body.decision,
                elapsed_ms=body.elapsed_ms,
                start=body.start,
                end=body.end,
                note=body.note,
                now=_now(request),
            )
        except candidates.CandidateError as exc:
            raise ReasonedError(exc.status_code, exc.detail, reason=exc.reason) from exc
        # ⚠️ **改了包才刷新 `updated_at`**（审计 **BU5** 的同款口径）：
        #   「拒绝」与「只标记已处理」**没有改包** → 素材库的「最近更新」不许说谎。
        if result["package_updated"]:
            with db.session(current_settings.db_path) as conn:
                repository.touch_material(conn, material_id, _now(request))
        return result

    @app.put("/api/materials/{material_id}/motion/{member_id}")
    async def put_material_motion(
        material_id: str, member_id: str, request: Request
    ) -> dict[str, Any]:
        """**写回某成员的运动二进制**（实施计划 **T24** · 标注台）—— **原子**落盘。

        ⚠️ **请求体是裸二进制**（不是 JSON）→ 走 `request.body()` 取
        → **不进**「请求模型字段覆盖」那张对照表（那张表守的是**模型字段**；
        这里的载荷**没有字段**，只有字节 → 守的是**长度**）。

        ⚠️ **路径只由包内容推导**（`choreo.tracks[].data`）→ 客户端**不能**指定路径
        → 目录穿越在后端就被拒；**写回目标必须落在 `motion/` 之内**（审计 **BU4**）。

        ⚠️ **长度必须与轨长相符**（`AGENTS.md` §3.3）→ 不符 = **数据损坏**
        → **400 + 拒因码**，**原文件一个字节都不动**。

        ⚠️ **原子写**（审计 **BS1 / BT3**）：写盘失败时**原文件逐字节不变**。

        ⚠️ **本端点不带朝向登记** → **登记与写回必须同一个请求**
        → 带登记的写回走 `PUT /api/materials/{id}/motion`（批量端点 · 审计 **BU3**）。
        """
        current_settings = _settings(request)
        with db.session(current_settings.db_path) as conn:
            if repository.get_material(conn, material_id) is None:
                raise NotFoundError(
                    f"素材不存在：{material_id}",
                    reason=motion_write.WRITE_REASON_MATERIAL_NOT_FOUND,
                )
        payload = await request.body()
        try:
            relative = motion_write.write_motion_bytes(
                current_settings.workspace_root, material_id, member_id, payload
            )
        except motion_write.MotionWriteError as exc:
            raise ReasonedError(exc.status_code, exc.detail, reason=exc.reason) from exc
        # ⚠️ **刷新 `materials.updated_at`**（审计 **BU5 · P3**）：写回了 → 素材**被编辑过**
        # → 素材库的「最近更新」排序**不许说谎**（时间由宿主注入 → 不引入第二个时间源）。
        with db.session(current_settings.db_path) as conn:
            material = repository.touch_material(conn, material_id, _now(request))
        return {
            "member_id": member_id,
            "data": relative,
            "bytes": len(payload),
            "updated_at": material["updated_at"],
        }

    @app.put("/api/materials/{material_id}/motion")
    def put_material_motion_batch(
        material_id: str, body: MotionBatchIn, request: Request
    ) -> dict[str, Any]:
        """**批量写回运动数据**（+ **可选**携带朝向覆盖登记）—— 实施计划 **T24**。

        ⚠️ **为什么要有这个端点**（审计 **BU2 / BU3 · P3**）：
        ① **批量原子**：多成员批量翻转若中途失败 → 前 k−1 个**已落盘**、第 k 个没改
        → 素材停在**半改状态**，且**重做会重复登记** → 现在**要么全成、要么全不成**；
        ② **登记与写回同一个请求**：登记与数据**分开两次请求** → 数据已改、登记未写
        → 不变式 ⑧ **假红** → 现在**同一个请求**里一起落盘
        （`package.json` 写失败 → **二进制回滚** → 两者**不会**分叉）。

        ⚠️ **登记由前端算好**（core 的 `recordFacingOverride` 语义）→ 后端**只校验与落盘**。

        ⚠️ **失败不许静默**：错误正文写明「**已全部回滚，没有任何成员被改动**」。

        :param material_id: 素材 id
        :param body: 请求体（成员列表 + 可选的登记列表）
        :param request: 请求
        :returns: 写回结果
        """
        current_settings = _settings(request)
        with db.session(current_settings.db_path) as conn:
            if repository.get_material(conn, material_id) is None:
                raise NotFoundError(
                    f"素材不存在：{material_id}",
                    reason=motion_write.WRITE_REASON_MATERIAL_NOT_FOUND,
                )
        entries = [
            motion_write.decode_entry(member.member_id, member.data_base64)
            for member in body.members
        ]
        try:
            result = motion_write.write_motion_batch(
                current_settings.workspace_root,
                material_id,
                entries,
                facing_overrides=body.facing_overrides,
            )
        except motion_write.MotionWriteError as exc:
            raise ReasonedError(exc.status_code, exc.detail, reason=exc.reason) from exc
        # ⚠️ **刷新 `materials.updated_at`**（审计 **BU5 · P3**）。
        with db.session(current_settings.db_path) as conn:
            material = repository.touch_material(conn, material_id, _now(request))
        return {
            "members": list(result.members),
            "facing_overrides": result.facing_overrides,
            "package_updated": result.package_updated,
            "updated_at": material["updated_at"],
        }

    @app.patch("/api/materials/{material_id}/status", response_model=MaterialOut)
    def set_material_status(
        material_id: str, body: MaterialStatusUpdate, request: Request
    ) -> dict[str, Any]:
        """**改状态位**（发布 / 下架）—— **状态机** + **发布前置**（审计 **BM1**）。

        ⚠️ **跳级 / 回退 / 复活** → **409**（`material_status_transition_invalid`）。
        ⚠️ **许可未知 / 审核字段缺失 / 组包产物不在位** → **409**（不许发布）。
        """
        current_settings = _settings(request)
        workspace = Workspace(root=current_settings.workspace_root)
        try:
            with db.session(current_settings.db_path) as conn:
                return repository.set_material_status(
                    conn,
                    material_id,
                    body.status,
                    _now(request),
                    workspace=workspace,
                )
        except Exception as exc:
            raise _http_error(exc) from exc

    @app.patch("/api/materials/{material_id}/content-kind", response_model=MaterialOut)
    def set_material_content_kind(
        material_id: str, body: MaterialContentKindUpdate, request: Request
    ) -> dict[str, Any]:
        """**补录素材内容类型**（**只改这一列** · 审计 **BW3** · **P3**）。

        ⚠️ **为什么要有这个入口**：旧库的行**没有** `content_kind` 真值 → 组包**明确报错**
        （审计 **BV1**）→ 但**诚实报错 ≠ 可修复**（没有补录的路 → 旧素材的**权属记录**
        永久补不回来 · `AGENTS.md` §5 规则 4「今天不记两年后补不上」）。

        ⚠️ **取值机逐字取自 schema 生成物**（`stages.CONTENT_KINDS` → `ContentKindName`）
        → **非法值当场 422**（进不来）。

        ⚠️ **只改这一列**（外加 `updated_at`）→ **不许**顺带改别的。

        ⚠️ **包已组好且内容类型不同 → 409**：包里的 `source.kind` 是**已经落盘的权属记录**
        → 改了库里的登记真值却不同步包 → **两处各说各话、且不报错**
        → 现在**当场拒**（要改就**重新组包**）。

        :param material_id: 素材 id
        :param body: 请求体（**只有** `content_kind`）
        :param request: 请求
        :returns: 更新后的素材行
        """
        current_settings = _settings(request)
        with db.session(current_settings.db_path) as conn:
            if repository.get_material(conn, material_id) is None:
                raise NotFoundError(
                    f"素材不存在：{material_id}",
                    reason=editor.READ_REASON_MATERIAL_NOT_FOUND,
                )
        # ⚠️ **包在位 → 核对包内的 `source.kind`**（不许让包与登记真值分叉）。
        try:
            raw = editor.read_package_bytes(current_settings.workspace_root, material_id)
        except editor.EditorReadError:
            raw = None
        if raw is not None:
            try:
                package = json.loads(raw.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise ReasonedError(
                    status.HTTP_500_INTERNAL_SERVER_ERROR,
                    f"素材 {material_id} 的素材包读不出：{exc}",
                    reason=editor.READ_REASON_PACKAGE_INVALID,
                ) from exc
            source = package.get("source") if isinstance(package, dict) else None
            current_kind = source.get("kind") if isinstance(source, dict) else None
            if current_kind != body.content_kind:
                raise ReasonedError(
                    status.HTTP_409_CONFLICT,
                    f"素材 {material_id} 已经组过包（包内 source.kind = {current_kind!r}）"
                    f"→ 改成 {body.content_kind!r} 会让**包与登记真值分叉**"
                    "（两处各说各话、且不报错）→ 请**重新组包**",
                    reason=CONFLICT_REASON_MATERIAL_STATE_CONFLICT,
                )
        with db.session(current_settings.db_path) as conn:
            try:
                return repository.set_material_content_kind(
                    conn, material_id, body.content_kind, _now(request)
                )
            except ValueError as exc:
                raise ReasonedError(
                    status.HTTP_422_UNPROCESSABLE_ENTITY,
                    str(exc),
                    reason=CONTENT_KIND_INVALID_REASON,
                ) from exc

    @app.patch("/api/materials/{material_id}/members/{member_id}/root")
    def patch_material_member_root(
        material_id: str, member_id: str, body: FormationRootEditIn, request: Request
    ) -> dict[str, Any]:
        """**写回某成员的走位**（实施计划 **T25** · 队形图拖拽的落库通道）。

        ⚠️ **落盘复用 `motion_write` 那一条路径**（原子写 + 回滚 + 长度校验）。
        ⚠️ **帧号 = 全局帧号**（`AGENTS.md` §3.3）→ 越界 **400 + 拒因码**。
        ⚠️ **`kind == "full"` 的成员** → **平移该帧全部关节的水平分量**
        （= 「`hips` 的水平投影」那一条路 → 不会出现「只有髋部被搬过去」）。

        :param material_id: 素材 id
        :param member_id: 成员 id
        :param body: 请求体（逐帧的走位）
        :param request: 请求
        :returns: 写回结果
        """
        current_settings = _settings(request)
        with db.session(current_settings.db_path) as conn:
            if repository.get_material(conn, material_id) is None:
                raise NotFoundError(
                    f"素材不存在：{material_id}",
                    reason=editor.READ_REASON_MATERIAL_NOT_FOUND,
                )
        frames = [{"frame": point.frame, "x": point.x, "z": point.z} for point in body.points]
        try:
            result = formation_write.write_member_root(
                current_settings.workspace_root,
                material_id,
                member_id,
                frames,
            )
        except motion_write.MotionWriteError as exc:
            raise ReasonedError(exc.status_code, exc.detail, reason=exc.reason) from exc
        # ⚠️ **刷新 `materials.updated_at`**（审计 **BU5 · P3**）：素材被编辑过。
        with db.session(current_settings.db_path) as conn:
            material = repository.touch_material(conn, material_id, _now(request))
        return {
            "member_id": result.member_id,
            "data": result.data,
            "bytes": result.bytes,
            "frames": result.frames,
            "updated_at": material["updated_at"],
        }

    @app.patch("/api/materials/{material_id}/members/{member_id}")
    def patch_material_member(
        material_id: str, member_id: str, body: FormationMemberEditIn, request: Request
    ) -> dict[str, Any]:
        """**写回某成员的朝向**（实施计划 **T25** · 拖朝向箭头 → 8 点整数档）。

        ⚠️ **登记与数据同一个请求**（审计 **BU3**）→ `facing_overrides` 随请求落盘
        → 数据改了、登记没改 → 不变式 ⑧ **假红** → 现在**不会分叉**。

        :param material_id: 素材 id
        :param member_id: 成员 id
        :param body: 请求体（逐帧的朝向 + 可选的登记）
        :param request: 请求
        :returns: 写回结果
        """
        current_settings = _settings(request)
        with db.session(current_settings.db_path) as conn:
            if repository.get_material(conn, material_id) is None:
                raise NotFoundError(
                    f"素材不存在：{material_id}",
                    reason=editor.READ_REASON_MATERIAL_NOT_FOUND,
                )
        frames = [{"frame": point.frame, "facing": point.facing} for point in body.facing]
        try:
            result = formation_write.write_member_facing(
                current_settings.workspace_root,
                material_id,
                member_id,
                frames,
                facing_overrides=body.facing_overrides,
            )
        except motion_write.MotionWriteError as exc:
            raise ReasonedError(exc.status_code, exc.detail, reason=exc.reason) from exc
        # ⚠️ **刷新 `materials.updated_at`**（审计 **BU5 · P3**）。
        with db.session(current_settings.db_path) as conn:
            material = repository.touch_material(conn, material_id, _now(request))
        return {
            "member_id": result.member_id,
            "data": result.data,
            "bytes": result.bytes,
            "frames": result.frames,
            "facing_overrides": result.facing_overrides,
            "package_updated": result.package_updated,
            "updated_at": material["updated_at"],
        }

    # ── 需求 ────────────────────────────────────────────────────────────
    @app.get("/api/requests", response_model=list[RequestOut])
    def list_requests(
        request: Request,
        status_filter: str | None = Query(default=None, alias="status"),
    ) -> list[dict[str, Any]]:
        """**列需求**（反馈闭环的记录）。"""
        current_settings = _settings(request)
        with db.session(current_settings.db_path) as conn:
            return repository.list_requests(conn, status=status_filter)

    @app.post("/api/requests", response_model=RequestOut, status_code=status.HTTP_201_CREATED)
    def create_request(body: RequestCreate, request: Request) -> dict[str, Any]:
        """**新建需求**。"""
        current_settings = _settings(request)
        with db.session(current_settings.db_path) as conn:
            return repository.create_request(
                conn,
                song=body.song,
                requester=body.requester,
                source_channel=body.source_channel,
                status=body.status,
                material_id=body.material_id,
                now=_now(request),
            )

    @app.patch("/api/requests/{request_id}", response_model=RequestOut)
    def update_request(request_id: int, body: RequestUpdate, request: Request) -> dict[str, Any]:
        """**更新需求**。"""
        current_settings = _settings(request)
        try:
            with db.session(current_settings.db_path) as conn:
                return repository.update_request(
                    conn,
                    request_id,
                    status=body.status,
                    # ⚠️ **「未提供」≠「显式 null」**（审计 **BA5** · 同类字段）。
                    material_id=(
                        body.material_id
                        if "material_id" in body.model_fields_set
                        else repository.UNSET
                    ),
                    notified_at=(
                        body.notified_at
                        if "notified_at" in body.model_fields_set
                        else repository.UNSET
                    ),
                )
        except Exception as exc:
            raise _http_error(exc) from exc

    # ── 设置 ────────────────────────────────────────────────────────────
    @app.get("/api/settings", response_model=list[SettingOut])
    def list_settings(request: Request) -> list[dict[str, str]]:
        """**列设置**。"""
        current_settings = _settings(request)
        with db.session(current_settings.db_path) as conn:
            return [
                {"key": key, "value": value}
                for key, value in repository.list_settings(conn).items()
            ]

    @app.put("/api/settings/{key}", response_model=SettingOut)
    def put_setting(key: str, body: SettingPut, request: Request) -> dict[str, str]:
        """**写一条设置**。"""
        current_settings = _settings(request)
        with db.session(current_settings.db_path) as conn:
            repository.set_setting(conn, key, body.value)
        return {"key": key, "value": body.value}

    @app.get("/api/settings/{key}", response_model=SettingOut)
    def get_setting(key: str, request: Request) -> dict[str, str]:
        """**取一条设置**。"""
        current_settings = _settings(request)
        with db.session(current_settings.db_path) as conn:
            value = repository.get_setting(conn, key)
        if value is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"设置不存在：{key}")
        return {"key": key, "value": value}

    return app


def run(settings: Settings | None = None) -> None:
    """**起服务**（**只监听回环地址** · R16）。

    :param settings: 运行配置（**默认**工作区 = `workspace/`、绑定 `127.0.0.1:8765`）
    """
    resolved = settings if settings is not None else Settings(workspace_root=Path("workspace"))
    import uvicorn

    try:
        app = create_app(resolved)
    except db.OutdatedDatabaseError as exc:
        # ⚠️ **旧库 → 启动即拒**（审计 **BI6** · P3）：不是「跑起来之后每个写操作
        # 报一句 sqlite 原文」→ 而是**启动时**就说清「库过旧 · 请重建」。
        raise SystemExit(f"启动失败：{exc}") from exc
    except sqlite3.OperationalError as exc:
        # ⚠️ **兜底**（审计 **BK5** · P3）：万一建库阶段还是漏出 sqlite 原文
        # → **接住**它 → 给**同样**的中文提示 + 出路 → **不许**裸 traceback。
        raise SystemExit(
            f"启动失败：库结构与当前版本不符（{exc}）"
            "→ 本项目**没有迁移机制** → 请**重建库**"
            f"（删掉 {resolved.db_path} 后重启服务；旧库里的素材**需要重新登记**）"
        ) from exc

    uvicorn.run(app, host=resolved.host, port=resolved.port)
