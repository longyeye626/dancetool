"""**确定性 / 无网络**（时间字段可断言 · 不读系统时间 · 不发网络请求）。

⚠️ **为什么这一条要紧**：本项目的失败模式是「**登记了 ≠ 会被验**」
→ 时间字段若读系统时间 → 测试**没法断言** → 只能「看起来对」。
"""

from __future__ import annotations

import re

from fastapi.testclient import TestClient
from helpers import SOURCE_DIR

#: **读系统时间的特征**（只允许出现在 `clock.py` 里）。
CLOCK_MARKERS: tuple[str, ...] = ("datetime.now(", "utcnow(", "time.time(", "monotonic(")

#: **出网客户端的特征**（工具端不许主动出网）。
NETWORK_MARKERS: tuple[str, ...] = (
    "import requests",
    "import httpx",
    "urllib.request",
    "import socket",
    "aiohttp",
    "urlopen(",
)


def test_the_business_logic_reads_no_clock() -> None:
    """**只有 `clock.py` 读系统时间**（其余模块一律不许）。"""
    offenders: list[str] = []
    for path in sorted(SOURCE_DIR.glob("*.py")):
        if path.name == "clock.py":
            continue
        text = path.read_text(encoding="utf-8")
        for marker in CLOCK_MARKERS:
            if marker in text:
                offenders.append(f"{path.name}: {marker}")
    assert offenders == [], f"业务逻辑不许直接读系统时间（时钟要注入）：{offenders}"


def test_the_api_never_calls_out_to_the_network() -> None:
    """**工具端不出网**（写操作纯本地；R16：不做公网部署）。"""
    offenders: list[str] = []
    for path in sorted(SOURCE_DIR.glob("*.py")):
        text = path.read_text(encoding="utf-8")
        for marker in NETWORK_MARKERS:
            if marker in text:
                offenders.append(f"{path.name}: {marker}")
    assert offenders == [], f"工具端不许主动出网：{offenders}"


def test_the_creation_timestamp_comes_from_the_injected_clock(
    client: TestClient, fixed_moment: object
) -> None:
    """**时间字段来自注入的时钟** → 可断言（不是「看起来对」）。"""
    response = client.post(
        "/api/jobs",
        json={"source_kind": "local", "source": "C:/clip.mp4", "queue": "inference"},
    )
    assert response.status_code == 201, response.text
    job = response.json()
    assert job["created_at"] == "2026-12-27T12:00:00+00:00"
    assert job["updated_at"] == "2026-12-27T12:00:00+00:00"
    # ⚠️ **尾段是「短随机」**（实施计划 §6.1 · 审计 **BA3**）→ **重启不撞**。
    assert re.fullmatch(r"job_\d{8}T\d{6}Z_[0-9a-f]{6}", str(job["id"]))
