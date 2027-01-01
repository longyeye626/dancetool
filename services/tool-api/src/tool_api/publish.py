"""**发布**（阶段 ⑧ 的最后一格 · **T28**）。

⚠️ **这一格的三条硬约束**（方案 §5.9 / 计划 §11.5）：

1. **发布始终需要人工确认**（`AGENTS.md` §7.2）→ 本模块**只提供能力**，
   真正执行的是 `scripts/publish.py`（**人工跑**）→ **默认模式 = `--dry-run`**（一个字节都不动）。
2. **10 条必检项**（方案 §5.9）→ **任一不过就拒绝发布**（**不是警告**）
   → 每一条都有**一个守卫用例**（`services/tool-api/tests/test_publish.py`）。
3. **状态位只走既有状态机**（`stages.assert_material_status_transition`）
   → `published` **只许**从 `exported` 来；跳级 / 回退 / 复活**一律被拒**。

⚠️ **v1 不做真传公网 CDN**（`AGENTS.md` **R21 / R16**）：
→ 只有 `--target dry-run`（默认）与 `--target local`（**搬到本地素材目录**）；
→ 其它 target **一律当场拒**（**不许偷偷连公网** · 公网后端必须单独立项）。

⚠️ **发布物清单是白名单**（不是黑名单）：`package.json` + `motion/*.bin` +
`landscape.mp4` + `portrait.mp4` + `formation.png` + `cover.jpg` —— **就这些**
→ **不含**授权凭证（`license/`）、音频、原片、真人画面。
"""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import subprocess
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any, Final

from pipeline.assemble import MOTION_DIR_NAME, PACKAGE_FILE_NAME, AssembleError, validate_package
from pipeline.export import (
    EXPORT_COVER_FILENAME,
    EXPORT_FORMATION_FILENAME,
    EXPORT_VIDEO_FILENAMES,
    export_staging_dir,
)
from pipeline.store import (
    LICENSE_DIR_NAME,
    VIDEO_SUFFIXES,
    Workspace,
    atomic_write_bytes,
    has_audio_track,
    material_dir,
)

from . import repository
from .stages import MATERIAL_STATUS_PUBLISHED

__all__ = [
    "CDN_BASE_URL_FIELD",
    "MANIFEST_FILE_NAME",
    "PUBLISHED_TOP_LEVEL_FILES",
    "PUBLISH_CHECKS",
    "TARGET_DRY_RUN",
    "TARGET_LOCAL",
    "PublishBundleFile",
    "PublishCheck",
    "PublishCheckFailure",
    "PublishContext",
    "PublishError",
    "PublishManifest",
    "PublishRejectedError",
    "PublishResult",
    "PublishTargetNotImplementedError",
    "build_manifest",
    "collect_bundle",
    "publish_material",
    "run_fixture_visual_regression",
    "run_publish_checks",
]


#: **目标模式 · 默认**（只打印 · **不动一个字节**）。
TARGET_DRY_RUN: Final[str] = "dry-run"

#: **目标模式 · 本地发布**（搬运产物 + 改状态位；**不传公网**）。
TARGET_LOCAL: Final[str] = "local"

#: **v1 支持的目标模式**（**只有这两个** · R21 / R16：公网后端必须单独立项）。
SUPPORTED_TARGETS: Final[tuple[str, ...]] = (TARGET_DRY_RUN, TARGET_LOCAL)

#: **manifest 的文件名**（落 `workspace/staging/<material_id>/manifest.json`）。
MANIFEST_FILE_NAME: Final[str] = "manifest.json"

#: **manifest 里 CDN 基址的字段名**（v1 = **空串** · 还没传公网）。
CDN_BASE_URL_FIELD: Final[str] = "cdn_base_url"

#: **发布物清单（白名单 · 顶层文件名）**。
#:
#: ⚠️ **白名单不是黑名单**：「不许出现某几样」→ 新加一种不该发布的东西就会**静默溜过去**
#: → 现在是「**只许这些**」→ 多出来的文件**根本进不了上传清单**。
PUBLISHED_TOP_LEVEL_FILES: Final[tuple[str, ...]] = (
    PACKAGE_FILE_NAME,
    *EXPORT_VIDEO_FILENAMES.values(),
    EXPORT_FORMATION_FILENAME,
    EXPORT_COVER_FILENAME,
)

