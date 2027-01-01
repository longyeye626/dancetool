"""**发布脚本**（**T28** · **人工跑**）。

⚠️ **发布始终需要人工确认**（`AGENTS.md` §7.2）→ 这个脚本**由人手动执行**
→ **默认模式 = `--dry-run`**（**一个字节都不动** · 只把清单打印出来）
→ 真发布要显式 `--target local` **且**显式 `--confirm`。

⚠️ **v1 不做真传公网 CDN**（`AGENTS.md` **R21 / R16**）：
→ `--target local` = **搬到本地素材目录 + 改状态位**（**不联网**）；
→ 其它 target **一律当场拒**（**不许偷偷连公网** · 公网后端必须单独立项）。

用法（从仓根）::

    uv run --no-sync python scripts/publish.py --material <id>                  # 默认 = --dry-run
    uv run --no-sync python scripts/publish.py --material <id> --target local --confirm
    uv run --no-sync python scripts/publish.py --takedown <id> [<id> ...]
    uv run --no-sync python scripts/publish.py --revive <id> --reason "<为什么>" --actor "<谁>"

退出码：

* **0** = 成功；
* **1** = **必检项没过 → 拒绝发布**（方案 §5.9 · 任一不过就拒）；
* **2** = 用法 / 环境错（素材不存在 · 产物不齐 · 目标不支持）；
* **3** = **状态迁移被拒**（跳级 / 回退 / 复活 · 与 HTTP 的 **409** 同义）。
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent

# ⚠️ **能 import 到服务包**（`tool_api` / `pipeline`）：源码在 `services/*/src` 下
# → 装了工作区包时不必这段；没装时它让 `python scripts/publish.py` 也能跑。
for _package_root in ("services/tool-api/src", "services/tool-worker/src", "services/pipeline/src"):
    _source_root = str(REPO_ROOT / _package_root)
    if _source_root not in sys.path:
        sys.path.insert(0, _source_root)

from pipeline.store import Workspace  # noqa: E402
from tool_api import db  # noqa: E402
from tool_api.clock import SystemClock, iso_timestamp  # noqa: E402
from tool_api.config import Settings  # noqa: E402
from tool_api.publish import (  # noqa: E402
    TARGET_LOCAL,
    PublishError,
    PublishRejectedError,
    PublishResult,
    PublishTargetNotImplementedError,
    publish_material,
)
from tool_api.stages import MaterialStatusTransitionError  # noqa: E402

#: **退出码**。
EXIT_OK = 0
EXIT_REJECTED = 1
EXIT_USAGE = 2
EXIT_STATUS_REFUSED = 3


def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    """解析命令行。

    :param argv: 参数列表（**缺省 = `sys.argv[1:]`**）
    :returns: 解析结果
    """
    parser = argparse.ArgumentParser(
        prog="publish.py",
        description="发布一条素材（默认 --dry-run · 只打印清单）",
    )
    parser.add_argument("--workspace", default="workspace", help="工作区根目录（默认 workspace）")
    parser.add_argument("--material", help="要发布的素材 id")
    parser.add_argument(
        "--target",
        default="dry-run",
        choices=["dry-run", "local"],
        help="目标模式：dry-run（默认 · 只打印）/ local（搬到本地素材目录）",
    )
    parser.add_argument(
        "--confirm",
        action="store_true",
        help="人工确认（**--target local 必须显式带上** · AGENTS.md §7.2）",
    )
    return parser.parse_args(argv)


def _print_result(result: PublishResult) -> None:
    """把发布结果打印出来（**给人看**）。

    :param result: 发布结果
    """
    print(f"素材：{result.material_id}")
    print(f"目标模式：{result.target}")
    print(f"状态位：{result.status_before} → {result.status_after}")
    print(
        f"manifest 落点：{result.manifest_path if result.manifest_path else '（dry-run · 不落盘）'}"
    )
    print("")
    print("将要发布的内容（相对 key · 不含任何本地路径）：")
    for item in result.bundle:
        print(f"  {item.key}（{item.size} 字节 · sha256 {item.sha256[:12]}…）")
    print("")
    print("manifest：")
    print(json.dumps(result.manifest.to_json(), ensure_ascii=False, indent=2))


def _publish(args: argparse.Namespace) -> int:
    """**发布**那一条（`--material`）。

    :param args: 命令行参数
    :returns: 退出码
    """
    if args.target == TARGET_LOCAL and not args.confirm:
        print(
            "真发布要**人工确认**（`AGENTS.md` §7.2）→ 请显式加上 `--confirm`"
            "（`--dry-run` 不需要 · 它一个字节都不动）",
            file=sys.stderr,
        )
        return EXIT_USAGE
    settings = Settings(workspace_root=Path(args.workspace))
    if not settings.db_path.is_file():
        print(
            f"工作区里没有库文件：{settings.db_path} → 先跑工具端服务 / 登记素材", file=sys.stderr
        )
        return EXIT_USAGE
    db.init_db(settings.db_path)
    workspace = Workspace(root=settings.workspace_root)
    now = iso_timestamp(SystemClock().now())
    with db.session(settings.db_path) as conn:
        try:
            result = publish_material(
                conn,
                workspace,
                str(args.material),
                target=str(args.target),
                now=now,
                repo_root=REPO_ROOT,
            )
        except PublishRejectedError as exc:
            print(str(exc), file=sys.stderr)
            return EXIT_REJECTED
        except PublishTargetNotImplementedError as exc:
            print(str(exc), file=sys.stderr)
            return EXIT_USAGE
        except MaterialStatusTransitionError as exc:
            print(f"状态迁移被拒（与 HTTP 409 同义）：{exc}", file=sys.stderr)
            return EXIT_STATUS_REFUSED
        except PublishError as exc:
            print(str(exc), file=sys.stderr)
            return EXIT_USAGE
    _print_result(result)
    return EXIT_OK


def main(argv: list[str] | None = None) -> int:
    """脚本入口。

    :param argv: 参数列表（**缺省 = `sys.argv[1:]`**）
    :returns: 退出码
    """
    args = _parse_args(argv)
    if args.material is None:
        print(
            "用法：publish.py --material <id> [--target dry-run|local] [--confirm]", file=sys.stderr
        )
        return EXIT_USAGE
    return _publish(args)


if __name__ == "__main__":
    sys.exit(main())
