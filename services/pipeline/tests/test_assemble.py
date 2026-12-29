"""`pipeline/assemble.py` 的单测（阶段 ② · **T18-A** · 组包）。

逐条覆盖**组包**的十条硬口径（每条都有**真能触发它的反例**）：

1. **产物结构**：素材包目录 = `workspace/materials/<material_id>/`，内含 `package.json`
   + 每条轨一个 `.bin`（**ASCII 文件名**）；凭证**实体**不在包里 → 只记**相对路径**；
2. **必填字段齐**（`AGENTS.md` §3.5）；
3. **`stage_rotation` 写进包**（**可选**，**溯源数据**，不是渲染参数）；
4. **`choreo.members[]` 才有 name / role**，track **只带 `member_id`**；
5. **`annotations.facing_overrides[]`** 正好四字段（**绝对秒** · **end 开区间**）；
6. **`grid.cues` 写进 `annotations.cues`**（**不在 `beats` 块里**）；
7. **二进制布局**：full 轨 stride **77**（facing 在第 77 个）/ root 轨 stride **3**（第 3 个）；
   关节顺序来自 `JOINT_NAMES`；
8. **轨长校验**：轨长 = `frame_count − start_index`，且**必须等于** `.bin` 的实际帧数；
9. **走位口径**：root **恒为世界坐标** → 组包时**逐帧核对**「hips 水平投影 == root」
   （`assert_root_projection`）→ **前提不成立就报错**；
10. **确定性**（同一输入 → **逐字节**相同）+ **许可红线**（包里没有音频 / 视频 / 真人画面）。

⚠️ 本文件**不依赖 MediaPipe、不联网**（用**合成关节序列**）。
⚠️ **契约校验用仓内的两个校验器**（ajv + 生成的 Pydantic 模型）——**不是**手搓正则。
⚠️ **跨层**：最后一条用例拿**共享层的真解析器**（`@material/core` 的 `parseMaterial`）
   去读组出来的包 → 「产物能被共享层读」是**实测**，不是承诺。
"""

from __future__ import annotations

import json
import struct
from pathlib import Path
from typing import Any

import pytest
from pipeline.assemble import (
    FULL_FORMAT,
    FULL_LAYOUT,
    FULL_STRIDE,
    ROOT_FORMAT,
    ROOT_LAYOUT,
    ROOT_STRIDE,
    SCHEMA_VERSION,
    AssembleError,
    FullFrame,
    MemberSpec,
    PackageSpec,
    assemble_package,
    assert_material_artifacts,
    build_package_json,
    pack_full_track,
    pack_root_track,
    rollback_assembly_report,
    skeleton_spec,
    validate_package,
)
from pipeline.beats import BeatCue, BeatGrid, EightCount
from pipeline.formation import RootSample
from pipeline.generated.material_models import Material
from pipeline.joints import JOINT_NAMES
from pipeline.store import Workspace, assert_materials_clean
from probes.probe_args import (
    CAMERA_POSE_PROBE_ARGS,
    CORE_READ_PROBE_ARGS,
    experimental_node_flags,
    run_probe,
)
from test_contract_cross_layer import _ajv_validate

#: 仓库根（**唯一真相源**与共享层源码都在它下面）。
ROOT: Path = Path(__file__).resolve().parents[3]

#: **schema 的唯一真相源**（包内字段与布局写死在它那里）。
SCHEMA_PATH: Path = ROOT / "schema" / "material.schema.json"

#: 跨层探针（**共享层的真解析器**）。
PROBE_DIR: Path = Path(__file__).resolve().parent / "probes"
PROBE_HOOK: Path = PROBE_DIR / "register-hooks.mjs"
PROBE_SCRIPT: Path = PROBE_DIR / "core-read-probe.mjs"

#: 素材 id（**格式**由 schema 的 `id` 约束）。
MATERIAL_ID: str = "demo_song__music_show__edit01"

#: 全包帧数（**小** → 测试快；够用来覆盖「轨长」与「起点偏移」）。
FRAME_COUNT: int = 5


def _beat_grid() -> BeatGrid:
    """造一个**带半拍提示点**的节拍网格（**半拍**是 `annotations.cues` 的内容）。

    :returns: 节拍网格
    """
    return BeatGrid(
        bpm=120.0,
        offset=0.0,
        beats=(0.0, 0.5, 1.0, 1.5, 2.0),
        downbeats=(0.0, 1.0, 2.0),
        eight_counts=(EightCount(index=1, start=0.0, end=2.5, beat_start=0, beat_end=3),),
        cues=(BeatCue(t=0.25, type="cue", note="半拍"),),
    )


def _root(index: int) -> tuple[float, float, float]:
    """第 `index` 帧的走位（**世界坐标**，米）。

    :param index: 帧号
    :returns: `(x, 0.0, z)`
    """
    return (0.1 * index, 0.0, -0.25)


def _frame_for(root: tuple[float, float, float], index: int) -> FullFrame:
    """造一帧**世界坐标**的关节（**hips 的水平投影恰好等于 root**）。

    ⚠️ 这是**生产口径**的样本：局部 `hips` 的水平分量 ≡ 0 → 「root ≡ 髋部在地面上的
    投影」**恒成立**（第四十九轮 **AV1** 的前提）。

    :param root: 该帧的走位
    :param index: 帧号
    :returns: 一帧
    """
    joints: list[tuple[float, float, float]] = [(root[0], 0.95, root[2])]
    joints.extend((root[0] + 0.01 * i, 0.95 + 0.02 * i, root[2] - 0.01 * i) for i in range(1, 19))
    return FullFrame(
        joints=tuple(joints),
        confidences=tuple(0.9 for _ in range(19)),
        facing=0.1 * index,
    )