#: **发布的那两段视频的 key**（`landscape.mp4` / `portrait.mp4`）。
PUBLISHED_VIDEO_KEYS: Final[frozenset[str]] = frozenset(EXPORT_VIDEO_FILENAMES.values())

#: **音频文件的后缀**（R7：素材包**无音频**）。
AUDIO_SUFFIXES: Final[frozenset[str]] = frozenset(
    {".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg", ".opus", ".wma", ".aiff", ".amr"}
)

#: **相对 key 的形状**（POSIX · 不许绝对路径 · 不许 `..`）。
RELATIVE_KEY_PATTERN: Final[re.Pattern[str]] = re.compile(
    r"\A[A-Za-z0-9._-]+(?:/[A-Za-z0-9._-]+)*\Z"
)

#: **本地路径的样子**（盘符开头 / UNC 开头 / 根目录开头）。
_LOCAL_PATH_PATTERN: Final[re.Pattern[str]] = re.compile(r"\A(?:[A-Za-z]:[\\/]|\\\\|/)")


class PublishError(Exception):
    """**发布流程本身**出错（素材不存在 / 产物不齐 / 目标不支持 …）。"""


class PublishTargetNotImplementedError(PublishError):
    """**v1 不实现的目标**（例如真传公网 CDN）→ **当场拒**（R21 / R16）。"""


@dataclass(frozen=True)
class PublishCheckFailure:
    """一条必检项**没过**（**拒绝型** · 不是警告）。

    :param check_id: 必检项编号（`"1"` ~ `"10"`）
    :param title: 这条检查是什么
    :param detail: 没过的原因（**给人看**）
    """

    check_id: str
    title: str
    detail: str


class PublishRejectedError(Exception):
    """**必检项没过 → 拒绝发布**（**不是警告**）。

    ⚠️ **拒因里带编号**：操作者要能一眼看出「**是哪一条**没过」
    → 逐条列在 `failures` 里（`check_id` + 标题 + 原因）。

    :param failures: 没过的那些必检项
    """

    reason: Final[str] = "publish_check_failed"

    def __init__(self, failures: Sequence[PublishCheckFailure]) -> None:
        """:param failures: 没过的那些必检项"""
        self.failures: tuple[PublishCheckFailure, ...] = tuple(failures)
        super().__init__(_format_failures(self.failures))


def _format_failures(failures: Sequence[PublishCheckFailure]) -> str:
    """把没过的必检项排成**给人看**的多行文字。

    :param failures: 没过的那些必检项
    :returns: 多行文字
    """
    lines = [f"发布被拒：{len(failures)} 条必检项没过（方案 §5.9 · 任一不过就拒绝发布）"]
    for failure in failures:
        lines.append(f"  {failure.check_id}. {failure.title} —— {failure.detail}")
    return "\n".join(lines)


@dataclass(frozen=True)
class PublishBundleFile:
    """发布物里的**一个文件**（相对 key + 本地路径 + 大小 + 摘要）。

    :param key: **相对 key**（POSIX · 例如 `motion/solo.bin`）
    :param path: 本地路径（**只在工具端** · 不许进 manifest）
    :param size: 字节数
    :param sha256: 内容摘要（十六进制）
    """

    key: str
    path: Path
    size: int
    sha256: str


@dataclass(frozen=True)
class PublishManifest:
    """**线上 manifest**（只放相对 key + 元信息 · **不许出现本地路径**）。

    :param material_id: 素材 id
    :param schema_version: 包的数据契约版本
    :param cdn_base_url: CDN 基址（**v1 = 空串** · 还没传公网）
    :param files: 发布物清单
    :param metadata: 元信息（歌名 / 版本 / 帧率 / 权属 …）
    """

    material_id: str
    schema_version: int
    cdn_base_url: str
    files: tuple[PublishBundleFile, ...]
    metadata: Mapping[str, str]

    def to_json(self) -> dict[str, Any]:
        """**可序列化的** manifest 内容（**只有相对 key**）。

        :returns: manifest 对象
        """
        return {
            "material_id": self.material_id,
            "schema_version": self.schema_version,
            "generated_by": "scripts/publish.py",
            CDN_BASE_URL_FIELD: self.cdn_base_url,
            "files": [
                {"key": item.key, "bytes": item.size, "sha256": item.sha256} for item in self.files
            ],
            "metadata": dict(self.metadata),
        }


