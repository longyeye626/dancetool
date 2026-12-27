"""**镜像守门 ② 的确定性测试包**（门禁 ⑫ · 层 1 的**数据侧**）。

**这个脚本干什么**：为门禁 ⑫ 的「端到端接线自检」造一份**确定性**的素材包
（`pipeline.assemble` 的真实产物）+ 一份**参照栅格**（`oracle.json`）。

⚠️ **它不是渲染器**（`AGENTS.md` §7.2「不得另写一套离屏渲染」）：
  · **画面**一律由**共享渲染器**（`@material/player`）出（工具端 `tool-web/scripts/visual/`）；
  · 本脚本只产出**数据**：素材包（世界坐标的关节序列）+ **参照栅格**
    （把关节数据摊成一根**水平质量曲线**）→ 它是**判据的参照**，不是画面。

⚠️ **为什么要有「参照栅格」**：镜像守门 ② 的判据是「**源帧**与**渲染帧**的左右结构
  对不对得上」→ 必须有一个**独立于渲染画面**的参照 → 参照只能来自**数据本身**
  （关节坐标）→ 若拿渲染画面当参照，那就是**拿自己当参照物**（自证），
  镜像的世界**同样自洽** → 守不住任何东西。

⚠️ **确定性**：姿态是**写死**的常量（不读时钟 / 不随机 / 不联网）→ 同一输入
  → **逐字节**相同的包与参照栅格。

**用法**（从仓根）：

```bash
uv run --no-sync python services/pipeline/tests/mirror_guard_fixture.py --out workspace/mirror-guard
```

**产物**：

| 路径 | 内容 |
|---|---|
| `<out>/workspace/materials/<material_id>/package.json` | 素材包清单（`assemble` 的产物） |
| `<out>/workspace/materials/<material_id>/motion/solo.bin` | full 轨二进制（stride 77） |
| `<out>/oracle.json` | 参照栅格（逐帧的水平质量曲线）+ 守门帧号 |
"""

from __future__ import annotations

import argparse
import json
from collections.abc import Sequence
from pathlib import Path

from pipeline.assemble import FullFrame, MemberSpec, PackageSpec, assemble_package
from pipeline.beats import BeatGrid
from pipeline.formation import RootSample
from pipeline.joints import JOINT_NAMES, JOINT_PARENTS
from pipeline.store import Workspace

#: 素材 id（`song_slug__version_type__editNN`；**全小写**）。
MATERIAL_ID: str = "mirror_guard__fancam__edit01"

#: 成员 id。
MEMBER_ID: str = "solo"

#: 帧率（**整数**；`AGENTS.md` §3.5）。
FPS: int = 30

#: 总帧数（**3 帧** → 守门帧 = 1 → ±1 帧时移 = 第 0 / 1 / 2 帧都取得到）。
FRAME_COUNT: int = 3

#: **守门帧**（门禁用它当「源帧」那一帧；前后各一帧用于**时移容差**）。
GUARD_FRAME: int = 1

#: 参照栅格的**分箱数**（水平方向；与渲染画面的逐列质量一一对应地重采样）。
PROFILE_BINS: int = 128

#: 每根骨段上的采样点数（骨段有厚度 → 质量沿段分布，不是只在端点）。
BONE_SAMPLES: int = 24

