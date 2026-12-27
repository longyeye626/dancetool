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

import secrets
import sqlite3
from datetime import UTC
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query, Request, status
from fastapi.middleware.cors import CORSMiddleware
from pipeline.store import InvalidIdentifierError, NonAsciiFilenameError, Workspace

from . import db, repository
from .clock import Clock, SystemClock, iso_timestamp
from .config import ALLOWED_CORS_ORIGINS, Settings
from .models import (
    BatchTakedown,
    Health,
    JobClearErrorRequest,
    JobCreate,
    JobOut,
    JobProgressUpdate,
    JobRetryRequest,
    MaterialOut,
    MaterialRegister,
    MaterialStatusUpdate,
    RequestCreate,
    RequestOut,
    RequestUpdate,
    SettingOut,
    SettingPut,
    TakedownResult,
)
from .stages import JobStatusTransitionError, StageTransitionError, UnknownLicenseError

__all__ = ["API_VERSION", "create_app", "run"]

#: **API 版本**（工具端自己的版本号；**与素材包的 `schema_version` 无关**）。
API_VERSION: str = "0.1.0"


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
        return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc))
    if isinstance(exc, repository.ReviewFieldMissingError):
        return HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc))
    if isinstance(exc, UnknownLicenseError):
        return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc))
    if isinstance(exc, StageTransitionError):
        return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc))
    if isinstance(exc, JobStatusTransitionError):
        # ⚠️ **status 迁移不合法也要有语义**（审计 **BD1** · P2）：
        # 「把终态（done / failed / canceled）覆盖成别的状态」被拒
        # → **409**（**不是** 500 · **不是**静默覆盖）。
        return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc))
    if isinstance(exc, repository.JobConflictError):
        # ⚠️ **并发冲突也要有语义**（审计 **BC1** / **BD1** · P2）：「拿陈旧 status 回写」被拒
        # → **409**（**不是** 500 · **不是**静默覆盖）。
        # ⚠️ **detail 带上机器可读的拒因码**（审计 **BH2** · P3）：`[<reason>]` 前缀
        # → 守门断言打**码**（**不锁中文措辞**）→ 措辞打磨不该让守门变红。
        return HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"[{exc.reason}] {exc}",
        )
    if isinstance(exc, sqlite3.IntegrityError):
        # ⚠️ **同类冲突要有语义**（审计 **BA3**）：id 撞了 → **409**，**不是** 500。
        return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc))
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
                    stage_rotation=body.stage_rotation,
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

    @app.patch("/api/materials/{material_id}/status", response_model=MaterialOut)
    def set_material_status(
        material_id: str, body: MaterialStatusUpdate, request: Request
    ) -> dict[str, Any]:
        """**改状态位**（发布 / 下架）—— **许可未知不许发布**。"""
        current_settings = _settings(request)
        try:
            with db.session(current_settings.db_path) as conn:
                return repository.set_material_status(conn, material_id, body.status, _now(request))
        except Exception as exc:
            raise _http_error(exc) from exc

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

    uvicorn.run(create_app(resolved), host=resolved.host, port=resolved.port)