@dataclass(frozen=True)
class PublishContext:
    """跑必检项所需的**全部输入**（**注入** → 每条判据都能单独测）。

    :param workspace: 工作区
    :param material_id: 素材 id
    :param material: 素材行（库里的那一行）
    :param package: 包对象（`package.json` 解析结果）
    :param bundle: 发布物清单（相对 key + 本地路径）
    :param manifest: 造好的 manifest（供第 ⑨ 条自检）
    :param visual_regression: 视觉回归的跑法（**注入** · 默认那一份在下面）
    """

    workspace: Workspace
    material_id: str
    material: Mapping[str, Any]
    package: Mapping[str, Any]
    bundle: tuple[PublishBundleFile, ...]
    manifest: PublishManifest
    visual_regression: Callable[[], tuple[bool, str]]


@dataclass(frozen=True)
class PublishResult:
    """**一次发布的结果**。

    :param material_id: 素材 id
    :param target: 目标模式
    :param manifest: 造好的 manifest
    :param bundle: 发布物清单
    :param status_before: 发布前的状态位
    :param status_after: 发布后的状态位（**dry-run 时与之前相同**）
    :param manifest_path: manifest 的落点（**dry-run 时为 `None`** · 不落盘）
    """

    material_id: str
    target: str
    manifest: PublishManifest
    bundle: tuple[PublishBundleFile, ...]
    status_before: str
    status_after: str
    manifest_path: Path | None


# -------------------------------------------------- 10 条必检项（方案 §5.9）


def _source_block(package: Mapping[str, Any]) -> Mapping[str, Any]:
    """包里的 `source` 块（**没有就当空的**）。

    :param package: 包对象
    :returns: `source` 块（不是对象时返回空映射）
    """
    source = package.get("source")
    return source if isinstance(source, Mapping) else {}


def _text(value: object) -> str:
    """把一个值取成**去掉首尾空白**的字符串（不是字符串就当空）。

    :param value: 任意值
    :returns: 字符串（空串 = 没有值）
    """
    return value.strip() if isinstance(value, str) else ""


def _is_valid_date(value: str) -> bool:
    """这个字符串是不是**一个真实存在的日期**（`YYYY-MM-DD`）。

    ⚠️ **为什么要真的 parse 一遍**：schema 的 pattern 只查**形状**
    （`2026-13-45` 形状是对的 → 形状判据放行）→ 而「审核日期」必须**是真日期**。

    :param value: 候选日期
    :returns: 是真实日期时为 `True`
    """
    try:
        date.fromisoformat(value)
    except ValueError:
        return False
    return True


def check_1_license_is_known(context: PublishContext) -> str | None:
    """① `source.license != "unknown"`（**拒绝型**）。

    :param context: 发布上下文
    :returns: 没过的原因（**通过时为 `None`**）
    """
    value = _text(_source_block(context.package).get("license"))
    if value == "":
        return "包内 source.license 为空（许可未知 → 不许发布）"
    if value.lower() == "unknown":
        return "包内 source.license = 'unknown'（许可未知 → 不许发布）"
    return None


def check_2_license_evidence_present(context: PublishContext) -> str | None:
    """② `source.license_evidence` 非空（凭证位置必须可追溯）。

    :param context: 发布上下文
    :returns: 没过的原因（**通过时为 `None`**）
    """
    value = _text(_source_block(context.package).get("license_evidence"))
    if value == "":
        return "包内 source.license_evidence 为空（凭证位置不可追溯 → 不许发布）"
    return None


def check_3_reviewer_present(context: PublishContext) -> str | None:
    """③ `source.reviewer` 非空（审核人）。

    :param context: 发布上下文
    :returns: 没过的原因（**通过时为 `None`**）
    """
    value = _text(_source_block(context.package).get("reviewer"))
    if value == "":
        return "包内 source.reviewer 为空（没有审核人 → 不许发布）"
    return None


