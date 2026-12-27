"""**注入的时钟**（确定性：业务逻辑不许直接读系统时间）。

**为什么时钟要注入**（`AGENTS.md` §8「所有时间量单位为秒」+ 共享层那条禁令的同款口径）：

* 业务逻辑里直接调 `datetime.now()` → **测试没法断言时间字段** → 只能「看起来对」；
* 本项目的失败模式是「**登记了 ≠ 会被验**」→ 时间字段**必须可断言**；
* → 时钟**作为参数注入**：`clock.now()` 由宿主（API 层）提供，
  业务层只接收**已经格式化好的时间戳字符串**。

⚠️ **本模块是整个 `tool_api` 包里**唯一**允许读系统时间的地方**
（守卫见 `services/tool-api/tests/test_determinism.py`）。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Protocol

__all__ = ["Clock", "FixedClock", "SystemClock", "iso_timestamp"]


class Clock(Protocol):
    """时钟协议（**只有一个方法** → 便于注入假时钟）。"""

    def now(self) -> datetime:
        """当前时刻（带时区）。"""
        ...


@dataclass(frozen=True)
class SystemClock:
    """**真实时钟**（生产默认；唯一读系统时间的地方）。"""

    def now(self) -> datetime:
        """当前 UTC 时刻。"""
        return datetime.now(UTC)


@dataclass(frozen=True)
class FixedClock:
    """**固定时钟**（测试用；同一时刻永远返回同一个值 → 可断言）。"""

    moment: datetime

    def now(self) -> datetime:
        """固定的时刻（原样返回）。"""
        return self.moment


def iso_timestamp(moment: datetime) -> str:
    """把时刻转成**库里的时间戳格式**（ISO 8601 · UTC · 秒精度）。

    :param moment: 时刻
    :returns: 时间戳字符串
    """
    return moment.astimezone(UTC).isoformat(timespec="seconds")