#: **写死的姿态**（右手系：`AGENTS.md` §3.1 —— `+X` = 角色**左手**方向 · `+Y` = 上 ·
#: `+Z` = 正前方）。
#:
#: ⚠️ **刻意做成「左右不对称」**：解剖学**左**臂向外上方抬起（`+X` 侧），
#:   解剖学**右**臂自然下垂（`-X` 侧）→ 水平质量分布**明显偏右**（= 画面右侧）
#:   → 判据的「不翻转 vs 翻转」有**可分辨的差**（否则「翻转前后一样」= 恒真断言）。
#:
#: ⚠️ `l_shoulder` / `r_shoulder` **严格关于 YZ 平面对称**（同 y 同 z）→
#:   不变式 ⑧（`normalize(cross(l_shoulder − r_shoulder, up)) == (sin(facing), 0, cos(facing))`）
#:   在 `facing = 0` 时成立。
_BASE_POSE: dict[str, tuple[float, float, float]] = {
    "hips": (0.00, 0.95, 0.00),
    "spine": (0.00, 1.10, 0.00),
    "chest": (0.00, 1.24, 0.00),
    "neck": (0.00, 1.38, 0.00),
    "head": (0.00, 1.53, 0.00),
    "l_shoulder": (0.18, 1.34, 0.00),
    "l_elbow": (0.46, 1.52, 0.00),
    "r_shoulder": (-0.18, 1.34, 0.00),
    "r_elbow": (-0.22, 1.12, 0.02),
    "r_wrist": (-0.24, 0.92, 0.04),
    "l_hip": (0.10, 0.90, 0.00),
    "l_knee": (0.12, 0.50, 0.01),
    "l_ankle": (0.13, 0.12, 0.00),
    "l_toe": (0.13, 0.00, 0.06),
    "r_hip": (-0.10, 0.90, 0.00),
    "r_knee": (-0.12, 0.50, -0.01),
    "r_ankle": (-0.13, 0.12, 0.00),
    "r_toe": (-0.13, 0.00, 0.06),
}

#: 逐帧的**左腕** x（米）—— 让三帧**明显不同** → ±1 帧的时移容差**真的被考到**
#: （守门帧的参照栅格**只能**与守门帧那张画面对上）。
_LEFT_WRIST_X: tuple[float, float, float] = (0.40, 0.72, 1.00)


def pose_at(frame_index: int) -> tuple[tuple[float, float, float], ...]:
    """某一帧的 19 个关节的**世界坐标**（顺序 = `JOINT_NAMES`）。

    :param frame_index: 帧号（0 ~ `FRAME_COUNT - 1`）
    :returns: 19 个关节的世界坐标（米）
    """
    joints = dict(_BASE_POSE)
    joints["l_wrist"] = (_LEFT_WRIST_X[frame_index], 1.66, 0.00)
    return tuple(joints[name] for name in JOINT_NAMES)


def _beat_grid() -> BeatGrid:
    """造一个最小的节拍网格（**只为把 `beats` 块填齐**）。

    :returns: 节拍网格
    """
    return BeatGrid(
        bpm=120.0,
        offset=0.0,
        beats=(0.0, 0.5),
        downbeats=(0.0,),
        eight_counts=(),
        cues=(),
    )


def _frames() -> tuple[FullFrame, ...]:
    """造逐帧的 full 轨数据（**世界坐标** · 朝向 0）。

    :returns: 逐帧数据
    """
    frames: list[FullFrame] = []
    for index in range(FRAME_COUNT):
        joints = pose_at(index)
        frames.append(
            FullFrame(
                joints=joints,
                confidences=tuple(1.0 for _ in JOINT_NAMES),
                facing=0.0,
            )
        )
    return tuple(frames)