def check_4_reviewed_at_is_a_date(context: PublishContext) -> str | None:
    """④ `source.reviewed_at` 非空**且合法日期**。

    :param context: 发布上下文
    :returns: 没过的原因（**通过时为 `None`**）
    """
    value = _text(_source_block(context.package).get("reviewed_at"))
    if value == "":
        return "包内 source.reviewed_at 为空（没有审核日期 → 不许发布）"
    if not _is_valid_date(value):
        return f"包内 source.reviewed_at = {value!r} 不是一个真实存在的日期（YYYY-MM-DD）"
    return None


def check_5_source_url_present(context: PublishContext) -> str | None:
    """⑤ `source.url` 非空（来源 URL）。

    :param context: 发布上下文
    :returns: 没过的原因（**通过时为 `None`**）
    """
    value = _text(_source_block(context.package).get("url"))
    if value == "":
        return "包内 source.url 为空（没有来源 URL → 不许发布）"
    return None


def check_6_captured_at_present(context: PublishContext) -> str | None:
    """⑥ `source.captured_at` 非空（获取日期 · `AGENTS.md` §5.4）。

    :param context: 发布上下文
    :returns: 没过的原因（**通过时为 `None`**）
    """
    value = _text(_source_block(context.package).get("captured_at"))
    if value == "":
        return "包内 source.captured_at 为空（没有获取日期 → 不许发布）"
    return None


def check_7_no_media_leak(context: PublishContext) -> str | None:
    """⑦ 包内**无音频、无原片、无真人画面**残留。

    ⚠️ **机器能查的那部分**（三条）：

    1. **上传清单里没有音频文件**（按后缀）；
    2. **上传清单里没有别的视频**（只许那两段渲染出来的双版本视频）；
    3. **那两段视频没有音轨**（R7 · 内容判据）。

    ⚠️ **「真人画面」机器判不了**（要人眼）→ 归**人工确认**（`AGENTS.md` §7.2）。

    :param context: 发布上下文
    :returns: 没过的原因（**通过时为 `None`**）
    """
    material_root = material_dir(context.workspace.root, context.material_id)
    staging = export_staging_dir(context.workspace, context.material_id)
    for item in context.bundle:
        suffix = item.path.suffix.lower()
        if suffix in AUDIO_SUFFIXES:
            return f"上传清单里有音频文件：{item.key}（R7：素材包无音频）"
        if suffix in VIDEO_SUFFIXES and item.key not in PUBLISHED_VIDEO_KEYS:
            return f"上传清单里有**不该发布**的视频：{item.key}（发布物只许那两段渲染视频）"
    for path in sorted(material_root.rglob("*")):
        if not path.is_file():
            continue
        relative = path.relative_to(material_root).as_posix()
        if relative.split("/")[0] == LICENSE_DIR_NAME:
            continue
        if relative in PUBLISHED_VIDEO_KEYS:
            continue
        suffix = path.suffix.lower()
        if suffix in AUDIO_SUFFIXES:
            return f"素材目录里有音频文件：{relative}（R7：素材包无音频）"
        if suffix in VIDEO_SUFFIXES or looks_like_video(path):
            return f"素材目录里有**不该发布**的视频：{relative}（源片不许进长期库）"
    allowed_staging = set(PUBLISHED_TOP_LEVEL_FILES) - {PACKAGE_FILE_NAME}
    allowed_staging.add(MANIFEST_FILE_NAME)
    for path in sorted(staging.rglob("*")):
        if not path.is_file():
            continue
        if path.name not in allowed_staging:
            return f"暂存目录里有**不该发布**的残留：{path.name}（导出产物目录只许那四件）"
    for item in context.bundle:
        if item.key in PUBLISHED_VIDEO_KEYS and has_audio_track(item.path):
            return f"发布的视频**有音轨**（R7）：{item.key}"
    return None


def check_8_license_not_uploaded(context: PublishContext) -> str | None:
    """⑧ `license/` 目录**不在**上传清单里（凭证含个人信息 · 绝不公开）。

    :param context: 发布上下文
    :returns: 没过的原因（**通过时为 `None`**）
    """
    for item in context.bundle:
        parts = item.key.split("/")
        if parts and parts[0] == LICENSE_DIR_NAME:
            return f"上传清单里有授权凭证：{item.key}（凭证含个人信息 → 绝不公开）"
    return None