def _members() -> tuple[MemberSpec, ...]:
    """两个成员：一个 **full**（全身）、一个 **root**（只存走位）。

    :returns: 成员列表
    """
    roots = tuple(
        RootSample(x=_root(i)[0], z=_root(i)[2], facing=0.1 * i) for i in range(FRAME_COUNT)
    )
    frames = tuple(_frame_for(_root(i), i) for i in range(FRAME_COUNT))
    return (
        MemberSpec(
            member_id="center",
            kind="full",
            start_index=0,
            roots=roots,
            frames=frames,
            name="成员A",
            role="center",
        ),
        MemberSpec(
            member_id="left",
            kind="root",
            start_index=0,
            roots=roots,
            name="成员B",
            role="left",
        ),
    )


def _spec(**overrides: object) -> PackageSpec:
    """造一个**合法的**组包输入（可覆盖任意字段）。

    :param overrides: 覆盖项
    :returns: 组包输入
    """
    base: dict[str, object] = {
        "material_id": MATERIAL_ID,
        "song": {"title": "Demo", "version_type": "music_show"},
        "source": {
            "kind": "editorial",
            "url": "https://example.com/source/demo",
            "license": "permission_granted",
            "license_evidence": "license/authorization.eml",
        },
        "beats_grid": _beat_grid(),
        "fps": 30,
        "frame_count": FRAME_COUNT,
        "members": _members(),
        "stage_rotation": 0.0,
        "facing_overrides": (
            {"member_id": "center", "start": 1.0, "end": 2.0, "reason": "temporal_disambig"},
        ),
    }
    base.update(overrides)
    return PackageSpec(**base)  # type: ignore[arg-type]


def _core_read(material_dir: Path) -> dict[str, Any]:
    """拿**共享层的真解析器**去读一个素材包目录。

    ⚠️ **为什么用 node 探针而不是手搓校验**：要证明的是「**共享层读得懂**」
    → 就必须让**共享层的代码**自己跑一遍（`@material/core` 的 `parseMaterial`：
    版本分派 → 降级 → ajv 整包校验 → 12 条硬校验 → 轨长校验）。
    ⚠️ **探针加载的是仓内源码**（`packages/material/src/core/index.ts`）——
    不是 npm 上的包 → 跨层结论对得上「本仓的读侧」。

    :param material_dir: 素材包目录
    :returns: 探针输出（`{"ok": true, ...}` 或 `{"ok": false, "error": ...}`）
    :raises RuntimeError: node 不可用 / 探针执行失败时
    """
    # 📌 **共用入口**（第五十一轮 **AX3**）：`run_probe` **先断言**参数里没有实验性标志
    # → 两条探针（core-read / camera-pose）与**将来新增**的探针**自动**被守。
    stdout = run_probe(CORE_READ_PROBE_ARGS, extra_args=(str(material_dir),))
    return json.loads(stdout)


# ------------------------------------------------- ② 必填字段齐 + 契约校验


def test_the_assembled_package_passes_the_generated_pydantic_model() -> None:
    """**组出来的包必须过仓内生成的 Pydantic 模型**（与 schema 同源）。

    ⚠️ **「组装出来」不等于「合法」** —— 少一个必填字段 / 枚举值写错 / 多了字段
    → 模型当场拒收。

    **若把某个必填字段删掉**，这条立刻变红。
    """
    package = build_package_json(_spec())

    Material.model_validate(package)
    validate_package(package)

    for key in ("schema_version", "id", "song", "source", "beats", "choreo"):
        assert key in package
    assert package["schema_version"] == SCHEMA_VERSION


def test_the_assembled_package_passes_the_repo_ajv_validator() -> None:
    """**组出来的包必须过仓内 ajv + schema**（**跨层**校验，不只 Pydantic）。

    ⚠️ ajv 是**运行期**那一层（枚举 / 格式 / 命名约定 / `additionalProperties: false`）。

    **若给包加一个 schema 里没有的字段**（例如把提示点塞进 `beats` 块），
    这条立刻变红。
    """
    package = build_package_json(_spec())

    result = _ajv_validate(package)
    assert result["ok"], f"ajv 拒收了组出来的包：{result['errors']}"


def test_a_package_with_an_unknown_field_is_rejected_by_both_validators() -> None:
    """**负控制**：多一个字段 → **ajv 与 Pydantic 都必须拒**（证明上面两条有牙）。

    ⚠️ **没有负控制，正向断言就是恒真的**（校验器若坏了，「通过」也照样绿）。

    **若把校验器换成「什么都通过」**，这条立刻变红。
    """
    package = build_package_json(_spec())
    package["unexpected"] = "x"

    result = _ajv_validate(package)
    assert not result["ok"], "ajv 居然放行了多一个字段的包 → 正向断言不可信"

    with pytest.raises(AssembleError):
        validate_package(package)


