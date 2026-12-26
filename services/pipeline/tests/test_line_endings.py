"""**行尾契约**（审计 **AM8 · P3**）—— 手写的 Python 源码**入库一律 LF**。

⚠️ **为什么要有这个文件**：`.gitattributes` 原先**只钉了生成物**，**没钉 `*.py`** →
  「入库 blob 是 LF」只是**提交者本机 `core.autocrlf=true`** 的 clean filter 在 `git add` 时
  把 CRLF 转成 LF 的**副产品**，**不是仓库的保证** →
  换一台 `core.autocrlf` 不同的机器提交，行尾就可能变成 CRLF 入库
  （与审计 **AD3** 的病灶同族 —— 那一侧已用 `text eol=lf` + 契约测试钉死，
  **手写 Python 这一侧没有**）。

→ 本文件守住三件事：
  ① **属性被声明**（删掉 `.gitattributes` 里那行 → 这里当场变红）；
  ② **真的 git 属性机制**认它（`git check-attr` → `text: set` / `eol: lf`）；
  ③ **入库 blob 本身无 CR** + **CRLF 内容按 `.py` 路径入库时被归一**
     （用 `git hash-object --path` 走**真的 clean filter**，不是手搓正则）。

⚠️ **判据分型**：本文件是**许可型 / 公式型**断言（不抛错，只比对内容与哈希）。
"""

from __future__ import annotations

import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]

#: 被跟踪的 Python 源码（**用 git 自己列**，不手写清单 → 新增文件自动纳入）。
PY_GLOB = "*.py"

#: 用来验证「归一确实来自属性」的探针路径（**必须是仓库里真实存在的 .py**）。
PROBE_PY = "services/pipeline/src/pipeline/store.py"

#: 对照路径：**二进制**文件不做行尾归一 → 两条内容的哈希必须**不同**。
PROBE_BINARY = "packages/material/fixtures/v1-full/motion/center.bin"


def _git(*args: str, stdin: bytes | None = None) -> bytes:
    """跑一条 git 命令（**仓库根**下）。

    :param args: git 参数
    :param stdin: 标准输入（可选）
    :returns: 标准输出（字节）
    :raises RuntimeError: git 退出码非 0 时
    """
    completed = subprocess.run(
        ["git", *args],
        cwd=ROOT,
        input=stdin,
        capture_output=True,
        check=False,
    )
    if completed.returncode != 0:
        raise RuntimeError(
            f"git {' '.join(args)} 退出码 {completed.returncode}："
            f"{completed.stderr.decode('utf-8', 'replace')}"
        )
    return completed.stdout


def _tracked_python_files() -> list[str]:
    """列出**被跟踪**的 Python 文件（相对仓库根，POSIX 风格）。

    :returns: 路径列表
    """
    raw = _git("ls-files", "-z", PY_GLOB).decode("utf-8")
    return sorted(item for item in raw.split("\0") if item)


def test_gitattributes_declares_python_line_endings() -> None:
    """`.gitattributes` **必须**声明 `*.py text eol=lf`（删掉这行 → 这里变红）。"""
    attributes = (ROOT / ".gitattributes").read_text(encoding="utf-8")
    assert "*.py text eol=lf" in attributes


def test_git_attribute_engine_agrees() -> None:
    """**真的 git 属性机制**认这条规则（不是手搓正则）。

    ⚠️ `git check-attr` 读的是**仓库里生效的属性** → 属性被删 / 被改写 → 这里当场变红。
    """
    tracked = _tracked_python_files()
    assert tracked, "仓库里没有被跟踪的 .py（探测逻辑本身失效）"
    output = _git("check-attr", "text", "eol", "--", *tracked).decode("utf-8")
    # `git check-attr` 是**每个属性一行**：`<path>: <attr>: <value>`
    seen: dict[str, dict[str, str]] = {}
    for line in output.splitlines():
        path, attr, value = line.rsplit(": ", 2)
        seen.setdefault(path, {})[attr] = value
    assert len(seen) == len(tracked), f"check-attr 的输出条数与被跟踪文件数对不上：{len(seen)}"
    for path, attrs in seen.items():
        assert attrs.get("text") == "set", f"{path} 没有被标记为 text：{attrs}"
        assert attrs.get("eol") == "lf", f"{path} 的 eol 不是 lf：{attrs}"


def test_tracked_python_blobs_have_no_carriage_return() -> None:
    """**入库 blob 本身无 CR**（每个被跟踪的 `.py` 逐个查索引里的内容）。"""
    for path in _tracked_python_files():
        blob = _git("cat-file", "blob", f":{path}")
        assert b"\r" not in blob, f"{path} 的入库 blob 里含 CR（行尾不是 LF）"


def test_crlf_content_is_normalized_for_python_paths() -> None:
    """**CRLF 内容按 `.py` 路径入库时被归一**（真的 clean filter，不是手搓正则）。

    ⚠️ 关键：这里**关掉本机 `core.autocrlf`** → 归一就**只能**来自 `.gitattributes` 的
    `text` 属性 → 属性被删 → 两条哈希不同 → **这里当场变红**。
    对照：`binary` 路径**不归一**（哈希必须不同）→ 证明探针本身有牙。
    """
    crlf = b"a = 1\r\nb = 2\r\n"
    lf = b"a = 1\nb = 2\n"

    def hash_as(path: str, payload: bytes) -> str:
        return (
            _git(
                "-c",
                "core.autocrlf=false",
                "hash-object",
                f"--path={path}",
                "--stdin",
                stdin=payload,
            )
            .decode("utf-8")
            .strip()
        )

    assert hash_as(PROBE_PY, crlf) == hash_as(PROBE_PY, lf), (
        "CRLF 内容按 .py 路径入库时**没有被归一** → .gitattributes 的 *.py 规则没生效"
    )
    assert hash_as(PROBE_BINARY, crlf) != hash_as(PROBE_BINARY, lf), (
        "二进制路径竟然也被归一了 → 探针没有牙（归一判定不可信）"
    )