def check_9_manifest_has_only_relative_keys(context: PublishContext) -> str | None:
    """⑨ manifest **只含相对 key**，不含本地路径。

    :param context: 发布上下文
    :returns: 没过的原因（**通过时为 `None`**）
    """
    for item in context.manifest.files:
        if RELATIVE_KEY_PATTERN.fullmatch(item.key) is None:
            return f"manifest 里的 key 不是相对 key：{item.key!r}"
        if ".." in item.key.split("/"):
            return f"manifest 里的 key 含 `..`：{item.key!r}"
    for name, value in context.manifest.metadata.items():
        if _LOCAL_PATH_PATTERN.match(value) is not None:
            return f"manifest 的元信息 {name} 里出现了本地路径：{value!r}"
    raw = json.dumps(context.manifest.to_json(), ensure_ascii=False)
    root = str(context.workspace.root)
    if root != "" and root in raw:
        return "manifest 里出现了工作区的本地绝对路径"
    return None


def check_10_package_and_visual_regression(context: PublishContext) -> str | None:
    """⑩ `package.json` 校验通过 + 四个 fixture 的视觉回归通过。

    ⚠️ **包校验复用 `pipeline.assemble.validate_package`**（**不另写一份** · 审计 BM8）
    → 「包合不合法」只有一个真相源（schema 生成的 Pydantic 模型）。

    ⚠️ **视觉回归复用仓内既有门禁 ①**（`scripts/check.mjs` 的 `stepVisualRegression`
    → `runVisualTool('compare')`）→ **同一条命令 + 同一份阈值**（见
    {@link run_fixture_visual_regression}）→ **不另写一份比对实现**。

    :param context: 发布上下文
    :returns: 没过的原因（**通过时为 `None`**）
    """
    try:
        validate_package(dict(context.package))
    except AssembleError as exc:
        return f"package.json 不满足 schema 契约：{exc}"
    package_id = context.package.get("id")
    if package_id != context.material_id:
        return f"包内 id = {package_id!r}，与素材 id {context.material_id!r} 不一致（审计 BM8）"
    bundle_keys = {item.key for item in context.bundle}
    derived = context.package.get("derived")
    if isinstance(derived, Mapping):
        for key, relative in derived.items():
            if isinstance(relative, str) and relative != "" and relative not in bundle_keys:
                return f"包声明了 derived.{key} = {relative!r}，但它不在发布物清单里（审计 BM7）"
    ok, output = context.visual_regression()
    if not ok:
        detail = output.strip()
        return "fixture 视觉回归没过（门禁 ①）" + (f"：{detail}" if detail != "" else "")
    return None


@dataclass(frozen=True)
class PublishCheck:
    """一条必检项（编号 · 标题 · 判据）。

    :param check_id: 编号（`"1"` ~ `"10"`）
    :param title: 这条检查是什么（**给人看**）
    :param run: 判据（**返回 `None` = 通过** · 返回字符串 = 没过的原因）
    """

    check_id: str
    title: str
    run: Callable[[PublishContext], str | None]


#: **10 条必检项**（方案 §5.9 · **顺序即编号**）。
PUBLISH_CHECKS: Final[tuple[PublishCheck, ...]] = (
    PublishCheck("1", 'source.license != "unknown"', check_1_license_is_known),
    PublishCheck("2", "source.license_evidence 非空", check_2_license_evidence_present),
    PublishCheck("3", "source.reviewer 非空", check_3_reviewer_present),
    PublishCheck("4", "source.reviewed_at 非空且合法日期", check_4_reviewed_at_is_a_date),
    PublishCheck("5", "source.url 非空", check_5_source_url_present),
    PublishCheck("6", "source.captured_at 非空", check_6_captured_at_present),
    PublishCheck("7", "包内无音频 / 无原片 / 无真人画面残留", check_7_no_media_leak),
    PublishCheck("8", "license/ 目录不在上传清单里", check_8_license_not_uploaded),
    PublishCheck(
        "9", "manifest 只含相对 key，不含本地路径", check_9_manifest_has_only_relative_keys
    ),
    PublishCheck(
        "10",
        "package.json 校验通过 + 四个 fixture 的视觉回归通过",
        check_10_package_and_visual_regression,
    ),
)