def horizontal_profile(
    joints: Sequence[tuple[float, float, float]],
) -> list[list[float]]:
    """一帧关节坐标 → **水平质量曲线**（**参照栅格**的本体）。

    ⚠️ **口径**：沿每根骨段采样 → 质量按段长分摊 → 落到水平方向的箱里
      → 得到「每一片横向位置上有多重」的曲线（**与渲染画面的逐列质量同量纲**）。

    ⚠️ **横向坐标 = x**（右手系：`+X` = 解剖学**左**方向）→ 与 `front` 机位下
      「世界 +X 落在画面右侧」一致（`AGENTS.md` §3.1 + 门禁 ⑪ 的颜色证据）。

    ⚠️ **层 1 与层 2 共用这一个函数**（层 1：关节的**世界**坐标；层 2：源视频里
      那个人的**局部**坐标）→ 两层的**判据口径**一致。

    :param joints: 19 个关节的坐标（顺序 = `JOINT_NAMES`）
    :returns: `[x, mass]` 列表（**按 x 升序**）
    """
    masses: list[tuple[float, float]] = []
    for name, parent in JOINT_PARENTS.items():
        if parent is None:
            continue
        child_index = JOINT_NAMES.index(name)
        parent_index = JOINT_NAMES.index(parent)
        start = joints[parent_index]
        end = joints[child_index]
        for step in range(BONE_SAMPLES):
            ratio = (step + 0.5) / BONE_SAMPLES
            x = start[0] + (end[0] - start[0]) * ratio
            masses.append((x, 1.0 / BONE_SAMPLES))
    x_min = min(x for x, _ in masses)
    x_max = max(x for x, _ in masses)
    span = x_max - x_min
    bins = [0.0] * PROFILE_BINS
    for x, mass in masses:
        index = min(PROFILE_BINS - 1, int((x - x_min) / span * PROFILE_BINS))
        bins[index] += mass
    width = span / PROFILE_BINS
    return [[x_min + (index + 0.5) * width, bins[index]] for index in range(PROFILE_BINS)]


def _profile(frame_index: int) -> list[list[float]]:
    """某一帧的**参照栅格**（= 关节数据摊成的水平质量曲线）。

    :param frame_index: 帧号
    :returns: `[x, mass]` 列表（**按 x 升序**）
    """
    return horizontal_profile(pose_at(frame_index))


def build_package(out_dir: Path) -> tuple[Path, Path]:
    """组包并写出**参照栅格**。

    :param out_dir: 输出目录（**不入库**；门禁用 `workspace/` 下的临时目录）
    :returns: `(素材目录, 参照栅格文件)`
    :raises AssembleError: 组包的前置不成立时
    """
    workspace = Workspace(root=out_dir / "workspace")
    spec = PackageSpec(
        material_id=MATERIAL_ID,
        song={"version_type": "fancam"},
        source={
            "kind": "editorial",
            "url": "https://example.com/mirror-guard/fixture",
            "license": "owned",
        },
        beats_grid=_beat_grid(),
        fps=FPS,
        frame_count=FRAME_COUNT,
        members=(
            MemberSpec(
                member_id=MEMBER_ID,
                kind="full",
                start_index=0,
                roots=tuple(RootSample(x=0.0, z=0.0, facing=0.0) for _ in range(FRAME_COUNT)),
                frames=_frames(),
                name="镜像守门夹具",
                role="lead",
            ),
        ),
    )
    result = assemble_package(spec, workspace=workspace)

    oracle = {
        "material_id": MATERIAL_ID,
        "member_id": MEMBER_ID,
        "guard_frame": GUARD_FRAME,
        "fps": FPS,
        "frames": [{"frame": index, "samples": _profile(index)} for index in range(FRAME_COUNT)],
    }
    oracle_path = out_dir / "oracle.json"
    oracle_path.parent.mkdir(parents=True, exist_ok=True)
    oracle_path.write_text(
        json.dumps(oracle, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    return result.material_dir, oracle_path


def main() -> None:
    """命令行入口。"""
    parser = argparse.ArgumentParser(description="镜像守门 ② 的确定性测试包")
    parser.add_argument("--out", required=True, help="输出目录（建议放在 workspace/ 下）")
    args = parser.parse_args()

    out_dir = Path(args.out)
    material_dir, oracle_path = build_package(out_dir)
    print(
        json.dumps(
            {
                "material_id": MATERIAL_ID,
                "material_dir": str(material_dir),
                "fixtures_dir": str(material_dir.parent),
                "oracle": str(oracle_path),
                "guard_frame": GUARD_FRAME,
                "frame_count": FRAME_COUNT,
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
