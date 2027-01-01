"""工作区布局与原片处置（阶段 ② · T11 · `pipeline/store.py`）。

职责（实施计划 §1.2 的「**作业 ≠ 素材**」边界 + 方案 §5.3 的目录布局）：

* `workspace/` 的三块布局：`jobs/<job_id>/`（作业，**用完即删**）、
  `materials/<material_id>/`（素材，长期）、`staging/`（导出产物，待人工确认）；
* **`jobs/` 与 `materials/` 严格分离** —— 源片（原始视频）**永不**进 `materials/`
  （`AGENTS.md` §6 明文禁止；§5 规则 2「素材包不含原始视频」）；
* **授权凭证目录** = `materials/<material_id>/license/`（`AGENTS.md` §5 规则 4：
  凭证实体是**权属记录**，必须与素材同寿命 → **不进 `jobs/`**、**不进 CDN**）；
* **原片处置**（`AGENTS.md` §5 规则 6「原始视频不进入长期库」）：两种口径 ——
  **用完即删**（默认）/ **隔离存储 + 访问日志**。

**本模块的口径裁决**（与方案 §5.3「转码成功后立即删除，只留 `proxy.mp4`」一致）：

* **默认 = `delete`（用完即删）**：转码**成功后** `source.mp4` 立即删除；
  只留 `proxy.mp4`（代理视频随作业留在 `jobs/`，**不进素材包、不发布**）。
  删除动作写**作业日志**（谁 / 何时 / 删了哪个文件）→ `jobs/<job_id>/job_logs.jsonl`。
* **可选 = `quarantine`（隔离存储 + 访问日志）**：原片移到
  `workspace/quarantine/<job_id>/` 并追加**访问日志**。
  ⚠️ `quarantine/` 是 `AGENTS.md` §6 三块布局之外的**第四块**，
  **默认口径下它根本不存在**；它一旦存在，就意味着「本机还留着一份原片」
  → 必须同时有清理策略与访问日志（本模块提供访问日志）。
* **代价**（据实登记）：默认口径下原片**不可追溯**（转码失败或事后有争议时回不到源片）
  → 因此删除日志必须**先落盘再删**，且**转码失败时原片一律保留**（不删）。

**纯函数优先**：本模块的路径构造全部是**纯函数**（不读时钟、不联网、不读环境变量），
`job_id` / `material_id` 由调用方传入；只有「处置」这类动作才落盘。
"""

from __future__ import annotations

import contextlib
import json
import os
import re
import shutil
import tempfile
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path
from typing import Any, Final

__all__ = [
    "LICENSE_FILENAME_PATTERN",
    "MATERIAL_ALLOWED_SUFFIXES",
    "TMP_DIR_NAME",
    "AtomicWriteError",
    "DisposalRecord",
    "InvalidIdentifierError",
    "LicensePlacementError",
    "NonAsciiFilenameError",
    "OriginalRetentionPolicy",
    "PathEscapeError",
    "SourceLeakError",
    "StagedWrite",
    "StoreError",
    "UnrecognizedArtifactError",
    "Workspace",
    "assert_license_in_materials",
    "assert_license_not_in_jobs",
    "assert_materials_clean",
    "assert_source_not_in_materials",
    "assert_workspace_invariants",
    "atomic_write_bytes",
    "attach_license",
    "commit_staged_writes",
    "discard_staged_writes",
    "dispose_original",
    "find_disallowed_artifacts",
    "find_video_files",
    "has_audio_track",
    "is_published_export_video",
    "job_dir",
    "license_dir",
    "license_file",
    "looks_like_video",
    "material_dir",
    "quarantine_dir",
    "stage_bytes",
    "staging_dir",
    "tmp_dir",
    "validate_job_id",
    "validate_material_id",
]

JOBS_DIR_NAME: Final[str] = "jobs"
MATERIALS_DIR_NAME: Final[str] = "materials"
STAGING_DIR_NAME: Final[str] = "staging"
QUARANTINE_DIR_NAME: Final[str] = "quarantine"
LICENSE_DIR_NAME: Final[str] = "license"

#: **专用临时目录名**（原子写的临时文件落这里 · **不在素材目录内**）。
#:
#: ⚠️ **为什么临时文件不许写在素材目录里**（审计 **BT2 · P3**）：
#:   素材目录有**守卫**（`find_disallowed_artifacts`）—— 目录里出现**认不出的**文件
#:   （例如 `package.json.XXXX.tmp`）→ **整条素材被判废**（`assert_materials_clean` 抛错）
#:   → 该素材此后**导不进去 / 发不出去**（一条素材白做）。
#:   → 临时文件一律落在这个**专用目录**里（与素材目录**同一文件系统** → `os.replace` 仍是原子的）。
TMP_DIR_NAME: Final[str] = ".tmp"

#: 视频文件后缀 —— 「源片进了 `materials/`」的**判据集合**。
#:
#: ⚠️ **判据按「是不是视频文件」定，不按「常见与否」定**（审计 **AM4 · P3**）：
#: 原先只有 9 个后缀 → 真实相机 / 采集卡的原始格式（`.mxf` / `.mts` / `.m2ts` / `.ts` /
#: `.3gp` / `.ogv` / `.vob` / `.wmv` / `.rm`…）**全部被放行**
#: → 守卫给的是**假安全感**。宁可**多列**（误伤一个非视频文件的概率远低于漏一个源片）。
VIDEO_SUFFIXES: Final[frozenset[str]] = frozenset(
    {
        # 通用容器
        ".mp4",
        ".m4v",
        ".mov",
        ".mkv",
        ".webm",
        ".avi",
        ".wmv",
        ".asf",
        ".flv",
        ".f4v",
        ".divx",
        ".xvid",
        ".3gp",
        ".3g2",
        ".ts",  # MPEG-TS（录制 / 直播采集）
        # MPEG 家族
        ".mpg",
        ".mpeg",
        ".mpe",
        ".m2v",
        ".mpv",
        ".qt",
        ".vob",
        # 相机 / 专业设备
        ".mxf",  # 索尼 XAVC
        ".mts",  # AVCHD
        ".m2ts",
        ".dv",  # DV
        # 其他容器
        ".ogv",
        ".rm",
        ".rmvb",
        # 真实相机 / 采集卡的专有格式（审计 AN3 · P3：判据按「是不是视频文件」补齐）
        ".insv",  # Insta360
        ".gpr",  # GoPro RAW
        ".tod",  # Panasonic
        ".m2t",  # MPEG-2 传输流（相机的原生落盘格式）
        ".nut",  # Blackmagic
        ".m1v",  # MPEG-1 视频
        ".braw",  # Blackmagic RAW
        ".r3d",  # RED
        ".ari",  # ARRIRAW
        ".cr2",  # Canon RAW
        ".cr3",  # Canon RAW
        ".nef",  # Nikon
        ".nrw",  # Nikon
        ".arw",  # Sony
        ".sr2",  # Sony
        ".srf",  # Sony
        ".raf",  # Fujifilm
        ".orf",  # Olympus
        ".rw2",  # Panasonic RAW
        ".dng",  # 通用 RAW
        ".3fr",  # Hasselblad
        ".fff",  # Hasselblad
        ".pef",  # Pentax
        ".mjpeg",  # Motion JPEG（相机逐帧）
        ".mjpg",  # Motion JPEG（相机逐帧）
        ".m4p",  # iTunes 加密视频
        ".ogm",  # Ogg Media
        ".roq",  # 录屏
        ".nsv",  # Nullsoft
        ".trp",  # Panasonic 传输流
        ".ivf",  # IVF 容器
    }
)

