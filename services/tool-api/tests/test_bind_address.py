"""**R16 红线**：服务**只监听 127.0.0.1** · 不做公网部署 · 不做多用户。

⚠️ **这一条为什么不报错**：绑成 `0.0.0.0` **不会**让任何测试变红
→ 素材库与队列就**暴露**给同网段的人 → **必须**有**代码级断言 + 反例**。
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest
from helpers import SOURCE_DIR
from tool_api import DEFAULT_HOST, Settings, assert_loopback_host
from tool_api.config import ALLOWED_CORS_ORIGINS, NonLoopbackHostError

#: **公网绑定地址的特征串**（源码级守卫扫的就是这些）。
PUBLIC_BIND_MARKERS: tuple[str, ...] = ("0.0.0.0", "0:0:0:0", "INADDR_ANY", "::ffff")


def test_the_default_bind_address_is_the_loopback() -> None:
    """**默认绑定地址 = 127.0.0.1**（唯一出处 = `config.DEFAULT_HOST`）。"""
    assert DEFAULT_HOST == "127.0.0.1"
    assert Settings(workspace_root=Path("workspace")).host == "127.0.0.1"


def test_a_public_bind_address_is_refused() -> None:
    """**改成 `0.0.0.0` → 必红**（反例）。

    ⚠️ `assert_loopback_host` 与 `Settings` **两个入口都拒绝**
    → 光改默认常量不够，配置入口也得拒绝。
    """
    with pytest.raises(NonLoopbackHostError):
        assert_loopback_host("0.0.0.0")
    with pytest.raises(NonLoopbackHostError):
        Settings(workspace_root=Path("workspace"), host="0.0.0.0")
    with pytest.raises(NonLoopbackHostError):
        assert_loopback_host("::")


def _code_string_literals(path: Path) -> list[str]:
    """取一个源码文件里的**代码字符串**（**不含 docstring**）。

    ⚠️ **为什么排除 docstring**：docstring 里**提到**某个地址是**说明**（例如
    「全网卡地址会把服务暴露出去」）→ 不是**在用**它 → 不该判红。
    → 只看**真正会被执行**的字符串字面量。

    :param path: 源文件
    :returns: 字符串字面量列表
    """
    tree = ast.parse(path.read_text(encoding="utf-8"))
    docstrings: set[int] = set()
    for node in ast.walk(tree):
        body = getattr(node, "body", None)
        if not isinstance(body, list) or not body:
            continue
        first = body[0]
        if (
            isinstance(first, ast.Expr)
            and isinstance(first.value, ast.Constant)
            and isinstance(first.value.value, str)
        ):
            docstrings.add(id(first.value))
    return [
        node.value
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant)
        and isinstance(node.value, str)
        and id(node) not in docstrings
    ]


def test_the_api_source_never_mentions_a_public_bind_address() -> None:
    """**源码级守卫**：包里不许出现任何公网绑定地址（**代码里**）。

    ⚠️ **反例**：把绑定地址换成全网卡 → 这条立刻变红。
    """
    offenders: list[str] = []
    for path in sorted(SOURCE_DIR.glob("*.py")):
        for literal in _code_string_literals(path):
            for marker in PUBLIC_BIND_MARKERS:
                if marker in literal:
                    offenders.append(f"{path.name}: {marker}（{literal[:40]}）")
    assert offenders == [], f"源码里出现了公网绑定地址：{offenders}"


def test_the_cors_origins_are_the_two_local_sources_only() -> None:
    """**CORS 只放行工具前端那两个本地源**（实施计划 §6.3：不写 `*`）。"""
    assert ALLOWED_CORS_ORIGINS == ("http://127.0.0.1:5173", "http://localhost:5173")
    assert "*" not in ALLOWED_CORS_ORIGINS


def test_the_api_has_no_authentication_and_no_accounts() -> None:
    """**不做多用户**（R16）→ 包里不许有账号 / 鉴权 / 令牌这一族。

    ⚠️ **「没有」也是一条约束** → 用**源码级扫描**钉住（将来加了鉴权 → 立刻变红）。
    """
    markers: tuple[str, ...] = (
        "password",
        "passwd",
        "authorization",
        "oauth",
        "jwt",
        "api_key",
        "apikey",
        "login",
        "signin",
        "sign_in",
        "session_key",
    )
    offenders: list[str] = []
    for path in sorted(SOURCE_DIR.glob("*.py")):
        text = path.read_text(encoding="utf-8").lower()
        for marker in markers:
            if marker in text:
                offenders.append(f"{path.name}: {marker}")
    assert offenders == [], f"工具端不许有账号 / 鉴权（R16：不做多用户）：{offenders}"
