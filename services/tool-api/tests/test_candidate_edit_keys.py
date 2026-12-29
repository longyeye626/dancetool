"""**每个候选类别支持哪些改稿键**（审计 **CA1 · P3**）。

⚠️ **病灶**：后端**按类别限制**可改的键（`candidates._EDIT_KEYS_BY_KIND`
+ `_assert_edits_supported`）→ 前端**一律**给「改后接受」表单 →

* 给 8 拍组填**备注** → **必被 422 拒**（`candidate_edit_not_supported`），
  而界面**看不出来**（用户照着界面做 → 必然失败一次）；
* 低置信度候选**一个键都不支持** → 界面照样给表单 → **必被拒**；
* 另一头：**8 拍组支持改 `end`** → 界面上**没有 `end` 输入框**
  → 「BZ2 的 `end` 改稿」在界面上**根本不可达**（只有 API 能走到）。

⚠️ **整改口径**：**后端把清单给出**（`GET /api/candidates/edit-keys`）
→ 前端**从它派生**要渲染哪些字段 → **前端不许自带一份**
（自带 = 两处各说各话 = 界面能填、后端不认 · **不报错**）。

⚠️ **本文件守两件事**：

1. **端点 = 守卫的那一份**（`candidate_edit_keys()` 直接从 `_EDIT_KEYS_BY_KIND` 派生
   → 改一处 → 端点与守卫**同时**变 → 不会分叉）；
2. **前端源码里不许出现一份自造的可改键清单**（源码级守门 · **自带反例**）。
"""

from __future__ import annotations

import re
from pathlib import Path

from fastapi.testclient import TestClient
from helpers import REPO_ROOT
from tool_api import candidates

#: **前端源码目录**（扫描范围 = **全部**前端源码）。
FRONTEND_SRC: Path = REPO_ROOT / "tool-web" / "src"

#: **候选类别**（与后端取值机**同源**）。
CANDIDATE_KINDS: tuple[str, ...] = tuple(
    candidates.candidate_kinds()[index][0] for index in range(len(candidates.candidate_kinds()))
)

#: **改稿键**（后端 `_EDIT_KEYS_BY_KIND` 里出现过的键）。
EDIT_KEYS: frozenset[str] = frozenset(
    key for keys in candidates._EDIT_KEYS_BY_KIND.values() for key in keys
)

#: **形态 ①**：`<类别>: [ ...改稿键... ]`（对象字面量里的数组值）。
_KIND_TO_ARRAY_RE = re.compile(
    r"(?:'|\"|`)?(?P<kind>[a-z_]+)(?:'|\"|`)?\s*:\s*\[(?P<body>[^\]]*)\]",
    re.IGNORECASE,
)

#: **形态 ②**：`['<类别>', [ ...改稿键... ]]`（数组里的元组）。
_KIND_TUPLE_RE = re.compile(
    r"(?:'|\"|`)(?P<kind>[a-z_]+)(?:'|\"|`)\s*,\s*\[(?P<body>[^\]]*)\]",
    re.IGNORECASE,
)

#: **形态 ③**：`<类别>: { start: true, ... }`（对象字面量里的布尔标志）。
_KIND_TO_FLAGS_RE = re.compile(
    r"(?:'|\"|`)?(?P<kind>[a-z_]+)(?:'|\"|`)?\s*:\s*\{(?P<body>[^}]*)\}",
    re.IGNORECASE,
)

#: **键名 → 改稿键**的判定（正文里出现即算「这条映射里带了改稿键」）。
#:
#: ⚠️ **两种写法都算**：引号里的**字面量**（`['start', 'end']`）·
#:    **标识符键**（`{ start: true }`）→ 两种形态都是「前端自带一份清单」。
_KEY_LITERAL_RE = re.compile(r"(?:'|\"|`)(?P<quoted>[a-z_]+)(?:'|\"|`)|\b(?P<ident>[a-z_]+)\s*:")


def _frontend_sources() -> list[Path]:
    """**全部**前端源码文件（`*.ts` / `*.tsx`）。

    :returns: 文件列表
    """
    return sorted(
        path
        for path in FRONTEND_SRC.rglob("*")
        if path.suffix in {".ts", ".tsx"} and path.is_file()
    )


def _strip_comments(text: str) -> str:
    """把**注释**抹掉（保留行数 → 行号仍可用）。

    ⚠️ **为什么**：注释里提到「8 拍组支持 `start` / `end`」是**说明**
    → 不许被当成「前端自带了一份清单」→ 守门不许误伤。

    :param text: 源码
    :returns: 抹掉注释后的源码
    """
    out: list[str] = []
    index = 0
    length = len(text)
    while index < length:
        char = text[index]
        if char == "/" and index + 1 < length and text[index + 1] == "/":
            while index < length and text[index] != "\n":
                index += 1
            continue
        if char == "/" and index + 1 < length and text[index + 1] == "*":
            index += 2
            while index + 1 < length and not (text[index] == "*" and text[index + 1] == "/"):
                if text[index] == "\n":
                    out.append("\n")
                index += 1
            index += 2
            continue
        out.append(char)
        index += 1
    return "".join(out)


def _self_made_lists(text: str) -> list[tuple[str, str]]:
    """找出「**类别 → 改稿键**」的自造清单。

    :param text: 源码
    :returns: （类别 · 命中的形态）列表
    """
    found: list[tuple[str, str]] = []
    for pattern, shape in (
        (_KIND_TO_ARRAY_RE, "数组"),
        (_KIND_TUPLE_RE, "元组"),
        (_KIND_TO_FLAGS_RE, "布尔标志"),
    ):
        for match in pattern.finditer(text):
            kind = match.group("kind")
            if kind not in CANDIDATE_KINDS:
                continue
            keys = {
                item.group("quoted") or item.group("ident")
                for item in _KEY_LITERAL_RE.finditer(match.group("body"))
            }
            if keys & EDIT_KEYS:
                found.append((kind, shape))
    return found