def run_publish_checks(context: PublishContext) -> tuple[PublishCheckFailure, ...]:
    """跑**全部 10 条**必检项。

    ⚠️ **不是「跑一条算一条」**：**全部跑完**再汇总 → 操作者一次看到**全部**没过的那几条
    → 不用跑一次修一条（那正是「登记了 ≠ 会被做」的成因）。

    :param context: 发布上下文
    :returns: 没过的那些必检项（**空元组** = 全过）
    """
    failures: list[PublishCheckFailure] = []
    for check in PUBLISH_CHECKS:
        detail = check.run(context)
        if detail is not None:
            failures.append(
                PublishCheckFailure(check_id=check.check_id, title=check.title, detail=detail)
            )
    return tuple(failures)


# -------------------------------------------------- 发布物清单 / manifest


def _sha256(path: Path) -> str:
    """文件的 sha256（十六进制）。

    :param path: 文件路径
    :returns: 摘要
    """
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def collect_bundle(
    workspace: Workspace,
    material_id: str,
    *,
    four_from_staging: bool = True,
) -> tuple[PublishBundleFile, ...]:
    """收集「**将要发布的那批文件**」（相对 key + 本地路径 + 大小 + 摘要）。

    ⚠️ **清单是白名单**（`PUBLISHED_TOP_LEVEL_FILES` + `motion/*.bin`）
    → 素材目录里的**其它**文件（候选记录 / 凭证 / 中间产物）**根本进不了清单**。

    ⚠️ **四件导出产物从 `staging/` 取**（导出那一格的落点 · 计划 §11.5）
    → 发布 = 「把暂存的那四件搬进素材目录」。

    :param workspace: 工作区
    :param material_id: 素材 id
    :param four_from_staging: 四件导出产物从 `staging/` 取（**默认**）；
        否则从素材目录取（**已发布**之后的形态）
    :returns: 发布物清单（按 key 排序）
    :raises PublishError: 有文件不在位时
    """
    root = material_dir(workspace.root, material_id)
    staging = export_staging_dir(workspace, material_id)
    entries: list[tuple[str, Path]] = [(PACKAGE_FILE_NAME, root / PACKAGE_FILE_NAME)]
    motion_dir = root / MOTION_DIR_NAME
    if motion_dir.is_dir():
        for path in sorted(motion_dir.glob("*.bin")):
            entries.append((f"{MOTION_DIR_NAME}/{path.name}", path))
    for filename in PUBLISHED_TOP_LEVEL_FILES:
        if filename == PACKAGE_FILE_NAME:
            continue
        source = staging / filename if four_from_staging else root / filename
        entries.append((filename, source))
    missing = [key for key, path in entries if not path.is_file()]
    if missing:
        raise PublishError(
            f"发布物不齐（缺 {missing}）→ 不许发布（导出那一格的四件产物要先落在 staging/ 里）"
        )
    bundle = tuple(
        PublishBundleFile(
            key=key,
            path=path,
            size=path.stat().st_size,
            sha256=_sha256(path),
        )
        for key, path in sorted(entries)
    )
    return bundle


def build_manifest(
    *,
    material_id: str,
    package: Mapping[str, Any],
    bundle: Sequence[PublishBundleFile],
) -> PublishManifest:
    """造**线上 manifest**（只放相对 key + 元信息）。

    ⚠️ **cdn_base_url 在 v1 是空串**：还没传公网（R21 / R16）→ 字段**留着**（契约稳定）
    → 将来接上 CDN 时**只填这个字段**（不用改格式）。

    ⚠️ **元信息里不许有本地路径**（第 ⑨ 条会逐条查）。

    :param material_id: 素材 id
    :param package: 包对象
    :param bundle: 发布物清单
    :returns: manifest
    """
    source = _source_block(package)
    song = package.get("song")
    song_block = song if isinstance(song, Mapping) else {}
    choreo = package.get("choreo")
    choreo_block = choreo if isinstance(choreo, Mapping) else {}
    metadata: dict[str, str] = {
        "title": _text(song_block.get("title")),
        "version_type": _text(song_block.get("version_type")),
        "fps": _text(choreo_block.get("fps")),
        "frame_count": _text(choreo_block.get("frame_count")),
        "license": _text(source.get("license")),
        "reviewer": _text(source.get("reviewer")),
        "reviewed_at": _text(source.get("reviewed_at")),
        "captured_at": _text(source.get("captured_at")),
        "source_url": _text(source.get("url")),
    }
    raw_version = package.get("schema_version")
    schema_version = raw_version if isinstance(raw_version, int) else 1
    return PublishManifest(
        material_id=material_id,
        schema_version=schema_version,
        cdn_base_url="",
        files=tuple(bundle),
        metadata=metadata,
    )