#: `materials/` 下**允许**出现的文件后缀（**已知制品类型**的白名单）。
#:
#: ⚠️ **为什么要有这张允许集**（审计 **AN1 · P2**）：
#: 「源片判据」原先**只认后缀白名单** → 一个**改名过**的源片（`.dat` / `.insv` / `.gpr` …）
#: **静默通过**守卫 → 原片**仍留在长期库** → §5 规则 6 的运行期执行**有缺口**。
#: → 口径改成**「无法判定 ⇒ 拒绝放行」**：`materials/` 里只允许**已知制品**，
#: **新制品类型必须显式登记**（一次可评审的动作），而不是**静默放行**。
#: ⚠️ **凭证目录（`license/`）不受这张表约束**：凭证文件名**只要求 ASCII**（`AGENTS.md` §5 规则 4），
#: 后缀可以任意 → 那里的文件只按**内容**判（见 `looks_like_video`）。
MATERIAL_ALLOWED_SUFFIXES: Final[frozenset[str]] = frozenset(
    {
        ".json",  # package.json / manifest
        ".bin",  # motion/*.bin（节拍网格 + 轨迹）
        ".png",  # formation.png / cover
        ".jpg",
        ".jpeg",
        ".webp",
        ".gif",
        ".svg",
        ".md",
        ".txt",
        ".csv",
        ".tsv",
        ".yaml",
        ".yml",
        ".pdf",  # 授权凭证（.eml / .msg 同理）
        ".eml",
        ".msg",
        ".log",
    }
)

#: 读文件头时**最多**读多少字节（够认容器魔数即可）。
_MAGIC_PROBE_SIZE: Final[int] = 4096

#: 素材 id 格式（`AGENTS.md` §6）：`song_slug__version_type__editNN`。
#: 三段用**双下划线**分隔；段内只允许**单**下划线（小写 snake_case）→ 解析无歧义。
#:
#: ⚠️ **锚点用 `\A` / `\Z`**（审计 **AM7 · P3**）：Python 正则的 `$`**也匹配末尾换行之前**
#: → `"song__type__edit01\n"`（尾随换行）会被**放行** → 目录名可以带一个换行
#: （NTFS 允许控制字符）→ 人眼里「看起来一样、其实不同」的 id。
MATERIAL_ID_PATTERN: Final[re.Pattern[str]] = re.compile(
    r"\A(?P<song>[a-z0-9]+(?:_[a-z0-9]+)*)"
    r"__(?P<version_type>[a-z0-9]+(?:_[a-z0-9]+)*)"
    r"__(?P<edit>edit[0-9]{1,3})\Z"
)

#: `job_id` 的字符集（**不是**素材 id 格式）—— 作业是过程，id 由工具内部生成。
JOB_ID_PATTERN: Final[re.Pattern[str]] = re.compile(r"\A[A-Za-z0-9][A-Za-z0-9_-]{0,63}\Z")


class StoreError(Exception):
    """工作区布局相关的错误基类。"""


class InvalidIdentifierError(StoreError):
    """`job_id` / `material_id` 不符合命名规范。"""


class PathEscapeError(StoreError):
    """构造出的路径越出了它所属的根目录（目录穿越）。"""


class SourceLeakError(StoreError):
    """源片（原始视频）出现在 `materials/` 里 —— **红线违规**。"""


class LicensePlacementError(StoreError):
    """授权凭证放错了目录（`jobs/` 里不允许有 `license/`）。"""


class NonAsciiFilenameError(StoreError):
    """文件名不是 ASCII（`AGENTS.md` §5 规则 4：凭证**文件名一律 ASCII**）。"""


class UnrecognizedArtifactError(SourceLeakError):
    """`materials/` 下出现了**无法判定**的文件（不是已知制品，也不是凭证）。

    ⚠️ **「无法判定 ⇒ 拒绝放行」**（审计 **AN1 · P2**）：
    与其猜一个文件「大概不是源片」，不如**明确拒绝**——
    放行的代价是「原片留在长期库」且**不报错**（红线 §5 规则 6 的运行期缺口）。"""


def looks_like_video(path: Path) -> bool:
    """按**文件头**（容器魔数）判断「是不是视频 / 媒体文件」（**内容判据**）。

    ⚠️ **为什么必须补这一层**（审计 **AN1 · P2**）：
    只认**后缀** → 一个**改名过**的源片（`raw_source.dat` / `clip.bin` …）**静默通过**。
    → 这里按**已知容器魔数**识别，**不看后缀**。

    ⚠️ **认得出的容器**（够覆盖绝大多数源片）：
    ISO-BMFF（`mp4` / `mov` / `m4v` / `3gp` / `heic`…）/ Matroska（`mkv` / `webm`）/
    AVI（RIFF）/ FLV / Ogg / ASF（`wmv`）/ MXF / MPEG-PS / MPEG-TS。
    ⚠️ **认不出的**（如某些相机的专有二进制格式）→ 交由**后缀判据**与
    **「无法判定 ⇒ 拒绝放行」**兜住（见 `find_disallowed_artifacts`）。

    :param path: 待判定的文件
    :returns: 是视频 / 媒体文件时为 `True`
    """
    head = path.read_bytes()[:_MAGIC_PROBE_SIZE]
    if len(head) < 8:
        return False
    if head[4:8] == b"ftyp":
        return True  # ISO-BMFF：mp4 / mov / m4v / 3gp …
    if head.startswith(b"\x1a\x45\xdf\xa3"):
        return True  # Matroska / WebM
    if head.startswith(b"FLV\x01"):
        return True
    if head.startswith(b"OggS"):
        return True  # Ogg（视频或音频 —— 素材库里两者都不该有）
    if head.startswith(b"\x30\x26\xb2\x75\x8e\x66\xcf\x11"):
        return True  # ASF / WMV
    if head.startswith(b"\x06\x0e\x2b\x34"):
        return True  # MXF
    if head.startswith(b"RIFF"):
        return head[8:12] == b"AVI "  # AVI 是视频；WEBP 是**图片**（不算）
    if head.startswith(b"\x00\x00\x01\xba"):
        # MPEG-PS：要求**再出现一个**起始码 → 避免把随机二进制（f32 轨迹）误判成视频
        return head.count(b"\x00\x00\x01") >= 2
    return _looks_like_mpeg_transport_stream(head)


