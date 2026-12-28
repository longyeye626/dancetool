"""**编辑台的只读数据源**（实施计划 **T22** · 标注台编辑器）。

三个**只读**端点的实现（路由登记在 `app.py`）：

* `GET /api/materials/{material_id}/package` —— **原样**返回素材包（`package.json`）；
* `GET /api/materials/{material_id}/motion/{member_id}` —— 某成员的**运动二进制**；
* `GET /api/materials/{material_id}/proxy` —— **代理视频**（流式）。

⚠️ **只读**：不写库、不改状态位、不建作业 → **不碰状态机**（编辑台只**看**素材）。
⚠️ **不许返回空包**：素材不存在 / 包不在位 → **404 + 拒因码**
（返回一个空壳包 = 前端拿到「看起来正常」的数据 → 后面每一步都错、且**不报错**）。
⚠️ **运动二进制的路径只由包内容推导**（`choreo.tracks[].data`）→ 且解算后
**必须仍在素材目录之内**（包是数据，不该有资格指到目录外 → 防目录穿越）。
⚠️ **源片不进素材库**（`AGENTS.md` §5 规则 2 / §6）：代理视频**只**从
`jobs/<job_id>/proxy.mp4` 取（**按 `jobs.material_id` 反查**）→ **绝不**复制进 `materials/`。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Final

from pipeline.assemble import PACKAGE_FILE_NAME
from pipeline.ingest import PROXY_FILENAME
from pipeline.store import InvalidIdentifierError, PathEscapeError, Workspace, material_dir

__all__ = [
    "READ_REASON_MATERIAL_NOT_FOUND",
    "READ_REASON_MEMBER_NOT_FOUND",
    "READ_REASON_MOTION_MISSING",
    "READ_REASON_PACKAGE_INVALID",
    "READ_REASON_PACKAGE_MISSING",
    "READ_REASON_PROXY_UNAVAILABLE",
    "EditorReadError",
    "read_motion_bytes",
    "read_package_bytes",
    "read_proxy_path",
    "resolve_motion_relative_path",
]

#: **素材不存在**（库里没有这一行）。
READ_REASON_MATERIAL_NOT_FOUND: Final[str] = "material_not_found"
#: **素材包不在位**（组包产物缺失 —— 登记了素材但还没组包）。
READ_REASON_PACKAGE_MISSING: Final[str] = "material_package_missing"
#: **素材包读不出来**（文件在，但不是合法 JSON / 不是对象 —— **数据损坏**）。
READ_REASON_PACKAGE_INVALID: Final[str] = "material_package_invalid"
#: **包里没有这个成员**（`member_id` 不在 `choreo.tracks[]` 里）。
READ_REASON_MEMBER_NOT_FOUND: Final[str] = "material_member_not_found"
#: **成员的轨文件不在位**（包里有它、文件没有 —— 产物不完整）。
READ_REASON_MOTION_MISSING: Final[str] = "material_motion_missing"
#: **源视频不可用**（作业目录已清理 —— `jobs/` 用完即删 · `AGENTS.md` §5 规则 6）。
READ_REASON_PROXY_UNAVAILABLE: Final[str] = "material_proxy_unavailable"


class EditorReadError(Exception):
    """编辑台只读端点的读取失败（**带机器可读的拒因码**）。

    ⚠️ **为什么带码**：前端要**按码分流**（「素材没了」与「包还没组好」是两件事）
    → 只给一句中文措辞 → 改文案就**静默打断**分流（审计 **BK3** 的同款口径）。
    """

    def __init__(self, reason: str, detail: str, *, status_code: int = 404) -> None:
        """建一条带拒因码的读取失败。

        :param reason: **拒因码**（给机器看）
        :param detail: 诊断正文（给人看 · 措辞可以改）
        :param status_code: HTTP 状态码（默认 **404**）
        """
        super().__init__(detail)
        self.reason = reason
        self.detail = detail
        self.status_code = status_code


def _material_root(workspace_root: Path, material_id: str) -> Path:
    """某素材的目录（**id 不合法 → 400**，不静默当「不存在」）。

    :param workspace_root: 工作区根目录
    :param material_id: 素材 id
    :returns: 素材目录
    :raises EditorReadError: id 不合法时
    """
    try:
        return material_dir(workspace_root, material_id)
    except (InvalidIdentifierError, PathEscapeError) as exc:
        raise EditorReadError(READ_REASON_MATERIAL_NOT_FOUND, str(exc), status_code=400) from exc


def read_package_bytes(workspace_root: Path, material_id: str) -> bytes:
    """读素材包的**原始字节**（**原样**返回，不重新序列化）。

    ⚠️ **为什么不重新序列化**：重新序列化会**重排键顺序 / 改空白** →
    「工具端看到的包」与「包文件」不再逐字节相同 → 没法用它做回归比对。

    :param workspace_root: 工作区根目录
    :param material_id: 素材 id
    :returns: 包的原始字节
    :raises EditorReadError: 包不在位 / 读不出时
    """
    root = _material_root(workspace_root, material_id)
    package_path = root / PACKAGE_FILE_NAME
    if not package_path.is_file():
        raise EditorReadError(
            READ_REASON_PACKAGE_MISSING,
            f"素材 {material_id} 的素材包不在位：{package_path}（还没组包？）",
        )
    try:
        return package_path.read_bytes()
    except OSError as exc:
        raise EditorReadError(
            READ_REASON_PACKAGE_INVALID,
            f"素材 {material_id} 的素材包读不出：{exc}",
            status_code=500,
        ) from exc


def _parse_package(raw: bytes) -> dict[str, Any]:
    """把包的原始字节解成对象（**只认 JSON 对象**）。

    :param raw: 包的原始字节
    :returns: 包对象
    :raises EditorReadError: 不是合法 JSON / 不是对象时
    """
    try:
        parsed = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise EditorReadError(
            READ_REASON_PACKAGE_INVALID, f"素材包不是合法 JSON：{exc}", status_code=500
        ) from exc
    if not isinstance(parsed, dict):
        raise EditorReadError(READ_REASON_PACKAGE_INVALID, "素材包不是 JSON 对象", status_code=500)
    return parsed


def resolve_motion_relative_path(package: dict[str, Any], member_id: str) -> str:
    """从包里取某成员的运动数据**包内相对路径**。

    ⚠️ **路径只由包内容推导**：端点参数里**不许**带路径 → 带路径 = 客户端能指到
    任意文件（目录穿越）→ 路径**只能**来自包（数据），且解算后还要再校验一次。

    :param package: 包对象
    :param member_id: 成员 id
    :returns: 包内相对路径（如 `motion/center.bin`）
    :raises EditorReadError: 包里没有这个成员 / 该成员的轨没有 data 路径时
    """
    choreo = package.get("choreo")
    tracks = choreo.get("tracks") if isinstance(choreo, dict) else None
    if not isinstance(tracks, list):
        raise EditorReadError(
            READ_REASON_PACKAGE_INVALID, "素材包里没有 choreo.tracks", status_code=500
        )
    for track in tracks:
        if not isinstance(track, dict) or track.get("member_id") != member_id:
            continue
        data = track.get("data")
        if not isinstance(data, str) or data == "":
            raise EditorReadError(
                READ_REASON_MOTION_MISSING, f"成员 {member_id} 的轨没有 data 路径"
            )
        return data
    raise EditorReadError(
        READ_REASON_MEMBER_NOT_FOUND, f"素材包里没有成员 {member_id}（member_id 不存在）"
    )


def read_motion_bytes(workspace_root: Path, material_id: str, member_id: str) -> tuple[bytes, str]:
    """读某成员的运动二进制（**路径只由包内容推导** + **必须仍在素材目录内**）。

    :param workspace_root: 工作区根目录
    :param material_id: 素材 id
    :param member_id: 成员 id
    :returns: （二进制字节 · 包内相对路径）
    :raises EditorReadError: 成员不存在 / 路径越界 / 文件不在位时
    """
    root = _material_root(workspace_root, material_id)
    package = _parse_package(read_package_bytes(workspace_root, material_id))
    relative = resolve_motion_relative_path(package, member_id)
    candidate = (root / relative).resolve()
    root_resolved = root.resolve()
    if candidate != root_resolved and root_resolved not in candidate.parents:
        raise EditorReadError(
            READ_REASON_MOTION_MISSING,
            f"成员 {member_id} 的运动数据路径越出素材目录：{relative}",
            status_code=400,
        )
    if not candidate.is_file():
        raise EditorReadError(
            READ_REASON_MOTION_MISSING,
            f"成员 {member_id} 的运动数据不在位：{candidate}",
        )
    try:
        return candidate.read_bytes(), relative
    except OSError as exc:
        raise EditorReadError(
            READ_REASON_MOTION_MISSING,
            f"成员 {member_id} 的运动数据读不出：{exc}",
            status_code=500,
        ) from exc


def read_proxy_path(workspace_root: Path, job_id: str | None) -> Path | None:
    """代理视频的路径（**只**从 `jobs/<job_id>/proxy.mp4` 取）。

    ⚠️ **为什么只从作业目录取**：代理视频**不是**素材包的一部分（`AGENTS.md` §5 规则 2）
    → **绝不**把它复制进 `materials/`（那会让源片进长期库 → 破 §5 规则 6）。
    → 作业目录按 `jobs/` **用完即删**的约定被清掉时 → 返回 `None`（上层给 404 + 拒因码）。

    :param workspace_root: 工作区根目录
    :param job_id: 作业 id（`None` = 没有关联作业）
    :returns: 代理视频路径（不在位时为 `None`）
    """
    if job_id is None:
        return None
    workspace = Workspace(root=workspace_root)
    try:
        path = workspace.job_file(job_id, PROXY_FILENAME)
    except InvalidIdentifierError:
        return None
    return path if path.is_file() else None