# -------------------------------------------------- 视觉回归（复用既有门禁 ①）


def run_fixture_visual_regression(repo_root: Path) -> tuple[bool, str]:
    """跑**仓内既有门禁 ①** 的那道 fixture 视觉回归（**不另写一份比对**）。

    ⚠️ **复用的是什么**（**一条命令 + 一份阈值 + 一份实现**）：

    * **命令** = `node tool-web/scripts/visual/main.ts compare --thresholds-file=…`
      —— 与 `scripts/check.mjs` 的 `stepVisualRegression()` → `runVisualTool('compare')`
      **逐字同一条**；
    * **阈值** = `scripts/gate-thresholds.mjs` 的 `VISUAL_THRESHOLDS`
      —— **门禁的唯一阈值出处**（这里用 node 把它导出来 → 不抄第二份）；
    * **比对实现** = `tool-web/scripts/visual/pixels.ts` 的 `compareImages`
      —— **只有这一份**。

    :param repo_root: 仓库根
    :returns: （是否通过 · 输出）
    """
    thresholds_path = repo_root / "workspace" / "visual" / "thresholds.json"
    thresholds_path.parent.mkdir(parents=True, exist_ok=True)
    module_url = (repo_root / "scripts" / "gate-thresholds.mjs").as_uri()
    dump = subprocess.run(
        [
            "node",
            "--input-type=module",
            "-e",
            "import { VISUAL_THRESHOLDS } from '"
            + module_url
            + "';process.stdout.write(JSON.stringify(VISUAL_THRESHOLDS));",
        ],
        cwd=repo_root,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if dump.returncode != 0 or dump.stdout.strip() == "":
        return False, f"取门禁阈值失败：{dump.stderr.strip() or dump.stdout.strip()}"
    thresholds_path.write_text(dump.stdout, encoding="utf-8")
    result = subprocess.run(
        [
            "node",
            "tool-web/scripts/visual/main.ts",
            "compare",
            "--thresholds-file=" + str(thresholds_path),
        ],
        cwd=repo_root,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    output = "\n".join(part.strip() for part in (result.stdout, result.stderr) if part.strip())
    return result.returncode == 0, output


# -------------------------------------------------- 发布流程


def _copy_export_products(
    workspace: Workspace,
    material_id: str,
    bundle: Sequence[PublishBundleFile],
) -> tuple[Path, ...]:
    """把四件导出产物**搬进**素材目录（**原子写** + **失败回滚**）。

    ⚠️ **回滚**：搬运中途失败 → **逐个恢复** → 目录要么是**旧状态**、要么**完全齐备**
    → 绝不留下「搬了一半」的目录（那会让素材目录里的产物**半新半旧**）。

    :param workspace: 工作区
    :param material_id: 素材 id
    :param bundle: 发布物清单
    :returns: 实际写进去的路径
    :raises PublishError: 写盘失败时（**已回滚**）
    """
    root = material_dir(workspace.root, material_id)
    staging = export_staging_dir(workspace, material_id)
    touched: list[tuple[Path, bytes | None]] = []
    try:
        for filename in PUBLISHED_TOP_LEVEL_FILES:
            if filename == PACKAGE_FILE_NAME:
                continue
            source = staging / filename
            target = root / filename
            previous = target.read_bytes() if target.is_file() else None
            atomic_write_bytes(target, source.read_bytes(), tmp_dir=workspace.tmp_root)
            touched.append((target, previous))
    except BaseException as exc:
        for target, previous in reversed(touched):
            if previous is None:
                target.unlink(missing_ok=True)
            else:
                target.write_bytes(previous)
        raise PublishError(f"搬运导出产物失败 → 已回滚本次写过的文件：{exc}") from exc
    return tuple(target for target, _previous in touched)


def _visual_runner(repo_root: Path) -> Callable[[], tuple[bool, str]]:
    """视觉回归的**默认跑法**（= 仓内既有门禁 ①）。

    :param repo_root: 仓库根
    :returns: 无参可调用 → （是否通过 · 输出）
    """

    def run() -> tuple[bool, str]:
        return run_fixture_visual_regression(repo_root)

    return run


def publish_material(
    conn: sqlite3.Connection,
    workspace: Workspace,
    material_id: str,
    *,
    target: str,
    now: str,
    visual_regression: Callable[[], tuple[bool, str]] | None = None,
    repo_root: Path | None = None,
) -> PublishResult:
    """**发布**一条素材（**默认 `--dry-run`** · 真发布要显式 `--target local`）。

    ⚠️ **顺序**（**先查后动**）：① 读素材行与包 → ② 造发布物清单与 manifest
    → ③ **跑 10 条必检项**（任一不过 → **当场拒绝**，**一个字节都不动**）
    → ④ 才搬运 / 才改状态位。

    ⚠️ **状态位走既有状态机**（`repository.set_material_status` →
    `stages.assert_material_status_transition`）→ `published` **只许**从 `exported` 来
    → 跳级（`draft → published`）/ 回退 / 复活**一律被拒**。

    :param conn: 数据库连接
    :param workspace: 工作区
    :param material_id: 素材 id
    :param target: 目标模式（`dry-run` / `local`）
    :param now: 时间戳（**由调用方注入** · 业务层不读系统时间）
    :param visual_regression: 视觉回归的跑法（**注入** · 缺省用仓内既有门禁 ①）
    :param repo_root: 仓库根（**视觉回归**要用来找门禁脚本）
    :returns: 发布结果
    :raises PublishTargetNotImplementedError: 目标模式在 v1 不实现时
    :raises PublishError: 素材不存在 / 产物不齐时
    :raises PublishRejectedError: **必检项没过**时
    """
    if target not in SUPPORTED_TARGETS:
        raise PublishTargetNotImplementedError(
            f"目标模式 {target!r} 在 v1 **不实现**"
            "（`AGENTS.md` R21 / R16：公网后端必须单独立项 · 不许偷偷连公网）"
            f" → 只支持 {list(SUPPORTED_TARGETS)}"
        )
    material = repository.get_material(conn, material_id)
    if material is None:
        raise PublishError(f"素材不存在：{material_id}")
    status_before = str(material["status"])
    root = material_dir(workspace.root, material_id)
    package_path = root / PACKAGE_FILE_NAME
    try:
        package = json.loads(package_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise PublishError(f"读不出素材包（{package_path}）：{exc}") from exc
    if not isinstance(package, dict):
        raise PublishError(f"素材包不是一个 JSON 对象：{package_path}")

    bundle = collect_bundle(workspace, material_id)
    manifest = build_manifest(material_id=material_id, package=package, bundle=bundle)
    runner = visual_regression
    if runner is None:
        if repo_root is None:
            raise PublishError("没有给视觉回归的跑法，也没有仓库根 → 跑不了第 ⑩ 条")
        runner = _visual_runner(repo_root)
    context = PublishContext(
        workspace=workspace,
        material_id=material_id,
        material=material,
        package=package,
        bundle=bundle,
        manifest=manifest,
        visual_regression=runner,
    )
    failures = run_publish_checks(context)
    if failures:
        raise PublishRejectedError(failures)

    if target == TARGET_DRY_RUN:
        # ⚠️ **dry-run 不落盘**：一个字节都不动（**只打印清单**）。
        return PublishResult(
            material_id=material_id,
            target=target,
            manifest=manifest,
            bundle=bundle,
            status_before=status_before,
            status_after=status_before,
            manifest_path=None,
        )

    # ---- 真发布（本地）：搬运 → 写 manifest → 改状态位。
    _copy_export_products(workspace, material_id, bundle)
    manifest_path = export_staging_dir(workspace, material_id) / MANIFEST_FILE_NAME
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(
        json.dumps(manifest.to_json(), ensure_ascii=False, indent=2, sort_keys=False) + "\n",
        encoding="utf-8",
    )
    updated = repository.set_material_status(
        conn,
        material_id,
        MATERIAL_STATUS_PUBLISHED,
        now,
        workspace=workspace,
    )
    return PublishResult(
        material_id=material_id,
        target=target,
        manifest=manifest,
        bundle=bundle,
        status_before=status_before,
        status_after=str(updated["status"]),
        manifest_path=manifest_path,
    )