def test_the_schema_version_stays_one() -> None:
    """**`schema_version` 仍为 1** —— 本棒**没有改任何格式**。

    ⚠️ **任何格式变更都要递增它**（`AGENTS.md` §3.4 规则 1 / 规则 2）。

    **若把它改成 2**（或跟 schema 的 `const` 不一致），这条立刻变红。
    """
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    const = schema["$defs"]["v1"]["properties"]["schema_version"]["const"]
    assert const == SCHEMA_VERSION
    assert SCHEMA_VERSION == 1


# ------------------------------------------------- ① 产物结构


def test_the_assembled_package_writes_the_package_json_and_one_bin_per_track(
    tmp_path: Path,
) -> None:
    """**产物结构**：`package.json` + **每条轨一个 `.bin`**（ASCII 文件名）。

    ⚠️ **文件名必须 ASCII**（schema 的 `relative_path` 只允许 ASCII）。

    **若把轨的文件名改成成员 id 之外的东西**（或用非 ASCII 名），这条立刻变红。
    """
    workspace = Workspace(root=tmp_path)
    result = assemble_package(_spec(), workspace=workspace)

    assert result.package_path.name == "package.json"
    assert result.package_path.parent == result.material_dir
    assert result.material_dir == tmp_path / "materials" / MATERIAL_ID

    names = sorted(path.name for path in result.track_paths)
    assert names == ["center.bin", "left.root.bin"]
    for path in result.track_paths:
        assert path.name.isascii()
        assert path.read_bytes()


def test_the_license_evidence_is_only_a_relative_path_and_the_entity_is_not_in_the_package(
    tmp_path: Path,
) -> None:
    """**凭证实体不进包**（`AGENTS.md` §5 规则 4）→ 包内**只记相对路径**。

    ⚠️ 凭证实体在 `workspace/materials/<material_id>/license/`（由**登记**流程放），
    **不随 CDN 分发** → 组包器**不许**把它写进包里。

    **若组包器把凭证实体拷进包目录**，这条立刻变红。
    """
    workspace = Workspace(root=tmp_path)
    result = assemble_package(_spec(), workspace=workspace)

    package = json.loads(result.package_path.read_text(encoding="utf-8"))
    assert package["source"]["license_evidence"] == "license/authorization.eml"

    assert not (result.material_dir / "license").exists()
    assert not (result.material_dir / "license" / "authorization.eml").exists()


# ------------------------------------------------- ③ stage_rotation


def test_the_stage_rotation_is_written_into_the_package() -> None:
    """**`stage_rotation` 写进包**（**溯源数据**，不是渲染参数）。

    ⚠️ 施加时机 = **转换阶段**（T17）→ 包内坐标**即舞台坐标** → 渲染器**不读**这个字段。

    **若把它漏掉**（或写成 `None`），这条立刻变红。
    """
    package = build_package_json(_spec(stage_rotation=1.5707963267948966))
    assert package["stage_rotation"] == pytest.approx(1.5707963267948966)

    package = build_package_json(_spec(stage_rotation=None))
    assert "stage_rotation" not in package


# ------------------------------------------------- ④ members vs tracks


def test_the_name_and_role_live_only_in_the_members_block() -> None:
    """**`choreo.members[]` 才有 name / role** —— track **只带 `member_id`**。

    ⚠️ 两份权威必然出现「渲染端的名字 ≠ 队形图里的角色」（schema 的说明）。

    **若把 name / role 塞进 track**，这条立刻变红。
    """
    package = build_package_json(_spec())
    choreo = package["choreo"]
    assert isinstance(choreo, dict)

    members = choreo["members"]
    tracks = choreo["tracks"]
    assert isinstance(members, list) and isinstance(tracks, list)

    by_id = {member["member_id"]: member for member in members}
    assert by_id["center"]["name"] == "成员A"
    assert by_id["center"]["role"] == "center"

    for track in tracks:
        assert set(track) & {"name", "role"} == set()


# ------------------------------------------------- ⑤ facing_overrides


def test_the_facing_overrides_land_in_annotations_with_exactly_four_fields() -> None:
    """**`annotations.facing_overrides[]`** 正好四字段（**绝对秒** · **end 开**）。

    ⚠️ schema 是 `additionalProperties: false` → 第五个字段就是**非法包**。

    **若少一个字段**（或加一个），这条立刻变红。
    """
    package = build_package_json(_spec())
    annotations = package["annotations"]
    assert isinstance(annotations, dict)

    overrides = annotations["facing_overrides"]
    assert isinstance(overrides, list)
    assert overrides == [
        {"member_id": "center", "start": 1.0, "end": 2.0, "reason": "temporal_disambig"}
    ]
    assert set(overrides[0]) == {"member_id", "start", "end", "reason"}


# ------------------------------------------------- ⑥ 半拍提示点


def test_the_half_beat_cues_land_in_annotations_and_never_in_the_beats_block() -> None:
    """**`grid.cues` → `annotations.cues`**（**不在 `beats` 块里**）。

    ⚠️ `beats` 块是 `additionalProperties: false` → 塞不进去；
    漏掉 → 半拍信息**静默丢失**且**不报错**（审计 AO4）。

    **若把提示点漏掉**（或塞进 `beats` 块），这条立刻变红。
    """
    package = build_package_json(_spec())
    annotations = package["annotations"]
    assert isinstance(annotations, dict)

    cues = annotations["cues"]
    assert isinstance(cues, list)
    assert cues == [{"t": 0.25, "type": "cue", "note": "半拍"}]
    assert "cues" not in package["beats"]


