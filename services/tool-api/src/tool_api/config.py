"""工具端 API 的配置（**R16 红线**：服务只监听 `127.0.0.1`）。

**这一模块为什么存在**（实施计划 §6.3 + `AGENTS.md` R16）：

* 工具是**私有生产工具** → 只允许使用者本人从本机访问 → 绑定地址**必须是回环地址**；
* `0.0.0.0`（= 所有网卡）会让这台机器上的**任何人**都能访问素材库与队列 → **红线违规**；
* 绑定地址**写死一处**（`DEFAULT_HOST`）→ 门禁与单测都从这一处取 → 不给第二份。

⚠️ **本棒不做**：公网部署 / 多用户 / 账号体系 —— R16 明文禁止，
**本模块里连「开关」都不设**（没有 `allow_public` 这种字段 → 不给误用的机会）。
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Final

__all__ = [
    "ALLOWED_CORS_ORIGINS",
    "DEFAULT_HOST",
    "DEFAULT_PORT",
    "LOOPBACK_HOSTS",
    "NonLoopbackHostError",
    "Settings",
    "assert_loopback_host",
]

#: **默认绑定地址**（R16：只监听本机回环）。
DEFAULT_HOST: Final[str] = "127.0.0.1"

#: **默认端口**（实施计划 §6.3）。
DEFAULT_PORT: Final[int] = 8765

#: **允许的绑定地址**（全部是回环地址；`0.0.0.0` / `::` **不在其中**）。
LOOPBACK_HOSTS: Final[frozenset[str]] = frozenset({"127.0.0.1", "localhost", "::1"})

#: **允许的 CORS 来源**（实施计划 §6.3：只允许工具前端那两个本地源；**不写 `*`**）。
ALLOWED_CORS_ORIGINS: Final[tuple[str, ...]] = (
    "http://127.0.0.1:5173",
    "http://localhost:5173",
)


class NonLoopbackHostError(ValueError):
    """绑定地址不是回环地址 —— **R16 红线违规**。"""


def assert_loopback_host(host: str) -> str:
    """断言绑定地址是**回环地址**（`AGENTS.md` R16）。

    :param host: 待检的绑定地址
    :returns: 原样返回（校验通过时）
    :raises NonLoopbackHostError: 不是回环地址时
    """
    if host not in LOOPBACK_HOSTS:
        raise NonLoopbackHostError(
            f"绑定地址必须是回环地址（R16：工具只监听 127.0.0.1、不做公网部署）：{host!r}"
            f"（允许：{'、'.join(sorted(LOOPBACK_HOSTS))}）"
        )
    return host


@dataclass(frozen=True)
class Settings:
    """工具端 API 的运行配置。

    :param workspace_root: 工作区根目录（`workspace/`）→ 库文件 = `<root>/tool.db`
    :param host: 绑定地址（**默认回环**；非回环 → 构造即报错）
    :param port: 监听端口
    """

    workspace_root: Path
    host: str = DEFAULT_HOST
    port: int = DEFAULT_PORT

    def __post_init__(self) -> None:
        object.__setattr__(self, "workspace_root", Path(self.workspace_root))
        assert_loopback_host(self.host)

    @property
    def db_path(self) -> Path:
        """SQLite 库文件路径（= `workspace/tool.db`）。"""
        return self.workspace_root / "tool.db"