def _looks_like_mpeg_transport_stream(head: bytes) -> bool:
    """判断是不是 MPEG-TS（同步字节 `0x47` 每 188 字节出现一次）。

    ⚠️ **要求连续 5 个同步字节** → 单靠两个字节的巧合概率会把随机的 f32 轨迹误判成视频。

    :param head: 文件头字节
    :returns: 是 MPEG-TS 时为 `True`
    """
    sync = 0x47
    stride = 188
    for index in range(5):
        offset = index * stride
        if offset >= len(head) or head[offset] != sync:
            return False
    return True


def _iter_boxes(data: bytes, start: int, end: int) -> Iterator[tuple[bytes, int, int]]:
    """遍历 `[start, end)` 区间里的 **ISO-BMFF 盒子**（类型 · 载荷起点 · 载荷终点）。

    ⚠️ **为什么自己走盒子**：媒体容器的结构信息（音轨 / 视频轨）在 `moov` 里
    → 只看后缀或文件名**判不出**「有没有音轨」。

    :param data: 文件内容
    :param start: 区间起点
    :param end: 区间终点
    :returns: （盒子类型 · 载荷起点 · 载荷终点）的迭代器
    """
    offset = start
    while offset + 8 <= end:
        size = int.from_bytes(data[offset : offset + 4], "big")
        kind = data[offset + 4 : offset + 8]
        payload = offset + 8
        if size == 1:
            # 64 位长度：后面还有 8 字节的 `largesize`。
            if offset + 16 > end:
                return
            size = int.from_bytes(data[offset + 8 : offset + 16], "big")
            payload = offset + 16
        elif size == 0:
            # 长度 0 = 「一直到文件末尾」。
            size = end - offset
        if size < payload - offset:
            return
        yield kind, payload, min(offset + size, end)
        offset += size


def has_audio_track(path: Path) -> bool:
    """这个媒体文件**有没有音轨**（**内容判据** · R7）。

    ⚠️ **为什么要有它**（R7 + **T28** 发布）：发布的视频**必须无声**
    （导出走 `ffmpeg -an`）→ 「有没有音轨」是**内容**上的事
    → 不看后缀、不看文件名。

    ⚠️ **两层判据**（先精确后兜底）：

    1. **盒子解析**（ISO-BMFF：`moov` → `trak` → `mdia` → `hdlr`）→ **精确**；
    2. **盒子解析不出来**（不是 ISO-BMFF / 文件损坏 / 读不出）→ 退到**字节启发**
       （全文找音轨的处理器类型 `soun`）→ **可能误判**（把偶然出现的字节当成音轨）
       → 误判方向是「更严」（宁可当成有音轨）→ **不会漏放**。

    :param path: 待判定的文件
    :returns: 有音轨时为 `True`
    """
    try:
        data = path.read_bytes()
    except OSError:
        return False
    if len(data) < 8:
        return False
    for kind, payload, end in _iter_boxes(data, 0, len(data)):
        if kind != b"moov":
            continue
        for trak_kind, trak_payload, trak_end in _iter_boxes(data, payload, end):
            if trak_kind != b"trak":
                continue
            for mdia_kind, mdia_payload, mdia_end in _iter_boxes(data, trak_payload, trak_end):
                if mdia_kind != b"mdia":
                    continue
                for hdlr_kind, hdlr_payload, hdlr_end in _iter_boxes(data, mdia_payload, mdia_end):
                    if hdlr_kind != b"hdlr":
                        continue
                    # `hdlr` 载荷 = version+flags（4） + pre_defined（4） + handler_type（4）
                    if hdlr_payload + 12 > hdlr_end:
                        continue
                    if data[hdlr_payload + 8 : hdlr_payload + 12] == b"soun":
                        return True
    # 兜底：盒子解析不出来（不是 ISO-BMFF / 损坏）→ 全文找处理器类型。
    return b"soun" in data


def is_published_export_video(path: Path, relative: Path) -> bool:
    """这个文件是不是**已发布的导出产物**（双版本视频）。

    ⚠️ **口径（三条同时成立才放行）**：

    1. **文件名** = 导出那两个固定名字（`landscape.mp4` / `portrait.mp4`）
       —— 真相源 = `pipeline.export`（**不许另抄一份**）；
    2. **位置** = **直属素材目录**（`materials/<material_id>/<name>` · 深度恰好 2）
       —— 不许藏在更深的地方；
    3. **无音轨**（R7：发布的视频**无声**）→ 绝大多数源片**有声音**
       → 这一条把「**改名的源片**」挡住。

    ⚠️ **为什么要有这个豁免**（**T28 发布**）：发布会把四件导出产物搬进
    `materials/<material_id>/`（计划 §11.6 的 DoD）→ 而本守卫原本把
    `materials/` 下的**任何**视频都当成源片 → **发布完的素材会让下一次导入直接炸**
    （`SourceLeakError`）→ 工具不可用。
    → 现在只对「**这两个固定文件名 + 直属素材目录 + 无音轨**」放行 → 其余视频**照旧被拒**。

    ⚠️ **已知残留**（**如实登记**）：一段**无声**的源片若被改名成 `landscape.mp4`
    放进素材目录 → 本守卫**放行** → 只能靠**发布前的必检项**（逐条核对产物来源）
    与**人工确认**（`AGENTS.md` §7.2）兜住。

    :param path: 文件路径
    :param relative: 相对 `materials/` 根目录的路径
    :returns: 是已发布的导出产物时为 `True`
    """
    # ⚠️ **局部导入**：`pipeline.export` 在模块层导入 `pipeline.store`
    # → 这里再模块层导入就成环 → 只在**函数体内**导入（真相源仍是 export 那一份）。
    from pipeline.export import EXPORT_VIDEO_FILENAMES

    if len(relative.parts) != 2:
        return False
    if relative.name not in set(EXPORT_VIDEO_FILENAMES.values()):
        return False
    return not has_audio_track(path)


def find_disallowed_artifacts(root: Path) -> list[Path]:
    """找出 `root` 下**不是已知制品**的文件（**无法判定 ⇒ 拒绝放行**）。

    ⚠️ **凭证目录（`license/`）不受此约束**：凭证文件名**只要求 ASCII**，
    后缀可以任意 → 那里只按**内容**判（`looks_like_video`）。

    :param root: 搜索根目录（不存在时返回空列表）
    :returns: 命中的文件路径（已排序）
    """
    if not root.exists():
        return []
    offenders: list[Path] = []
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        relative = path.relative_to(root)
        if LICENSE_DIR_NAME in relative.parts[:-1]:
            continue
        # ⚠️ **已发布的导出产物**（T28）→ 放行（口径见 `is_published_export_video`）。
        if is_published_export_video(path, relative):
            continue
        if path.suffix.lower() not in MATERIAL_ALLOWED_SUFFIXES:
            offenders.append(path)
    return offenders