# ------------------------------------------------- ⑦ 二进制布局


def test_the_joint_order_comes_from_the_canonical_names_not_from_a_hand_copy() -> None:
    """**关节顺序来自 `JOINT_NAMES`**（**不许**手抄、**不许**调整顺序）。

    ⚠️ 顺序即**二进制里的下标顺序** → 照错误顺序「更正」会制造**真的二进制错位**
    且**不报错**（审计 AE5）。

    **若把 `joint_names` 的顺序改动**，这条立刻变红。
    """
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    prefix_items = schema["$defs"]["skeleton"]["properties"]["joint_names"]["prefixItems"]
    expected = [item["const"] for item in prefix_items]

    assert list(JOINT_NAMES) == expected
    assert skeleton_spec()["joint_names"] == expected


def test_the_full_track_stride_is_seventy_seven_and_the_root_stride_is_three() -> None:
    """**两个 stride 不许混用**：full 轨 **77**（facing 在第 77 个）/ root 轨 **3**（第 3 个）。

    ⚠️ 用错 → 读侧**整段错位**且**不报错**。

    **若把任一 stride 改掉**，这条立刻变红。
    """
    assert FULL_STRIDE == 19 * 3 + 19 + 1
    assert ROOT_STRIDE == 3
    assert FULL_STRIDE != ROOT_STRIDE
    assert FULL_FORMAT == "bin_f32_v1"
    assert FULL_LAYOUT == "xyz_conf_facing"
    assert ROOT_FORMAT == "bin_root_f32_v1"
    assert ROOT_LAYOUT == "xz_facing"


def test_the_packed_bytes_put_the_facing_at_the_right_offset() -> None:
    """**对着字节布局**断言 facing 的落位（**不是**「源码里不许出现 77」）。

    ⚠️ 原守卫只禁**字面量 77** → 写成 `19*3+19+1` 就绕过。

    **若把 root 轨的 facing 写到别的落位**，这条立刻变红。
    """
    root_bytes = pack_root_track([RootSample(x=1.0, z=2.0, facing=0.5)])
    assert struct.unpack("<3f", root_bytes) == pytest.approx((1.0, 2.0, 0.5))

    frame = FullFrame(
        joints=tuple((0.0, 0.0, 0.0) for _ in range(19)),
        confidences=tuple(0.9 for _ in range(19)),
        facing=0.25,
    )
    full_bytes = pack_full_track([frame])
    values = struct.unpack("<77f", full_bytes)
    assert values[76] == pytest.approx(0.25)
    assert values[2] == pytest.approx(0.0)


def test_the_root_track_has_no_skeleton_and_the_full_track_has_one() -> None:
    """**`kind == "root"` 的轨不许带 `skeleton`**（schema 明令禁止）。

    ⚠️ 给了就是**非法包**（`additionalProperties: false` + 条件规则）。

    **若给 root 轨塞进 skeleton**，这条立刻变红。
    """
    package = build_package_json(_spec())
    choreo = package["choreo"]
    assert isinstance(choreo, dict)
    tracks = {track["member_id"]: track for track in choreo["tracks"]}

    assert "skeleton" in tracks["center"]
    assert "skeleton" not in tracks["left"]
    assert "root_format" not in tracks["center"]
    assert tracks["left"]["root_format"] == ROOT_FORMAT
    assert tracks["left"]["root_layout"] == ROOT_LAYOUT


# ------------------------------------------------- ⑧ 轨长校验


def test_a_track_length_that_does_not_match_frame_count_is_refused() -> None:
    """**轨长 = `frame_count − start_index`** —— 不一致 = 数据损坏 → **报错**。

    ⚠️ `AGENTS.md` §3.3：**不许**补帧、**不许**兜底。

    **若把轨长校验去掉**（或改成补帧），这条立刻变红。
    """
    members = _members()
    short = members[0].roots[:-1]

    with pytest.raises(AssembleError):
        build_package_json(
            _spec(
                members=(
                    MemberSpec(
                        member_id="center",
                        kind="full",
                        start_index=0,
                        roots=short,
                        frames=members[0].frames[:-1],
                    ),
                )
            )
        )


def test_a_start_index_that_offsets_the_track_length_is_refused() -> None:
    """**`start_index` 改变了轨长** → 轨长必须跟着变，否则报错。

    ⚠️ `start_index` 是**全局帧偏移**，**不是**成员序号。

    **若把轨长校验写成「只看成员序号」**，这条立刻变红。
    """
    members = _members()
    with pytest.raises(AssembleError):
        build_package_json(
            _spec(
                members=(
                    MemberSpec(
                        member_id="center",
                        kind="full",
                        start_index=2,
                        roots=members[0].roots,
                        frames=members[0].frames,
                    ),
                )
            )
        )


def test_the_written_bin_length_matches_the_declared_track_length(tmp_path: Path) -> None:
    """**`.bin` 的实际帧数必须等于声明的轨长**（组包后**自检**）。

    ⚠️ 写坏了（截断 / 多写）→ 读侧**解析期报错**；组包期就该挡住。

    **若去掉写后自检**（或把 stride 写错），这条立刻变红。
    """
    workspace = Workspace(root=tmp_path)
    result = assemble_package(_spec(), workspace=workspace)

    package = json.loads(result.package_path.read_text(encoding="utf-8"))
    choreo = package["choreo"]
    assert isinstance(choreo, dict)

    for track, path in zip(choreo["tracks"], result.track_paths, strict=True):
        stride = FULL_STRIDE if track["kind"] == "full" else ROOT_STRIDE
        expected = (choreo["frame_count"] - track["start_index"]) * stride * 4
        assert path.stat().st_size == expected