def test_edit_keys_endpoint_is_derived_from_the_guard_source(client: TestClient) -> None:
    """**端点给出的清单 = 守卫用的那一份**（**不许**另抄一份）。

    ⚠️ **正例**：端点返回的每一类，其键集与 `_EDIT_KEYS_BY_KIND` **逐字相同**；
    ⚠️ **反例**：端点自己写一份（改了一处、另一处还在）→ 本用例**红**。
    """
    response = client.get("/api/candidates/edit-keys")
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload, "改稿键清单**不许**是空的（前端会因此一个字段都不渲染）"
    returned = {item["kind"]: tuple(sorted(item["keys"])) for item in payload}
    expected = {kind: tuple(sorted(keys)) for kind, keys in candidates._EDIT_KEYS_BY_KIND.items()}
    assert returned == expected, (
        "端点给的清单与守卫用的那一份**必须一致**（CA1：清单只有一份 → 改一处 → 端点与守卫同时变）"
    )


def test_edit_keys_endpoint_covers_every_candidate_kind(client: TestClient) -> None:
    """**每一类候选都在清单里**（**漏一类 = 那一类在界面上改不了**）。

    ⚠️ **正例**：清单覆盖**全部**候选类别；
    ⚠️ **反例**：某类没进清单 → 前端**一个字段都不渲染** → 那一类**改不了**。
    """
    response = client.get("/api/candidates/edit-keys")
    assert response.status_code == 200, response.text
    kinds = {item["kind"] for item in response.json()}
    missing = sorted(set(CANDIDATE_KINDS) - kinds)
    assert not missing, f"这些候选类别不在改稿键清单里（CA1）：{missing}"


def test_the_guard_rejects_a_key_the_kind_does_not_support(client: TestClient) -> None:
    """**清单与守卫不许分叉**（**清单说能改 → 就真能改**）。

    ⚠️ **正例**：清单里出现的键 → 守卫**放行**；
    ⚠️ **反例**：清单说能改 `end`、守卫却拒 → 前端给出能填的框 → **必被 422 拒**。
    """
    for kind, keys in candidates._EDIT_KEYS_BY_KIND.items():
        for key in keys:
            candidates._assert_edits_supported(kind, {key: 1.0 if key != "note" else "x"})


def test_frontend_source_has_no_self_made_edit_key_list() -> None:
    """**前端源码里不许出现一份自造的可改键清单**（审计 **CA1 · P3**）。

    ⚠️ **为什么这条承重**：前端自带一份 = **两处各说各话**
    → 界面能填、后端**当场拒**（且**不报错**）→ 「用户照着界面做必然失败一次」。

    ⚠️ **反例 ①**：在新增的前端文件里写 `const keys = { eight_count: ['start','end'] };`
    → 本用例**红**；
    ⚠️ **反例 ②**：写 `const keys = [['eight_count', ['note']]];` → 本用例**红**；
    ⚠️ **反例 ③**：写 `const keys = { low_confidence: { start: true } };` → 本用例**红**；
    ⚠️ **反例 ④**：只在**注释**里提到 → 本用例**绿**（**不许**误伤）。
    """
    offenders: list[str] = []
    for path in _frontend_sources():
        text = _strip_comments(path.read_text(encoding="utf-8"))
        for kind, shape in _self_made_lists(text):
            relative = path.relative_to(REPO_ROOT)
            offenders.append(f"{relative} → {kind}（{shape}）")
    assert not offenders, (
        "前端源码里不许自带一份「每类支持哪些改稿键」的清单："
        + "、".join(offenders)
        + "（CA1：清单只有后端那一份 → 前端从 /api/candidates/edit-keys 取）"
    )


def test_the_scanner_catches_a_self_made_list() -> None:
    """**扫描器自带反例**（**判据不许被改弱**）。

    ⚠️ **反例**：三种形态（数组 / 元组 / 布尔标志）**必须**都被抓住；
    ⚠️ **反例**：注释里的同一段**不许**被算进去（不许误伤）。
    """
    array_form = "const keys = { eight_count: ['start', 'end'] };"
    assert _self_made_lists(array_form), "数组形态**必须**被抓住（CA1）"

    tuple_form = "const keys = [['eight_count', ['note']]];"
    assert _self_made_lists(tuple_form), "元组形态**必须**被抓住（CA1）"

    flags_form = "const keys = { low_confidence: { start: true } };"
    assert _self_made_lists(flags_form), "布尔标志形态**必须**被抓住（CA1）"

    unrelated = "const keys = { formation: ['alpha', 'beta'] };"
    assert not _self_made_lists(unrelated), "与候选类别无关的映射**不许**被算进去（不许误伤）"

    commented = "// eight_count: ['start', 'end']\nconst a = 1;\n"
    assert not _self_made_lists(_strip_comments(commented)), "注释里的清单**不许**被算进去"


def test_frontend_takes_the_edit_keys_from_the_backend_endpoint() -> None:
    """**前端确实从后端那份清单取值**（**不许**自己编一个常量）。

    ⚠️ **为什么**：守门只查「不许自带」还不够 → 前端**完全不取**的话
    → 界面一个字段都不渲染 → 改稿功能**静默消失**（不报错）。
    """
    sources = "\n".join(path.read_text(encoding="utf-8") for path in _frontend_sources())
    assert "/api/candidates/edit-keys" in sources, (
        "前端**必须**从后端端点取改稿键清单（CA1：清单只有一份）"
    )
    assert "resolveEditFields" in sources, "前端**必须**按后端给的清单**派生**要渲染的字段（CA1）"
