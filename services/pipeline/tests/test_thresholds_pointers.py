"""**阈值「唯一出处」的指针守卫**（第五十三轮 **AZ5 · P3**）。

**这一条守的是什么**：阈值的**数值**住在**一个模块**里
（`scripts/gate-thresholds.mjs`）→ 门禁脚本、工具侧、文档都**指向它**。

⚠️ **为什么这条要紧**（审计原文）：本棒把阈值从 `scripts/check.mjs` 的**内联常量**
搬到了独立模块（**动机正是「两份副本必然漂移」**），但**指针没跟着搬**
→ 照着指针去 `scripts/check.mjs` 找 → **找不到** → 要么卡住，要么**再加一份** → **漂移复发**
（本项目的老毛病：同一处漂移已经发生过三次）。

**这一条怎么补上牙**：指针**必须指向现址** + **失效指针判红**。
"""

from __future__ import annotations

from pathlib import Path

#: 仓库根。
REPO_ROOT: Path = Path(__file__).resolve().parents[3]

#: **阈值的唯一出处**（现址）。
HOME_MODULE: Path = REPO_ROOT / "scripts" / "gate-thresholds.mjs"

#: **指针文件**（文档 + 代码；**不含** `AUDIT.md` —— 那是审计方的历史原文，不归实施方改）。
POINTER_FILES: tuple[Path, ...] = (
    REPO_ROOT / "后台工具实施计划.md",
    REPO_ROOT / "tool-web" / "scripts" / "visual" / "overlay.ts",
    REPO_ROOT / "tool-web" / "scripts" / "visual" / "thresholds.ts",
    REPO_ROOT / "packages" / "material" / "fixtures" / "__snapshots__" / "README.md",
    REPO_ROOT / "scripts" / "check.mjs",
)

#: **失效指针的特征**（照着它去旧位置找 → 找不到）。
STALE_POINTERS: tuple[str, ...] = (
    "scripts/check.mjs` 的 `VISUAL_THRESHOLDS",
    "scripts/check.mjs 的 `VISUAL_THRESHOLDS",
    "写进 `scripts/check.mjs` 的 `VISUAL_THRESHOLDS`",
    "本文件的 `VISUAL_THRESHOLDS`",
    "唯一出处是 `scripts/check.mjs`",
)


def test_the_threshold_home_module_exists_and_exports_the_thresholds() -> None:
    """**唯一出处**在（且真的导出阈值）。"""
    assert HOME_MODULE.is_file(), f"阈值的唯一出处不见了：{HOME_MODULE}"
    text = HOME_MODULE.read_text(encoding="utf-8")
    assert "export const VISUAL_THRESHOLDS" in text
    for key in ("visual", "mirror", "mirrorReal"):
        assert f"{key}:" in text, f"阈值里少了 {key} 段"


def test_no_pointer_still_points_at_the_old_location() -> None:
    """**失效指针 → 判红**（逐个指针文件扫）。

    ⚠️ **反例**：把某一处指针改回 `scripts/check.mjs` → 这条立刻变红。
    """
    offenders: list[str] = []
    for path in POINTER_FILES:
        text = path.read_text(encoding="utf-8")
        for pattern in STALE_POINTERS:
            if pattern in text:
                offenders.append(f"{path.name}: {pattern}")
    assert offenders == [], f"阈值指针仍指向旧位置：{offenders}"


def test_every_pointer_file_names_the_live_module() -> None:
    """**每个提到阈值的指针文件**都点得出现址（模块路径在文件里出现）。"""
    for path in POINTER_FILES:
        text = path.read_text(encoding="utf-8")
        if "VISUAL_THRESHOLDS" not in text and "门禁阈值" not in text:
            continue
        assert "gate-thresholds.mjs" in text, f"{path.name} 没有指向阈值的现址"


def test_the_plan_points_at_the_live_module_on_every_mention() -> None:
    """**计划里每一处提到阈值的地方**都指向现址（逐行判）。"""
    path = REPO_ROOT / "后台工具实施计划.md"
    offenders: list[str] = []
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if "VISUAL_THRESHOLDS" not in line:
            continue
        if "gate-thresholds.mjs" not in line:
            offenders.append(f"第 {number} 行：{line.strip()[:60]}")
    assert offenders == [], f"计划里的阈值指针没指向现址：{offenders}"