# ------------------------------------------------- ⑨ 走位口径（AV1 的代码级断言）


def test_a_root_that_does_not_match_the_hips_projection_is_refused() -> None:
    """**前提不成立就报错**（`assert_root_projection` 在组包路径上**有牙**）。

    ⚠️ 非退化样本（局部 hips ≠ 0）→ 世界帧的 hips 水平投影 ≠ root
    → 「root ≡ 髋部在地面上的投影」这个推论**不成立** → **拒绝组包**。

    **若把逐帧核对去掉**，这条立刻变红。
    """
    members = _members()
    broken_root = tuple(RootSample(x=0.9, z=-0.25, facing=0.0) for _ in range(FRAME_COUNT))
    broken = MemberSpec(
        member_id="center",
        kind="full",
        start_index=0,
        roots=broken_root,
        frames=members[0].frames,
    )

    with pytest.raises(AssembleError) as info:
        build_package_json(_spec(members=(broken,)))
    assert "投影" in str(info.value)


def test_a_frame_without_hips_is_refused_instead_of_being_packed() -> None:
    """**`hips` 缺失 → 无法核对前提 → 拒绝组包**（**不许**悄悄装进包里）。

    ⚠️ 前提「局部 `hips` ≡ (0,0,0)」在 `hips` 缺失时**不可验证**
    → 组包器**不许**把「没法核对」当成「核对通过」。

    **若把 hips 缺失当成「跳过该帧」**，这条立刻变红。
    """
    members = _members()
    frames = list(members[0].frames)
    first = frames[0]
    frames[0] = FullFrame(
        joints=(None, *first.joints[1:]),
        confidences=first.confidences,
        facing=first.facing,
    )
    broken = MemberSpec(
        member_id="center",
        kind="full",
        start_index=0,
        roots=members[0].roots,
        frames=tuple(frames),
    )

    with pytest.raises(AssembleError) as info:
        build_package_json(_spec(members=(broken,)))
    assert "hips" in str(info.value)


# ------------------------------------------------- ⑩ 确定性 + 许可红线


def test_assembling_twice_produces_byte_identical_output(tmp_path: Path) -> None:
    """**确定性**：同一输入 → **逐字节**相同（**不许**时间戳 / 随机数）。

    ⚠️ `scale` 会写进 `.bin` → 不确定 = **跨机器不可复现**。

    **若组包器里出现时间戳 / 随机数**，这条立刻变红。
    """
    first = Workspace(root=tmp_path / "a")
    second = Workspace(root=tmp_path / "b")

    result_a = assemble_package(_spec(), workspace=first)
    result_b = assemble_package(_spec(), workspace=second)

    assert result_a.package_path.read_bytes() == result_b.package_path.read_bytes()
    for path_a, path_b in zip(result_a.track_paths, result_b.track_paths, strict=True):
        assert path_a.read_bytes() == path_b.read_bytes()


def test_the_package_contains_no_audio_no_video_and_no_people(tmp_path: Path) -> None:
    """**R7 / `AGENTS.md` §5**：包里**不得**有音频、原始视频、真人画面。

    ⚠️ 素材包里**只有**编排数据。

    **若组包器把源片写进包里**（或拷进 `license/` 之外的目录），这条立刻变红。
    """
    workspace = Workspace(root=tmp_path)
    result = assemble_package(_spec(), workspace=workspace)

    written = sorted(
        path.relative_to(result.material_dir).as_posix()
        for path in result.material_dir.rglob("*")
        if path.is_file()
    )
    assert written == ["motion/center.bin", "motion/left.root.bin", "package.json"]

    assert_materials_clean(workspace.materials_root)


def test_the_missing_joints_and_facings_are_reported_instead_of_being_silent(
    tmp_path: Path,
) -> None:
    """**缺失不许静默** → 写进 `AssembleResult.warnings`。

    ⚠️ 二进制格式**没有**缺失标记位（缺失关节 → 坐标 0.0 + conf 0.0）→ **必须**如实登记。

    **若把告警去掉**，这条立刻变红。
    """
    members = _members()
    frames = list(members[0].frames)
    first = frames[0]
    # `hips`（下标 0）**不能**缺 —— 缺了就**无法核对走位前提** → 那是另一个用例；
    # 这里缺的是**别的**关节（`l_wrist`，下标 8）。
    joints = list(first.joints)
    joints[8] = None
    frames[0] = FullFrame(
        joints=tuple(joints),
        confidences=first.confidences,
        facing=None,
    )
    spec = _spec(
        members=(
            MemberSpec(
                member_id="center",
                kind="full",
                start_index=0,
                roots=members[0].roots,
                frames=tuple(frames),
            ),
        )
    )

    workspace = Workspace(root=tmp_path)
    result = assemble_package(spec, workspace=workspace)

    assert result.warnings
    assert any("关节" in item for item in result.warnings)
    assert any("朝向" in item for item in result.warnings)


# ------------------------------------------------- 跨层：共享层的真解析器读得懂