#: 授权凭证文件名的**合法字符集**（ASCII + 单段文件名）。
#: ⚠️ 只放行**可打印 ASCII**（不含空格、不含控制字符、不含路径分隔符）——
#: 包内要记的相对路径会出现在 JSON / URL / 日志里，空格与控制字符会让它们难读、难比对。
LICENSE_FILENAME_PATTERN: Final[re.Pattern[str]] = re.compile(
    r"\A[A-Za-z0-9][A-Za-z0-9._-]{0,127}\Z"
)


def validate_job_id(job_id: str) -> str:
    """校验 `job_id`。

    :param job_id: 作业 id（由工具内部生成，调用方传入）
    :returns: 原样返回（校验通过时）
    :raises InvalidIdentifierError: 不满足 `^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$` 时
    """
    if not JOB_ID_PATTERN.fullmatch(job_id):
        raise InvalidIdentifierError(
            f"job_id 不合法：{job_id!r}"
            "（只允许字母 / 数字 / `-` / `_`，长度 1 ~ 64，首字符不能是分隔符）"
        )
    return job_id


def validate_material_id(material_id: str) -> str:
    """校验素材 id（`AGENTS.md` §6 的 `song_slug__version_type__editNN`）。

    :param material_id: 素材 id
    :returns: 原样返回（校验通过时）
    :raises InvalidIdentifierError: 不满足命名规范时
    """
    if not MATERIAL_ID_PATTERN.fullmatch(material_id):
        raise InvalidIdentifierError(
            f"material_id 不合法：{material_id!r}"
            "（应为 `song_slug__version_type__editNN`：三段小写 snake_case，"
            "段间用双下划线分隔，末段形如 `edit01`）"
        )
    return material_id


def _ensure_within(root: Path, candidate: Path) -> Path:
    """确认 `candidate` 在 `root` 之内（防目录穿越）。

    :param root: 根目录
    :param candidate: 待检路径
    :returns: 解析后的绝对路径
    :raises PathEscapeError: 越界时
    """
    root_resolved = root.resolve()
    candidate_resolved = candidate.resolve()
    if candidate_resolved != root_resolved and root_resolved not in candidate_resolved.parents:
        raise PathEscapeError(f"路径越出根目录：{candidate_resolved} 不在 {root_resolved} 之内")
    return candidate_resolved


def job_dir(root: Path, job_id: str) -> Path:
    """作业目录 = `<root>/jobs/<job_id>`（**纯函数**）。

    :param root: 工作区根目录
    :param job_id: 作业 id
    :returns: 作业目录（不创建）
    """
    validate_job_id(job_id)
    return _ensure_within(root, root / JOBS_DIR_NAME / job_id)


def material_dir(root: Path, material_id: str) -> Path:
    """素材目录 = `<root>/materials/<material_id>`（**纯函数**）。

    :param root: 工作区根目录
    :param material_id: 素材 id
    :returns: 素材目录（不创建）
    """
    validate_material_id(material_id)
    return _ensure_within(root, root / MATERIALS_DIR_NAME / material_id)


def staging_dir(root: Path) -> Path:
    """导出产物的暂存目录 = `<root>/staging`（**纯函数**）。

    :param root: 工作区根目录
    :returns: 暂存目录（不创建）
    """
    return _ensure_within(root, root / STAGING_DIR_NAME)


def quarantine_dir(root: Path, job_id: str) -> Path:
    """原片隔离目录 = `<root>/quarantine/<job_id>`（**纯函数**，默认口径下**不会**被创建）。

    :param root: 工作区根目录
    :param job_id: 作业 id
    :returns: 隔离目录（不创建）
    """
    validate_job_id(job_id)
    return _ensure_within(root, root / QUARANTINE_DIR_NAME / job_id)


def license_dir(root: Path, material_id: str) -> Path:
    """授权凭证目录 = `<root>/materials/<material_id>/license`（**纯函数**）。

    ⚠️ **为什么在 `materials/` 而不是 `jobs/`**（`AGENTS.md` §5 规则 4 + 方案 §5.3）：
    `jobs/` 用完即删 → 凭证放那里，**追溯链第二天就断了**。
    凭证是**权属记录**，必须与素材同寿命。

    :param root: 工作区根目录
    :param material_id: 素材 id
    :returns: 授权凭证目录（不创建）
    """
    return _ensure_within(root, material_dir(root, material_id) / LICENSE_DIR_NAME)


def tmp_dir(root: Path) -> Path:
    """**专用临时目录** = `<root>/.tmp`（**纯函数**；不创建）。

    ⚠️ **为什么单独一个目录**（审计 **BT2 · P3**）：原子写的临时文件**不许**落在素材目录里
    → 素材目录有守卫（`find_disallowed_artifacts`）→ 残留的 `.tmp` 会被判成
    「无法判定的文件」→ **整条素材判废**（导不进去 / 发不出去）。

    :param root: 工作区根目录
    :returns: 临时目录（不创建）
    """
    return _ensure_within(root, root / TMP_DIR_NAME)


class AtomicWriteError(OSError):
    """**原子写失败**（**含残留临时文件的名字** —— 清理失败不许静默）。

    :param message: 错误说明
    :param leftover: 清理不掉的临时文件（`None` = 没有残留）
    """

    def __init__(self, message: str, *, leftover: Path | None = None) -> None:
        super().__init__(message)
        self.leftover = leftover


def _fsync(handle: int) -> None:
    """把一个文件描述符的内容**刷到盘**（**故障注入的接缝**）。

    :param handle: 文件描述符
    :raises OSError: 刷盘失败时
    """
    os.fsync(handle)


def _replace(source: Path, target: Path) -> None:
    """**原子替换**一个文件（同文件系统内）（**故障注入的接缝**）。

    :param source: 源文件（临时文件）
    :param target: 目标文件（被替换的那个）
    :raises OSError: 替换失败时
    """
    os.replace(source, target)


def _unlink(path: Path) -> None:
    """删掉一个文件（**故障注入的接缝** · **清理失败不许静默**）。

    :param path: 文件路径
    :raises OSError: 删除失败时
    """
    path.unlink()


