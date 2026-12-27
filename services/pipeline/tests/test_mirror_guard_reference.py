"""**门禁 ⑫ 的「参照独立性」守卫**（第五十三轮 **AZ2 · P3**）。

**这一条守的是什么**：门禁 ⑫（层 1）的**参照栅格**必须是**独立于渲染画面**的东西。

⚠️ **为什么这条要紧**（审计原文）：夹具的 docstring **自己点名**要避免的失败模式是
「若拿渲染画面当参照，那就是**拿自己当参照物**（自证），镜像的世界**同样自洽**
→ **守不住任何东西**」—— **设计写了，但没有牙**：
审计方实测把参照换成**渲染画面自己** → identity = **1.0000** → 门禁**仍然绿**。

**这一条怎么补上牙**（两道）：

1. **数据侧**：参照栅格必须能**从包里的 `.bin` 关节数据重算出来**
   → 若有人把参照换成「渲染画面摊出来的曲线」→ 重算结果与参照**对不上** → 变红；
2. **源码侧**：门禁工具的**端到端那一段**不许调用 `profileFromImage`
   （= 不许拿渲染画面摊曲线）→ 参照只能来自**参照文件**。

⚠️ **本文件不需要浏览器 / 不需要真实素材** → **默认门禁里就跑**（不像层 2 那样 skip）。
"""

from __future__ import annotations

import json
import struct
from pathlib import Path

import pytest
from mirror_guard_fixture import MEMBER_ID, build_package, horizontal_profile

#: 仓库根。
REPO_ROOT: Path = Path(__file__).resolve().parents[3]

#: 门禁 ⑫ 的工具本体（层 1）。
TOOL_SOURCE: Path = REPO_ROOT / "tool-web" / "scripts" / "visual" / "mirror-guard-real.ts"

#: full 轨的 **stride**（19×3 + 19 + 1 = 77）。
FULL_STRIDE: int = 19 * 3 + 19 + 1

#: 关节数（R5）。
JOINT_COUNT: int = 19


def _read_joints(bin_path: Path) -> list[tuple[tuple[float, float, float], ...]]:
    """从 **full 轨的 `.bin`** 里读回逐帧的关节坐标。

    ⚠️ **布局** = `xyz_conf_facing` · **stride = 77**（`AGENTS.md` §3.3）
    → 前 19×3 个 float 就是**关节坐标**。

    :param bin_path: `.bin` 路径
    :returns: 逐帧的关节坐标
    """
    raw = bin_path.read_bytes()
    frame_bytes = FULL_STRIDE * 4
    frames: list[tuple[tuple[float, float, float], ...]] = []
    for index in range(len(raw) // frame_bytes):
        values = struct.unpack(
            f"<{FULL_STRIDE}f", raw[index * frame_bytes : (index + 1) * frame_bytes]
        )
        frames.append(
            tuple(tuple(values[joint * 3 : joint * 3 + 3]) for joint in range(JOINT_COUNT))
        )
    return frames


def test_the_reference_profile_is_recomputable_from_the_package_joints(tmp_path: Path) -> None:
    """**参照栅格 = 包里的关节数据摊出来的**（数据侧的那道牙）。

    ⚠️ **反例**：把参照换成**渲染画面自己**摊出来的曲线 → 重算对不上 → 变红。
    """
    material_dir, oracle_path = build_package(tmp_path)
    oracle = json.loads(oracle_path.read_text(encoding="utf-8"))
    frames = _read_joints(material_dir / "motion" / f"{MEMBER_ID}.bin")
    assert frames, "包里没有 full 轨的字节"

    checked = 0
    for entry in oracle["frames"]:
        recomputed = horizontal_profile(list(frames[int(entry["frame"])]))
        samples = entry["samples"]
        assert len(recomputed) == len(samples)
        for (got_x, got_mass), (want_x, want_mass) in zip(recomputed, samples, strict=True):
            assert got_x == pytest.approx(float(want_x), rel=1e-5)
            assert got_mass == pytest.approx(float(want_mass), rel=1e-5)
        checked += 1
    assert checked == len(oracle["frames"]) > 0


def test_the_reference_profile_is_not_degenerate(tmp_path: Path) -> None:
    """**参照栅格本身不是空的 / 不是恒零**（否则判据恒真放行）。"""
    _material_dir, oracle_path = build_package(tmp_path)
    oracle = json.loads(oracle_path.read_text(encoding="utf-8"))
    for entry in oracle["frames"]:
        masses = [float(sample[1]) for sample in entry["samples"]]
        assert sum(masses) > 0, "参照曲线的总质量为 0 → 判据恒真"
        assert max(masses) > 0


def test_the_gate_reads_the_reference_from_the_reference_file() -> None:
    """**源码侧的那道牙**：端到端那一段不许拿渲染画面摊曲线当参照。

    ⚠️ **反例**：把工具里的参照改成 `profileFromImage(渲染帧)` → 这条立刻变红。
    """
    text = TOOL_SOURCE.read_text(encoding="utf-8")
    assert "readProfileFile(options.profilePath)" in text, "门禁工具没有读参照文件"
    assert "judgeOverlay(source, renders" in text, "判据拿到的参照不是文件里的那条曲线"

    tail = text.split("export async function runMirrorGuardReal", 1)[-1]
    assert "profileFromImage" not in tail, (
        "端到端那一段不许从渲染画面摊曲线（那就是拿自己当参照物 · 自证）"
    )