def test_the_shared_layer_parser_reads_the_assembled_package(tmp_path: Path) -> None:
    """**组出来的包必须能被共享层（`@material/core`）的解析器读**。

    ⚠️ **这是跨层断言**：跑的是**仓内**的 `packages/material/src/core/index.ts`
    （`parseMaterial`：版本分派 → 降级 → ajv 整包校验 → 12 条硬校验 → 轨长校验）
    → 「产物能被共享层读」是**实测**，不是承诺。
    ⚠️ **版本分支**：`schema_version = 1` → 走 `parseV1` 分支（`schemaVersion` 回读为 1）。

    **若组出来的包不合法**（或版本写错），这条立刻变红。
    """
    workspace = Workspace(root=tmp_path)
    result = assemble_package(_spec(), workspace=workspace)

    probe = _core_read(result.material_dir)
    assert probe["ok"], f"共享层解析器拒收了组出来的包：{probe}"
    assert probe["schemaVersion"] == 1
    assert probe["trackCount"] == 2
    assert probe["id"] == MATERIAL_ID


def test_the_shared_layer_parser_refuses_a_package_with_a_truncated_track(
    tmp_path: Path,
) -> None:
    """**负控制**：把 `.bin` 截断 → 共享层解析器**必须报错**（证明上一条有牙）。

    ⚠️ 轨长校验是**读侧**的最后一道闸 → 组包期自检 + 读侧复核**双保险**。

    **若把轨长校验去掉**，这条立刻变红。
    """
    workspace = Workspace(root=tmp_path)
    result = assemble_package(_spec(), workspace=workspace)

    target = result.track_paths[0]
    target.write_bytes(target.read_bytes()[:-4])

    probe = _core_read(result.material_dir)
    assert not probe["ok"], "共享层解析器居然读得懂被截断的轨 → 轨长校验没牙"
    assert probe["errorName"] == "TrackDataError"


def test_the_shared_layer_parser_dispatches_on_the_schema_version(tmp_path: Path) -> None:
    """**版本分支**：`schema_version` 改成 2 → 共享层**必须**抛「版本不认识」。

    ⚠️ `AGENTS.md` §3.4 规则 7 / 规则 8：**未识别的版本必须抛明确错误**
    —— 不静默降级、不猜、不尽力渲染。

    **若把版本分派去掉**（或改成静默降级），这条立刻变红。
    """
    workspace = Workspace(root=tmp_path)
    result = assemble_package(_spec(), workspace=workspace)

    package = json.loads(result.package_path.read_text(encoding="utf-8"))
    package["schema_version"] = 2
    result.package_path.write_text(json.dumps(package, ensure_ascii=False), encoding="utf-8")

    probe = _core_read(result.material_dir)
    assert not probe["ok"], "共享层解析器居然放行了 schema_version = 2"
    assert probe["errorName"] == "UnsupportedSchemaVersionError"


# ------------------------------------------------- 写入侧校验（第五十轮 **AW1** 整改）


def test_a_facing_override_that_points_at_an_unknown_member_is_refused() -> None:
    """**AW1 反例 ①**：覆盖记录指向**不存在的成员** → 组包器**必须报错**。

    ⚠️ **为什么组包器要拦**（第五十轮 **AW1**）：schema **表达不了**
    「`member_id` 必须对应某条 `choreo.tracks[].member_id`」→ **共享层的读侧
    硬校验 ⑪** 会**当场拒收**这样的包 → 若组包器放行，**失败点被推后**到
    「导入 / 入库」那一刻 → 违反「**组包期就报错**」的原则。

    **若把 `_validate_facing_overrides` 的成员检查去掉**，这条立刻变红。
    """
    spec = _spec(
        facing_overrides=(
            {"member_id": "ghost", "start": 1.0, "end": 2.0, "reason": "temporal_disambig"},
        )
    )

    with pytest.raises(AssembleError, match="member_id"):
        build_package_json(spec)


def test_a_zero_length_facing_override_interval_is_refused() -> None:
    """**AW1 反例 ②**：**零长度**覆盖区间（`start == end`）→ 组包器**必须报错**。

    ⚠️ **共享层的读侧硬校验 ⑦** 要求 `start < end`（零长度区间不合法）→
    组包器放行 = 产出一个**读侧当场拒收**的包。

    **若把 `_validate_facing_overrides` 的区间检查去掉**，这条立刻变红。
    """
    spec = _spec(
        facing_overrides=(
            {"member_id": "center", "start": 1.0, "end": 1.0, "reason": "temporal_disambig"},
        )
    )

    with pytest.raises(AssembleError, match="零长度"):
        build_package_json(spec)


def test_a_refused_facing_override_leaves_no_half_written_package(tmp_path: Path) -> None:
    """**AW1（组包期就报错）**：校验不过 → **产物目录里不许留下半成品**。

    ⚠️ 「先校验 → 再写二进制 → 最后写 manifest」这条顺序的意义就在这里：
    校验不过时**一个字节都不许落盘**（否则目录里会留下一个**看起来成功**的包）。

    **若把 `assemble_package` 改成「先写再校验」**，这条立刻变红。
    """
    workspace = Workspace(root=tmp_path)
    spec = _spec(
        facing_overrides=(
            {"member_id": "ghost", "start": 1.0, "end": 2.0, "reason": "temporal_disambig"},
        )
    )

    with pytest.raises(AssembleError):
        assemble_package(spec, workspace=workspace)

    material_dir = tmp_path / "materials" / MATERIAL_ID
    assert not material_dir.exists(), "校验不过却落了半成品 → 组包器必须先校验再写"