def _fsync_directory(directory: Path) -> None:
    """把**目录项**刷到盘（POSIX 才有意义 · Windows 上失败就忽略）。

    ⚠️ **为什么**：文件内容刷了盘、但**目录项**没刷 → 断电后**重命名可能丢失**
    → 「原子替换」的**持久性**那一半。

    :param directory: 目录
    """
    try:
        handle = os.open(directory, os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(handle)
    except OSError:
        return
    finally:
        os.close(handle)


def _remove_temporary(path: Path, unlink: Callable[[Path], None]) -> Path | None:
    """删掉临时文件（**清理失败不许静默**：重试一次，仍失败 → 返回残留路径**）。

    ⚠️ **为什么重试**：Windows 上文件被占用 / 杀毒软件扫描 → 第一次 `unlink` 可能失败
    → 立刻重试一次通常就好了。
    ⚠️ **为什么仍失败就要上报**（审计 **BT2 · P3**）：残留文件**必须**让人知道
    → 否则「写盘失败」这条诊断里**看不到**残留 → 清理责任**无人认领**。

    :param path: 临时文件路径
    :param unlink: 删除实现（接缝）
    :returns: 残留路径（`None` = 已清掉）
    """
    for _ in range(2):
        try:
            unlink(path)
        except FileNotFoundError:
            return None
        except OSError:
            continue
        return None
    return path


def atomic_write_bytes(
    target: Path,
    payload: bytes,
    *,
    tmp_dir: Path,
    fsync: Callable[[int], None] | None = None,
    replace: Callable[[Path, Path], None] | None = None,
    unlink: Callable[[Path], None] | None = None,
) -> None:
    """**原子**地写一个文件（临时文件 → `fsync` → `os.replace`）。

    ⚠️ **为什么不用** `path.write_bytes()`：**直接写会截断原文件** ——
    写到一半失败 → 原文件变成**半截** → 该素材包**此后解析全废**
    （且报错**无拒因码**）→ 审计 **BS1 · P2**（工具端）/ **BT3 · P3**（管线组包）。

    ⚠️ **四条纪律**：
      ① **临时文件落在专用临时目录**（`tmp_dir`）→ **不在素材目录内**
      → 残留**不会**被素材目录守卫判废（审计 **BT2 · P3**）；
      ② **替换用 `os.replace`**（同文件系统内原子；跨文件系统会**直接报错**，
      不会退化成「先删后写」）→ 原子性由操作系统保证；
      ③ **先 fsync 再替换** → 替换前内容已落盘；
      ④ **清理失败不许静默** → 残留文件名**写进异常正文**（审计 **BT2 · P3**）。

    ⚠️ **为什么在这里（管线侧）**：组包（`pipeline.assemble`）与工具端标注写回
    （`tool_api.annotation_write`）**写的是同一个 `package.json`**
    → 原子写必须**一处实现** → 否则两条路径迟早分叉（一条原子、一条不原子）。

    :param target: 目标文件
    :param payload: 要写的字节
    :param tmp_dir: 专用临时目录（**不在素材目录内** · 与目标同一文件系统）
    :param fsync: 刷盘实现（**故障注入接缝**；缺省用真实实现）
    :param replace: 替换实现（**故障注入接缝**；缺省用真实实现）
    :param unlink: 删除实现（**故障注入接缝**；缺省用真实实现）
      —— ⚠️ **它同时管两处清理**：第一阶段落盘失败时的清理 + 提交失败后的清理
      （审计 **BV5** · **P3**：接缝**半死**时「临时文件落盘就失败」这条
      **最常见**的故障**注入不进去**）。
    :raises AtomicWriteError: 写盘失败（**且**临时文件清理不掉）时
    :raises OSError: 写盘 / 刷盘 / 替换失败时
    """
    do_fsync = _fsync if fsync is None else fsync
    do_replace = _replace if replace is None else replace
    do_unlink = _unlink if unlink is None else unlink
    # ⚠️ **删除接缝要透传给第一阶段**（审计 **BV5** · **P3**）：旧写法里
    # `stage_bytes` **硬编码**了 `_unlink` → 「临时文件落盘就失败」这条
    # **最常见**的故障**注入不进去**（接缝半死）→ 现在**真的接上了**。
    staged = stage_bytes(target, payload, tmp_dir=tmp_dir, fsync=do_fsync, unlink=do_unlink)
    try:
        commit_staged_writes([staged], replace=do_replace)
    except BaseException as exc:
        leftover = _remove_temporary(staged.temporary, do_unlink)
        if leftover is not None:
            raise AtomicWriteError(
                f"原子写失败：{exc}；**临时文件清理也失败** → 残留 {leftover}"
                "（它在专用临时目录里，**不在素材目录内** → 不会让素材目录守卫判废；"
                "但需要人工清理）",
                leftover=leftover,
            ) from exc
        raise


@dataclass(frozen=True)
class StagedWrite:
    """一次「**已落临时文件、尚未替换**」的写（**两阶段原子写**的第一阶段产物）。

    ⚠️ **为什么要两阶段**（审计 **BU2 · P3**）：单文件原子写只保证「**一个**文件」
    替换的瞬间是原子的 → 「N 个文件要么全成、要么全不成」**它表达不了**
    → 多成员批量写回必须**先全部落临时文件**（任一失败 → **一个都没替换**），
    **再逐个替换**（替换中途失败 → **回滚已替换的那些**）。

    :param target: 目标文件（替换后它就是最终产物）
    :param temporary: 临时文件（**在专用临时目录里** · 不在素材目录内）
    :param previous: 替换前的旧字节（`None` = 原来没有这个文件 → 回滚时删掉它）
    """

    target: Path
    temporary: Path
    previous: bytes | None


def stage_bytes(
    target: Path,
    payload: bytes,
    *,
    tmp_dir: Path,
    fsync: Callable[[int], None] | None = None,
    unlink: Callable[[Path], None] | None = None,
) -> StagedWrite:
    """**第一阶段**：把内容落成临时文件（**还不替换**）。

    ⚠️ **临时文件落在专用临时目录**（`tmp_dir`）→ **不在素材目录内**
    → 残留**不会**被素材目录守卫判成「无法判定的文件」（审计 **BT2 · P3**）。

    ⚠️ **临时文件也走 `Path.write_bytes`**（不是 `os.write`）：故障注入的探针
    打在这个调用面上（审计 **BS1** 的原探针形态）→ 换成别的写法就
    「测不到真正的故障点」了。

    :param target: 目标文件（**这一步不动它**）
    :param payload: 要写的字节
    :param tmp_dir: 专用临时目录（**不在素材目录内** · 与目标同一文件系统）
    :param fsync: 刷盘实现（**故障注入接缝**；缺省用真实实现）
    :param unlink: 删除实现（**故障注入接缝**；缺省用真实实现）
      —— ⚠️ **这一条不许再硬编码**（审计 **BV5** · **P3**）：接缝**半死**时
      「临时文件落盘就失败」这条**最常见**的故障**注入不进去**
      → 清理路径**测不到** → 「清理失败不许静默」那条纪律**没有牙**。
    :returns: 已落盘的临时写（`StagedWrite`）
    :raises AtomicWriteError: 落临时文件失败**且**临时文件清理不掉时
    :raises OSError: 落临时文件失败时（临时文件会被清掉）
    """
    do_fsync = _fsync if fsync is None else fsync
    do_unlink = _unlink if unlink is None else unlink
    tmp_dir.mkdir(parents=True, exist_ok=True)
    try:
        original_mode = target.stat().st_mode & 0o777
    except OSError:
        original_mode = None
    handle, temporary_name = tempfile.mkstemp(dir=tmp_dir, prefix=target.name + ".", suffix=".tmp")
    os.close(handle)
    temporary = Path(temporary_name)
    try:
        temporary.write_bytes(payload)
        with temporary.open("r+b") as stream:
            stream.flush()
            do_fsync(stream.fileno())
        if original_mode is not None:
            with contextlib.suppress(OSError):
                os.chmod(temporary, original_mode)
    except BaseException as exc:
        # ⚠️ **清理失败不许静默**（与 `atomic_write_bytes` 同款口径 · 审计 **BT2** · **P3**）：
        # → 残留路径**写进异常正文**（否则「写盘失败」这条诊断里**看不到**残留
        # → 清理责任**无人认领**）。
        leftover = _remove_temporary(temporary, do_unlink)
        if leftover is not None:
            raise AtomicWriteError(
                f"临时文件落盘失败：{exc}；**临时文件清理也失败** → 残留 {leftover}"
                "（它在专用临时目录里，**不在素材目录内** → 不会让素材目录守卫判废；"
                "但需要人工清理）",
                leftover=leftover,
            ) from exc
        raise
    previous = target.read_bytes() if target.is_file() else None
    return StagedWrite(target=target, temporary=temporary, previous=previous)


def commit_staged_writes(
    staged: Sequence[StagedWrite],
    *,
    replace: Callable[[Path, Path], None] | None = None,
) -> None:
    """**第二阶段**：逐个 `os.replace`（**中途失败 → 回滚已替换的那些**）。

    ⚠️ **回滚也走原子写**（`atomic_write_bytes`）→ 回滚本身**不会**把文件写成半截。

    ⚠️ **回滚失败不许静默**：回滚不完整 → 诊断正文里**点名**哪些文件没恢复
    （否则「已回滚」这句话就是**假的**）。

    :param staged: 已落临时文件的写（**顺序 = 替换顺序**）
    :param replace: 替换实现（**故障注入接缝**；缺省用真实实现）
    :raises OSError: 替换失败时（**已替换的那些会被回滚**）
    """
    do_replace = _replace if replace is None else replace
    committed: list[StagedWrite] = []
    for item in staged:
        try:
            do_replace(item.temporary, item.target)
        except BaseException as exc:
            problems = _restore_committed(committed)
            if problems:
                raise OSError(
                    f"替换失败：{exc}；**回滚不完整** → {problems}"
                    "（已替换的文件没有全部恢复 → 需要人工核对）"
                ) from exc
            raise
        committed.append(item)
    for item in committed:
        _fsync_directory(item.target.parent)


def _restore_committed(committed: Sequence[StagedWrite]) -> list[str]:
    """把**已替换**的文件恢复成替换前的样子（**回滚**）。

    :param committed: 已替换的写（**逆序恢复**）
    :returns: 恢复失败的描述列表（**空列表 = 全部恢复成功**）
    """
    problems: list[str] = []
    for item in reversed(committed):
        try:
            if item.previous is None:
                item.target.unlink(missing_ok=True)
            else:
                atomic_write_bytes(item.target, item.previous, tmp_dir=item.temporary.parent)
        except OSError as exc:
            problems.append(f"{item.target}：{exc}")
    return problems


def discard_staged_writes(
    staged: Sequence[StagedWrite],
    *,
    unlink: Callable[[Path], None] | None = None,
) -> list[Path]:
    """**放弃**已落临时文件但**还没替换**的写（清掉临时文件）。

    ⚠️ **清理失败不许静默**（审计 **BT2 · P3**）→ 返回残留路径（**空列表 = 全清掉了**）。

    :param staged: 已落临时文件的写
    :param unlink: 删除实现（**故障注入接缝**；缺省用真实实现）
    :returns: 残留的临时文件路径
    """
    do_unlink = _unlink if unlink is None else unlink
    leftovers: list[Path] = []
    for item in staged:
        leftover = _remove_temporary(item.temporary, do_unlink)
        if leftover is not None:
            leftovers.append(leftover)
    return leftovers


@dataclass(frozen=True)
class Workspace:
    """工作区（`workspace/`）的布局入口。

    :param root: 工作区根目录
    """

    root: Path

    def __post_init__(self) -> None:
        object.__setattr__(self, "root", Path(self.root))

    @property
    def jobs_root(self) -> Path:
        """`jobs/` 根目录。"""
        return self.root / JOBS_DIR_NAME

    @property
    def materials_root(self) -> Path:
        """`materials/` 根目录。"""
        return self.root / MATERIALS_DIR_NAME

    @property
    def staging_root(self) -> Path:
        """`staging/` 根目录。"""
        return self.root / STAGING_DIR_NAME

    @property
    def quarantine_root(self) -> Path:
        """`quarantine/` 根目录（**默认口径下不存在**）。"""
        return self.root / QUARANTINE_DIR_NAME

    @property
    def tmp_root(self) -> Path:
        """**专用临时目录** = `<root>/.tmp`（原子写的临时文件落这里）。

        ⚠️ **不在素材目录内**（审计 **BT2 · P3**）—— 残留的临时文件
        **不会**被素材目录守卫判成「无法判定的文件」。
        """
        return tmp_dir(self.root)

    def ensure_layout(self) -> None:
        """创建三块布局（`jobs/` / `materials/` / `staging/`）。

        ⚠️ **不创建** `quarantine/` —— 它只在选择「隔离存储」口径时才出现。
        """
        self.jobs_root.mkdir(parents=True, exist_ok=True)
        self.materials_root.mkdir(parents=True, exist_ok=True)
        self.staging_root.mkdir(parents=True, exist_ok=True)

    def ensure_job(self, job_id: str) -> Path:
        """创建作业目录并返回它。

        :param job_id: 作业 id
        :returns: 作业目录
        """
        path = job_dir(self.root, job_id)
        path.mkdir(parents=True, exist_ok=True)
        return path

    def ensure_material(self, material_id: str) -> Path:
        """创建素材目录并返回它。

        :param material_id: 素材 id
        :returns: 素材目录
        """
        path = material_dir(self.root, material_id)
        path.mkdir(parents=True, exist_ok=True)
        return path

    def ensure_license_dir(self, material_id: str) -> Path:
        """创建授权凭证目录并返回它（**只允许在 `materials/` 下**）。

        :param material_id: 素材 id
        :returns: 授权凭证目录
        """
        path = license_dir(self.root, material_id)
        path.mkdir(parents=True, exist_ok=True)
        return path

    def job_file(self, job_id: str, filename: str) -> Path:
        """作业目录内的某个文件路径（**纯函数**；`filename` 必须是单段文件名）。

        :param job_id: 作业 id
        :param filename: 文件名（不含目录分隔符）
        :returns: 文件路径（不创建）
        """
        if "/" in filename or "\\" in filename or filename in {"", ".", ".."}:
            raise InvalidIdentifierError(f"filename 必须是单段文件名：{filename!r}")
        return job_dir(self.root, job_id) / filename

    def material_file(self, material_id: str, filename: str) -> Path:
        """素材目录内的某个文件路径（**纯函数**；`filename` 必须是单段文件名）。

        :param material_id: 素材 id
        :param filename: 文件名（不含目录分隔符）
        :returns: 文件路径（不创建）
        """
        if "/" in filename or "\\" in filename or filename in {"", ".", ".."}:
            raise InvalidIdentifierError(f"filename 必须是单段文件名：{filename!r}")
        return material_dir(self.root, material_id) / filename


def find_video_files(root: Path) -> list[Path]:
    """递归找出 `root` 下的**视频文件**（源片判据 = **后缀** 或 **文件头**）。

    ⚠️ **为什么补上「文件头」**（审计 **AN1 · P2**）：只认后缀 → 改名过的源片**静默通过**。

    :param root: 搜索根目录（不存在时返回空列表）
    :returns: 命中的文件路径（已排序）
    """
    if not root.exists():
        return []
    return sorted(
        path
        for path in root.rglob("*")
        if path.is_file()
        and (path.suffix.lower() in VIDEO_SUFFIXES or looks_like_video(path))
        # ⚠️ **已发布的导出产物**（T28）→ 不算源片（口径见 `is_published_export_video`）。
        and not is_published_export_video(path, path.relative_to(root))
    )


def assert_source_not_in_materials(path: Path, materials_root: Path) -> None:
    """守卫：**源片不在 `materials/` 里**（`AGENTS.md` §6 明文禁止）。

    :param path: 待检路径
    :param materials_root: `materials/` 根目录
    :raises SourceLeakError: 落在 `materials/` 之内时
    """
    resolved = path.resolve()
    materials_resolved = materials_root.resolve()
    if resolved == materials_resolved or materials_resolved in resolved.parents:
        raise SourceLeakError(f"源片不得出现在 materials/ 下：{resolved}")


def assert_materials_clean(materials_root: Path) -> None:
    """守卫：`materials/` 里**没有任何视频文件**，且**没有无法判定的文件**。

    **两道判据**（审计 **AN1 · P2**）：

    1. **视频判据** = 后缀白名单 **或** 文件头魔数（`find_video_files`）
       → 改名过的源片也**认得出来**；
    2. **允许集判据** = `materials/` 下只允许**已知制品**（`find_disallowed_artifacts`）
       → **无法判定 ⇒ 拒绝放行**（而不是「猜它大概不是源片」）。

    ⚠️ **为什么第 2 道必须有**：第 1 道认不出的容器（某些相机的专有二进制格式）
    **仍会漏** → 那一类靠「**不在允许集里 ⇒ 拒绝**」兜住。

    :param materials_root: `materials/` 根目录
    :raises SourceLeakError: 命中视频文件时
    :raises UnrecognizedArtifactError: 命中无法判定的文件时
    """
    leaked = find_video_files(materials_root)
    if leaked:
        listed = "、".join(str(path) for path in leaked)
        raise SourceLeakError(f"materials/ 下出现了视频文件（源片不得进素材库）：{listed}")
    unknown = find_disallowed_artifacts(materials_root)
    if unknown:
        listed = "、".join(str(path) for path in unknown)
        raise UnrecognizedArtifactError(
            f"materials/ 下出现了无法判定的文件（不是已知制品 → **拒绝放行**，"
            f"以免源片留在长期库）：{listed}"
            "（若确属新制品类型，请显式登记到 `MATERIAL_ALLOWED_SUFFIXES`）"
        )


def assert_license_not_in_jobs(jobs_root: Path) -> None:
    """守卫：`jobs/` 里**没有** `license/` 目录（凭证必须与素材同寿命）。

    :param jobs_root: `jobs/` 根目录
    :raises LicensePlacementError: 命中时
    """
    if not jobs_root.exists():
        return
    offenders = sorted(path for path in jobs_root.rglob(LICENSE_DIR_NAME) if path.is_dir())
    if offenders:
        listed = "、".join(str(path) for path in offenders)
        raise LicensePlacementError(f"授权凭证不得放在 jobs/ 下（jobs 用完即删）：{listed}")


def assert_workspace_invariants(workspace: Workspace) -> None:
    """**守卫组的生产入口**：一次性检查「jobs ↔ materials 严格分离」与「凭证不在 jobs/」。

    ⚠️ **为什么要有这个入口**（审计 **AM1 · P2**）：四个守卫此前**只有测试在调**
    → 红线在**生产路径上没有牙**（§6「禁止把源片复制进 materials/」**运行期不可执行**）。
    → 本函数是**被生产路径调用**的那一层（`pipeline/ingest.py` 的导入编排）。

    :param workspace: 工作区
    :raises SourceLeakError: `materials/` 里出现视频文件时
    :raises LicensePlacementError: `jobs/` 里出现 `license/` 目录时
    """
    assert_license_not_in_jobs(workspace.jobs_root)
    assert_materials_clean(workspace.materials_root)


def license_file(root: Path, material_id: str, filename: str) -> Path:
    """授权凭证文件路径（**纯函数**；**强制 ASCII** + 单段文件名）。

    ⚠️ **为什么强制 ASCII**（`AGENTS.md` §5 规则 4 + 审计 **AM11 · P3**）：
    凭证实体留在本机，但**素材包里只记「包内相对路径」** → 该路径的**文件名一律 ASCII**
    （中文名会让包内的相对路径在 JSON / URL / 日志里不可读、不可比对）。
    → 本函数是**授权凭证落盘入口**（`attach_license`）与校验的唯一实现。

    :param root: 工作区根目录
    :param material_id: 素材 id
    :param filename: 凭证文件名（**ASCII**、单段、不含路径分隔符）
    :returns: 凭证文件路径（不创建）
    :raises InvalidIdentifierError: 素材 id 不合法时
    :raises NonAsciiFilenameError: 文件名不是 ASCII / 含路径分隔符时
    """
    validate_material_id(material_id)
    if "/" in filename or "\\" in filename or filename in {"", ".", ".."}:
        raise InvalidIdentifierError(f"凭证文件名必须是单段文件名：{filename!r}")
    if not LICENSE_FILENAME_PATTERN.fullmatch(filename):
        raise NonAsciiFilenameError(
            "凭证文件名必须是最多 128 个字符的可打印 ASCII"
            f"（字母 / 数字 / `.` / `_` / `-`）：{filename!r}"
        )
    return _ensure_within(root, license_dir(root, material_id) / filename)


def attach_license(
    workspace: Workspace,
    material_id: str,
    filename: str,
    content: bytes,
) -> Path:
    """把授权凭证**落盘**到 `materials/<material_id>/license/`（**生产入口**）。

    ⚠️ **这是「凭证位置」不变式的执行点**（审计 **AM1 · P2**）：
    落盘**前**先查「`jobs/` 里不许有 `license/`」，落盘**后**再查「凭证确实在 `materials/` 里」
    → 两个守卫因此**有真实的生产调用方**（此前只有测试在调 = 运行期没有牙）。

    :param workspace: 工作区
    :param material_id: 素材 id
    :param filename: 凭证文件名（**ASCII**、单段）
    :param content: 凭证内容（**字节**）
    :returns: 凭证文件路径
    :raises NonAsciiFilenameError: 文件名不是 ASCII 时
    :raises LicensePlacementError: 凭证目录位置不对时
    """
    assert_license_not_in_jobs(workspace.jobs_root)
    target = license_file(workspace.root, material_id, filename)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(content)
    assert_license_in_materials(workspace.materials_root, material_id)
    return target


def assert_license_in_materials(materials_root: Path, material_id: str) -> Path:
    """守卫：素材的授权凭证目录**确实在** `materials/<material_id>/license`。

    :param materials_root: `materials/` 根目录
    :param material_id: 素材 id
    :returns: 授权凭证目录
    :raises LicensePlacementError: 目录缺失时
    """
    validate_material_id(material_id)
    path = materials_root / material_id / LICENSE_DIR_NAME
    if not path.is_dir():
        raise LicensePlacementError(f"授权凭证目录缺失：{path}")
    return path


class OriginalRetentionPolicy(StrEnum):
    """原片处置口径（`AGENTS.md` §5 规则 6 允许的两种）。"""

    DELETE = "delete"
    """**用完即删**（默认）—— 原片在转码成功后立即删除。"""

    QUARANTINE = "quarantine"
    """**隔离存储 + 访问日志** —— 原片移入 `quarantine/` 并留访问日志。"""


@dataclass(frozen=True)
class DisposalRecord:
    """一次原片处置的**留痕**（写进作业日志 / 访问日志）。

    :param policy: 处置口径
    :param source_path: 被处置的文件（绝对路径）
    :param result: `deleted` / `quarantined` / `failed`
    :param quarantined_to: 隔离后的落点（仅隔离口径）
    :param actor: 谁做的（工具内一般为 `tool`）
    :param timestamp: 何时（ISO 8601，UTC）
    """

    policy: OriginalRetentionPolicy
    source_path: str
    result: str
    quarantined_to: str | None
    actor: str
    timestamp: str

    def to_dict(self) -> dict[str, Any]:
        """转成可 JSON 序列化的字典（**不含**枚举对象）。

        :returns: 字典
        """
        return {
            "policy": self.policy.value,
            "source_path": self.source_path,
            "result": self.result,
            "quarantined_to": self.quarantined_to,
            "actor": self.actor,
            "timestamp": self.timestamp,
        }


def _append_jsonl(path: Path, entry: dict[str, Any]) -> None:
    """往 JSONL 文件**追加**一行（**LF 行尾**，与仓库的行尾契约一致）。

    :param path: 目标文件（父目录不存在则创建）
    :param entry: 记录（必须可 JSON 序列化）
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(entry, ensure_ascii=False, sort_keys=True) + "\n")


def _append_jsonl_strict(path: Path, entry: dict[str, Any]) -> None:
    """写一条 JSONL 记录，**写不进去就抛 `StoreError`**（审计 **AN2 · P3**）。

    ⚠️ **为什么要这一层**（审计 AN2）：`dispose_original()` 的 docstring 写的是
    「`:raises StoreError: 处置失败时`」，而**意图记录落盘失败**此前直接抛裸
    `OSError` → **异常类型与 docstring 不符**（调用方按文档捕 `StoreError` 却捕不到）。
    → 统一转成 `StoreError`，并把原始异常挂在 `__cause__` 上（**信息不丢**）。

    :param path: 目标文件（父目录不存在则创建）
    :param entry: 记录（必须可 JSON 序列化）
    :raises StoreError: 落盘失败时
    """
    try:
        _append_jsonl(path, entry)
    except OSError as exc:
        raise StoreError(f"作业日志写入失败：{path}（{exc}）") from exc


def dispose_original(
    source_path: Path,
    *,
    workspace: Workspace,
    job_id: str,
    policy: OriginalRetentionPolicy = OriginalRetentionPolicy.DELETE,
    actor: str = "tool",
    now: datetime | None = None,
) -> DisposalRecord:
    """处置原片（**转码成功后**才调用）。

    :param source_path: 原片路径
    :param workspace: 工作区
    :param job_id: 作业 id（决定作业日志的位置）
    :param policy: 处置口径
    :param actor: 谁做的
    :param now: 时间戳（**默认取当前 UTC**；测试可注入 → 保持纯函数性）
    :returns: 处置留痕
    :raises StoreError: 处置失败时（**不静默吞异常**）
    """
    validate_job_id(job_id)
    timestamp = (now or datetime.now(UTC)).astimezone(UTC).isoformat(timespec="seconds")
    job_log = workspace.job_file(job_id, "job_logs.jsonl")

    if policy is OriginalRetentionPolicy.QUARANTINE:
        target_dir = quarantine_dir(workspace.root, job_id)
        target_dir.mkdir(parents=True, exist_ok=True)
        target = target_dir / source_path.name
        try:
            shutil.move(str(source_path), str(target))
        except OSError as exc:
            _append_jsonl_strict(
                job_log,
                {
                    "action": "quarantine_original",
                    "result": "failed",
                    "source_path": str(source_path),
                    "actor": actor,
                    "timestamp": timestamp,
                    "error": str(exc),
                },
            )
            raise StoreError(f"原片隔离失败：{source_path} → {target}（{exc}）") from exc
        record = DisposalRecord(
            policy=policy,
            source_path=str(source_path),
            result="quarantined",
            quarantined_to=str(target),
            actor=actor,
            timestamp=timestamp,
        )
        _append_jsonl_strict(job_log, {"action": "quarantine_original", **record.to_dict()})
        _append_jsonl_strict(
            target_dir / "access.log", {"action": "quarantine", **record.to_dict()}
        )
        return record

    # ⚠️ **顺序不可颠倒：先落盘（意图记录），再删**（审计 **AM3 · P2**）。
    #   此前是「先删 → 再写日志」→ **日志写盘失败时原片已删且没有任何留痕**
    #   （与本模块自己登记的「删除日志必须**先落盘再删**」正好相反）。
    #   现在：**意图记录写不进去 → 原片一律不删**（抛错，原片仍在，可重试）。
    _append_jsonl_strict(
        job_log,
        {
            "action": "delete_original",
            "result": "pending",
            "source_path": str(source_path),
            "actor": actor,
            "timestamp": timestamp,
            "note": "准备删除原片（先落盘这条意图，再删文件）",
        },
    )
    try:
        source_path.unlink()
    except OSError as exc:
        # 意图记录**已经落盘** → 「删过、但没删成」是**可追溯**的；
        # 这里再补一条结果记录，明确写「删除未完成」。
        _append_jsonl_strict(
            job_log,
            {
                "action": "delete_original",
                "result": "failed",
                "source_path": str(source_path),
                "actor": actor,
                "timestamp": timestamp,
                "error": str(exc),
                "note": "删除未完成（原片仍在）",
            },
        )
        raise StoreError(f"原片删除失败：{source_path}（{exc}）") from exc
    record = DisposalRecord(
        policy=policy,
        source_path=str(source_path),
        result="deleted",
        quarantined_to=None,
        actor=actor,
        timestamp=timestamp,
    )
    _append_jsonl_strict(job_log, {"action": "delete_original", **record.to_dict()})
    return record
