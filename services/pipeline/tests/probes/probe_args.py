"""**跨层探针的共用参数与执行入口**（阶段 ② · T18-B1 · 第五十轮 **AW3** / 第五十一轮 **AX3**）。

**为什么要有这个模块**：两条跨层探针（core-read / camera-pose）**各自**起了一份 node 参数
→ 第五十轮 **AW3** 的断言**只覆盖了其中一条**（审计 **AX3** 实测：把
`--experimental-strip-types` 加回**相机探针** → 全套仍全绿 → **变异存活**）。

→ 现在：**两条探针的参数都从这里取**，且**跑之前**统一断言「不许有实验性标志」
→ **新增第三条探针**只要走 `run_probe` → **自动被守**。

⚠️ **为什么不用实验性标志**：node ≥ 22.18 **默认开启**类型剥离（仓库 `package.json` 的
`engines.node` 要求 `>= 22.18`）→ `--experimental-strip-types` **冗余**，而且它是
**实验性**的 → node 随时可能删掉它 → 删掉后跨层用例会**因与业务无关的原因硬失败**。
📌 **仓内先例**：`scripts/check.mjs` 就是**裸 `node`** 导入 `.ts` 的（无任何标志）。
"""

from __future__ import annotations

import shutil
import subprocess
from collections.abc import Sequence
from pathlib import Path
from typing import Final

#: 探针目录（本文件所在处）。
PROBES_DIR: Final[Path] = Path(__file__).resolve().parent

#: **仓库根**（`services/pipeline/tests/probes` → 上溯四级）。
REPO_ROOT: Final[Path] = PROBES_DIR.parents[3]

#: ESM resolve 钩子的注册入口（**裸 node**，不带任何实验性标志）。
REGISTER_HOOKS: Final[str] = "./services/pipeline/tests/probes/register-hooks.mjs"

#: **core-read 探针**的 node 参数（共享层的真解析器 `parseMaterial` 读素材包）。
CORE_READ_PROBE_ARGS: Final[tuple[str, ...]] = (
    "--import",
    REGISTER_HOOKS,
    "./services/pipeline/tests/probes/core-read-probe.mjs",
)

#: **相机探针**的 node 参数（玩家自己的 `front` 档机位）。
CAMERA_POSE_PROBE_ARGS: Final[tuple[str, ...]] = (
    "--import",
    REGISTER_HOOKS,
    "./services/pipeline/tests/probes/camera-pose-probe.mjs",
)

#: **实验性标志的前缀**（唯一允许出现的字面量形式 —— 它是**判定用的标记**，不是**传出去的标志**）。
#:
#: ⚠️ **为什么把它单列**：源码级守卫（`test_probe_flags.py`）按「以 `--experimental` 开头的
#: **字面量**」判违规 → 若连这个前缀标记本身都禁掉，守卫就**没法表达自己**。
EXPERIMENTAL_PREFIX: Final[str] = "--experimental"


def experimental_node_flags(args: Sequence[str]) -> tuple[str, ...]:
    """挑出**实验性** node 标志（以 `--experimental` 开头）。

    :param args: node 参数
    :returns: 实验性标志（空 = 没有）
    """
    return tuple(arg for arg in args if arg.startswith(EXPERIMENTAL_PREFIX))


def assert_no_experimental_node_flags(args: Sequence[str]) -> None:
    """**不许**传实验性 node 标志（AW3 / AX3）。

    :param args: node 参数
    :raises AssertionError: 参数里出现 `--experimental*` 时
    """
    bad = experimental_node_flags(args)
    if bad:
        raise AssertionError(f"跨层探针不许用实验性 node 标志：{list(bad)}")


def run_probe(
    args: Sequence[str],
    *,
    extra_args: Sequence[str] = (),
    stdin: bytes | None = None,
) -> str:
    """跑一个跨层探针（**先断言**参数里没有实验性标志），返回它的 **stdout**。

    ⚠️ **这是唯一的探针执行入口** → 两条既有探针与**将来新增**的探针都走它
    → 「不许用实验性标志」这条约束**自动覆盖全部探针**（审计 **AX3** 的变异存活根因）。

    :param args: node 参数（**不含** `node` 本身）
    :param extra_args: 追加的参数（如素材包目录）
    :param stdin: 标准输入（**可选**；如 ajv 探针的整包 JSON）
    :returns: 探针的标准输出（UTF-8 文本）
    :raises AssertionError: 参数里出现实验性标志时
    :raises RuntimeError: node 不可用 / 探针执行失败时
    """
    assert_no_experimental_node_flags(args)
    node = shutil.which("node")
    if node is None:
        raise RuntimeError(
            "跨层探针需要 node —— **没有 node 就无法验这条断言**"
            "（门禁本身也依赖 node，故此处判**失败**而不是静默跳过）"
        )
    completed = subprocess.run(
        [node, *args, *extra_args],
        cwd=REPO_ROOT,
        input=stdin,
        capture_output=True,
        check=False,
    )
    if completed.returncode != 0:
        raise RuntimeError(
            f"跨层探针执行失败（退出码 {completed.returncode}）："
            f"{completed.stderr.decode('utf-8', 'replace')}"
        )
    return completed.stdout.decode("utf-8")


__all__ = [
    "CAMERA_POSE_PROBE_ARGS",
    "CORE_READ_PROBE_ARGS",
    "EXPERIMENTAL_PREFIX",
    "PROBES_DIR",
    "REGISTER_HOOKS",
    "REPO_ROOT",
    "assert_no_experimental_node_flags",
    "experimental_node_flags",
    "run_probe",
]
