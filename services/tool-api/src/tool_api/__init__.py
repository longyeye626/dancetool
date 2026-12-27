"""**工具端 HTTP 服务**（FastAPI · 只监听 `127.0.0.1` · R16）。

**这一包是什么**（实施计划 §6.3 · 方案 §5.1 / §5.2 / §5.4）：

* `app.py` —— **FastAPI 应用**（路由 + CORS + 绑定地址）；
* `repository.py` —— **数据访问层**（四张表 + **原子队列领取** + **凭证落盘**接线）；
* `db.py` —— **库结构与连接**（`workspace/tool.db` · 取值机写进 CHECK 约束）；
* `stages.py` —— **状态机与取值机**（stage **不许跳级 / 不许回退**）；
* `models.py` —— **请求 / 响应模型**；
* `config.py` —— **配置**（**绑定地址只允许回环**）；
* `clock.py` —— **注入的时钟**（确定性）。

⚠️ **本棒不做**：worker 进程（T20）· 素材库视图（T21）· 导出（T27）· 发布（T28）。
"""

from __future__ import annotations

from .app import API_VERSION, create_app, run
from .clock import Clock, FixedClock, SystemClock, iso_timestamp
from .config import DEFAULT_HOST, DEFAULT_PORT, Settings, assert_loopback_host
from .stages import QUEUES, STAGES, assert_stage_transition, next_stage

__all__ = [
    "API_VERSION",
    "DEFAULT_HOST",
    "DEFAULT_PORT",
    "QUEUES",
    "STAGES",
    "Clock",
    "FixedClock",
    "Settings",
    "SystemClock",
    "assert_loopback_host",
    "assert_stage_transition",
    "create_app",
    "iso_timestamp",
    "next_stage",
    "run",
]