def test_the_shared_layer_refuses_the_same_two_packages_the_assembler_refuses(
    tmp_path: Path,
) -> None:
    """**AW1 的跨层对照**：写入侧与读侧**同口径**（读侧拒收的，组包器也拒收）。

    ⚠️ **为什么要对照**：组包器的两条检查是**照着共享层的硬校验 ⑦ / ⑪ 写的**
    → 必须证明**两边拒的是同一批包**（否则「同口径」只是嘴上说说）。
    → 本条**手工**造出两个坏包（绕过组包器）→ 共享层**必须**都拒
    （`HardCheckError`）→ 证明组包器的两条检查**对准了真实的拒收条件**。

    **若共享层的硬校验改名 / 改判据**，这条立刻变红。
    """
    workspace = Workspace(root=tmp_path)
    result = assemble_package(_spec(), workspace=workspace)
    package = json.loads(result.package_path.read_text(encoding="utf-8"))

    ghost = json.loads(json.dumps(package))
    ghost["annotations"]["facing_overrides"][0]["member_id"] = "ghost"
    zero = json.loads(json.dumps(package))
    overrides = zero["annotations"]["facing_overrides"][0]
    overrides["end"] = overrides["start"]

    for name, broken in (("ghost_member", ghost), ("zero_length", zero)):
        target = result.material_dir / "package.json"
        target.write_text(json.dumps(broken, ensure_ascii=False), encoding="utf-8")
        probe = _core_read(result.material_dir)
        assert not probe["ok"], f"{name}：共享层居然放行了这个坏包"
        assert probe["errorName"] == "HardCheckError", f"{name}：错误类型不对：{probe}"


def test_the_cross_layer_probe_uses_no_experimental_node_flag() -> None:
    """**AW3 / AX3 断言**：跨层探针**不许**传任何 `--experimental-*` 标志。

    ⚠️ **为什么要断言它**：node ≥ 22.18 **默认开启**类型剥离 → `--experimental-strip-types`
    **冗余**，而且它是**实验性**的 → node 随时可能删掉它 → 删掉后跨层用例
    **因与业务无关的原因**硬失败（审计 AW3 实测：标志被删 → 3 条跨层用例硬失败）。
    ⚠️ **仓内先例**：`scripts/check.mjs` 就是**裸 `node`** 导入 `.ts` 的。

    ⚠️ **覆盖面（第五十一轮 AX3 整改）**：这条**逐条覆盖两条探针**
    （core-read · camera-pose）—— 原先只覆盖 core-read → 审计实测
    「把标志加回**相机探针** → 全套仍全绿」（变异存活）。
    📌 另有**源码级**守卫（`test_probe_flags.py`）兜住**将来新增**的探针。

    **若有人把 `--experimental-strip-types`（或别的实验性标志）加回来**，这条立刻变红。
    """
    for args in (CORE_READ_PROBE_ARGS, CAMERA_POSE_PROBE_ARGS):
        experimental = list(experimental_node_flags(args))
        assert experimental == [], f"跨层探针不许用实验性 node 标志：{experimental}"


def test_the_material_artifacts_check_rejects_a_material_without_an_assembled_package(
    tmp_path: Path,
) -> None:
    """**没有组包产物 → 不许发布**（审计 **BM1** · **发布前置**的一半）。

    ⚠️ **反例**：把产物存在性检查去掉 → 素材能被标成 `published` 而产物是空的
    → **状态位与事实不符**（**不报错**）→ 本用例**红**。
    """
    workspace = Workspace(root=tmp_path)

    with pytest.raises(AssembleError):
        assert_material_artifacts(workspace, MATERIAL_ID)


def test_the_material_artifacts_check_rejects_a_package_whose_derived_file_is_missing(
    tmp_path: Path,
) -> None:
    """**包声明了不存在的 `derived.*` → 写入侧必须拒**（审计 **BM7**）。

    ⚠️ **读侧不校验存在性**（共享层禁止 IO）→ 缺文件 → 播放端 **404 且不报错**
    → **写入侧**（组包 / 发布）必须保证落盘。

    **若把 `derived.*` 的存在性检查去掉**，这条立刻变红。
    """
    workspace = Workspace(root=tmp_path)
    result = assemble_package(_spec(), workspace=workspace)
    package = json.loads(result.package_path.read_text(encoding="utf-8"))
    package["derived"] = {"landscape_video": "landscape.mp4"}
    result.package_path.write_text(json.dumps(package, ensure_ascii=False), encoding="utf-8")

    with pytest.raises(AssembleError):
        assert_material_artifacts(workspace, MATERIAL_ID)


def test_the_material_artifacts_check_accepts_a_package_whose_derived_files_exist(
    tmp_path: Path,
) -> None:
    """**负控制**：`derived.*` **真的落盘** → 产物断言**必须放行**。"""
    workspace = Workspace(root=tmp_path)
    result = assemble_package(_spec(), workspace=workspace)
    (result.material_dir / "landscape.mp4").write_bytes(b"fake")
    package = json.loads(result.package_path.read_text(encoding="utf-8"))
    package["derived"] = {"landscape_video": "landscape.mp4"}
    result.package_path.write_text(json.dumps(package, ensure_ascii=False), encoding="utf-8")

    assert_material_artifacts(workspace, MATERIAL_ID)


