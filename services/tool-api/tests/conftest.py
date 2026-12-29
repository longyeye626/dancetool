"""**工具端 API 的测试夹具**。

⚠️ **时钟是注入的**（`tool_api.clock.FixedClock`）→ 时间字段**可断言**
（业务逻辑不读系统时间 → 守卫见 `test_determinism.py`）。
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from tool_api import Settings, create_app
from tool_api.clock import FixedClock

#: 仓库根（源码级守卫扫的就是它底下的 `services/tool-api/src/tool_api/`）。
REPO_ROOT: Path = Path(__file__).resolve().parents[3]

#: 工具端 API 的**源码目录**（源码级守卫的扫描范围）。
SOURCE_DIR: Path = REPO_ROOT / "services" / "tool-api" / "src" / "tool_api"


@pytest.fixture
def fixed_moment() -> datetime:
    """**固定时刻**（所有时间字段的期望值）。"""
    return datetime(2026, 12, 27, 12, 0, 0, tzinfo=UTC)


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    """测试用的工作区（`workspace/` 落在临时目录里 → 不碰真实工作区）。"""
    return Settings(workspace_root=tmp_path / "workspace")


@pytest.fixture
def material_payload() -> dict[str, str]:
    """一条**完整**的素材登记请求体（审核字段齐全）。"""
    return {
        "id": "sample_song__fancam__edit01",
        "song": "sample_song",
        "version_type": "fancam",
        "source_url": "https://example.com/sample-source",
        "license": "owned",
        "license_evidence_filename": "authorization.eml",
        "license_evidence_base64": "QXV0aG9yaXphdGlvbiBlbWw=",
        "reviewer": "tester",
        "reviewed_at": "2026-12-27T11:00:00+00:00",
        "source_captured_at": "2026-12-27T10:00:00+00:00",
        # ⚠️ **素材内容类型**（审计 **BV1** · **P2**）：**登记真值**（必填）
        # → 旧写法按 `version_type` 推导 = **编造的权属记录**。
        "content_kind": "ugc",
    }


@pytest.fixture
def client(settings: Settings, fixed_moment: datetime) -> TestClient:
    """**测试客户端**（固定时钟 + 临时工作区）。"""
    return TestClient(create_app(settings, clock=FixedClock(fixed_moment)))