def test_the_assembled_package_satisfies_the_material_artifacts_check(tmp_path: Path) -> None:
    """**组包产物自证在位**（审计 **BM1 / BM7**）：刚组出来的包必须过产物断言。"""
    workspace = Workspace(root=tmp_path)
    assemble_package(_spec(), workspace=workspace)

    assert_material_artifacts(workspace, MATERIAL_ID)


def test_the_material_artifacts_check_rejects_a_package_that_does_not_satisfy_the_schema(
    tmp_path: Path,
) -> None:
    """**包不满足 schema 契约 → 不许发布**（审计 **BM8** · P3 · **拒绝型**）。

    ⚠️ **反例**：把发布前置里的 schema 校验去掉 → **id 正确但 schema 不合法的包能发布成功**
    → 播放端解析失败被推迟到 CDN 侧 → **发布当时不报错** → 本用例**红**。
    """
    workspace = Workspace(root=tmp_path)
    result = assemble_package(_spec(), workspace=workspace)
    package = json.loads(result.package_path.read_text(encoding="utf-8"))
    # ⚠️ **只把 schema_version 改坏**（**id 保持正确**）→ 这条用例**只**咬 schema 校验
    #    （若整包写成 `{}`，id 不一致那条判据会先拒 → 本用例就**测不到 schema 校验**了）。
    package["schema_version"] = 2
    result.package_path.write_text(json.dumps(package, ensure_ascii=False), encoding="utf-8")

    with pytest.raises(AssembleError):
        assert_material_artifacts(workspace, MATERIAL_ID)


def test_the_material_artifacts_check_rejects_a_package_whose_id_differs_from_the_material_id(
    tmp_path: Path,
) -> None:
    """**包内 id 与素材 id 不一致 → 不许发布**（审计 **BM8** · P3 · **拒绝型**）。

    ⚠️ **反例**：把 id 比对去掉 → 「包内自指」与「外部索引」打架 → 本用例**红**。
    """
    workspace = Workspace(root=tmp_path)
    result = assemble_package(_spec(), workspace=workspace)
    package = json.loads(result.package_path.read_text(encoding="utf-8"))
    package["id"] = "other_song__music_show__edit01"
    result.package_path.write_text(json.dumps(package, ensure_ascii=False), encoding="utf-8")

    with pytest.raises(AssembleError):
        assert_material_artifacts(workspace, MATERIAL_ID)


def test_the_material_artifacts_check_accepts_a_package_that_passes_the_schema_check(
    tmp_path: Path,
) -> None:
    """**负控制**：组出来的包（**过 schema** · id 对得上）→ 产物断言**必须放行**。

    ⚠️ **BM8 的对照面**：前两条是「拒绝型」，这一条是「许可型」——
    判据若写成「一律拒」，本条会红（**守门不许退化成一刀切拒**）。
    """
    workspace = Workspace(root=tmp_path)
    result = assemble_package(_spec(), workspace=workspace)
    package = json.loads(result.package_path.read_text(encoding="utf-8"))
    validate_package(package)

    assert_material_artifacts(workspace, MATERIAL_ID)


# ------------------------------------------------- ⑪ 回滚账本（审计 BX3）


def test_the_package_json_is_in_the_rollback_ledger(tmp_path: Path) -> None:
    """**`package.json` 也进回滚账本**（审计 **BX3 · P2**）。

    ⚠️ 此前账本里**只有 `.bin`** → CAS 失败时回滚把 `.bin` 还原了、
    **却把新写的 `package.json` 留在原地** → 目录变成「旧 .bin + 新 manifest」
    → 按 §3.3 的**轨长校验**这条素材**读不出来**（一条本来可用的素材变成废品），
    而回滚**自认「干净」**（返回空问题列表）→ **不报错**。
    """
    workspace = Workspace(root=tmp_path)
    result = assemble_package(_spec(), workspace=workspace)
    touched_names = {path.name for path, _ in result.touched}
    assert "package.json" in touched_names, (
        "package.json 必须进回滚账本（否则回滚会留下新旧混合的废品目录）"
    )


def test_the_rollback_restores_the_directory_to_the_pre_assembly_state(tmp_path: Path) -> None:
    """**回滚后目录逐文件核对 == 组包前**（审计 **BX3 · P2**）。

    ⚠️ 这条是 BX3 的**可证伪判据**：若 `package.json` 不在账本里 → 回滚后它还在
    → `leftover` 非空 → `is_clean` 为假 → 这条立刻红。
    """
    workspace = Workspace(root=tmp_path)
    result = assemble_package(_spec(), workspace=workspace)
    assert result.package_path.is_file()
    report = rollback_assembly_report(
        result.touched,
        tmp_dir=workspace.tmp_root,
        material_dir=result.material_dir,
        expected_files=result.pre_existing_files,
    )
    assert not report.problems, report.problems
    assert not report.leftover, report.leftover
    assert not report.missing, report.missing
    assert report.is_clean is True
    assert not result.package_path.exists(), "回滚后 package.json 必须回到「组包前不存在」"
    assert not list(result.material_dir.rglob("*.bin")), "回滚后 .bin 必须回到「组包前不存在」"
