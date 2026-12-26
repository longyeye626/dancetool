/**
 * `实施方案.md` §3.2「解析器的硬校验」① ~ ⑫ 的反例测试。
 *
 * ⚠️ **判据必须分型**（审计 S2）：把 `toThrow()` 套到**非拒绝型**约束上 = 写出与规格**相反**的用例。
 * · **拒绝型 8 条**（① ⑤ ⑥ ⑦ ⑧ ⑨ ⑩ ⑪）：各 1 个 `expect(() => parse(bad)).toThrow()`；
 * · **降级型 ②**：断言「**不抛** + 有 warning」（缺 `downbeats` 要**降级**，不是报错）；
 * · **许可型 ④**：断言「空 `tracks` **不抛**」（v1-empty 的 `tracks: []` 必须合法）；
 * · **警告型 ⑫**：断言「**不抛** + 有 warning」（downbeat 不在 `beats[]` 里 → warning 不是 error）；
 * · **公式型 ③**（duration 的单源推导式）：**无独立反例** —— 它的失败面由 ⑧ 覆盖
 *   （⚠️ ③ 旧口径的第 2 / 3 级**不可达**，**不要**为它们写用例）。
 *
 * ⚠️ 反例**就地改字段**（把 beats 倒序 / 把 member_id 改成不存在的 / 把 duration 改错 /
 * 把拍序号改越界 / 把 downbeats 改成不在 beats[] 里）→ **不新增任何 fixture 文件**（审计 R3 / S2）。
 */
import { describe, expect, it } from 'vitest';

import { HardCheckError, SchemaValidationError, parseMaterial } from '../src/core/index';
import { readMaterial } from '../src/core/model';
import type { EightCount, FacingOverride, Skeleton, V1 } from '../src/core/index';
import { makeBaseMotion, makeBasePackage } from './helpers/base-package';

/** 取基包里的第一个 8 拍组。 */
function firstGroup(pkg: V1): EightCount {
  const group = pkg.beats.eight_counts[0];
  if (group === undefined) throw new Error('基包缺少 eight_count');
  return group;
}

/** 取基包里的第一条朝向覆盖记录。 */
function firstOverride(pkg: V1): FacingOverride {
  const override = pkg.annotations?.facing_overrides?.[0];
  if (override === undefined) throw new Error('基包缺少 facing_override');
  return override;
}

/** 取基包里 full 轨的骨架。 */
function fullSkeletonOf(pkg: V1): Skeleton {
  const track = pkg.choreo.tracks[0];
  if (track === undefined || track.skeleton === undefined) {
    throw new Error('基包缺少 full 轨的 skeleton');
  }
  return track.skeleton;
}

describe('硬校验 ① · joint_parents 父子关系合法（parent 在 joint_names 里且下标小于自身）', () => {
  it('父关节下标不小于自身 → 报错', () => {
    const pkg = makeBasePackage();
    // spine 的父改成 head（head 下标 4 > spine 下标 1）→ 成环层级。
    fullSkeletonOf(pkg).joint_parents.spine = 'head';

    expect(() => parseMaterial(pkg, makeBaseMotion())).toThrow(HardCheckError);
    expect(() => parseMaterial(pkg, makeBaseMotion())).toThrow(/①/);
  });
});

describe('硬校验 ② · downbeats 缺失时**降级**（不报错，记 warning）', () => {
  it('缺 downbeats → 不抛 + 有 warning，且按「beats[] 下标 % 4 == 0」推定强拍', () => {
    const pkg = makeBasePackage();
    const { downbeats: _omitted, ...beatsWithoutDownbeats } = pkg.beats;
    const degraded = { ...pkg, beats: beatsWithoutDownbeats };

    const material = parseMaterial(degraded, makeBaseMotion());

    expect(material.warnings.some((warning) => warning.code === 'downbeats_degraded')).toBe(true);
    // beats[] = [0, 0.5, 1, 1.5, 2, 2.5, 3, 3.5] → 下标 0 / 4 → 拍时间 0 / 2。
    expect(material.beats.downbeats).toEqual([0, 2]);
  });

  it('downbeats **形状不对**（不是数组）→ 交给 schema 拒收（降级只覆盖「字段缺失」，审计 X2 裁决 A）', () => {
    const pkg = makeBasePackage();
    const malformed = { ...pkg, beats: { ...pkg.beats, downbeats: 5 } };

    expect(() => parseMaterial(malformed, makeBaseMotion())).toThrow(SchemaValidationError);
  });

  it('downbeats **空数组**（`[]`）→ 不降级，交给 schema 拒收（「缺」≠「空」，解析器不得比 schema 更宽容）', () => {
    const pkg = makeBasePackage();
    const empty = { ...pkg, beats: { ...pkg.beats, downbeats: [] } };

    // schema 的 minItems: 1 判它非法 → 必须抛 SchemaValidationError（不是降级放行）。
    expect(() => parseMaterial(empty, makeBaseMotion())).toThrow(SchemaValidationError);
  });
});

describe('硬校验 ③ · duration 的单源推导式（frame_count ÷ fps）', () => {
  it('duration 由 frame_count ÷ fps 推出（无独立反例：失败面由 ⑧ 覆盖）', () => {
    const pkg = makeBasePackage();
    const material = parseMaterial(pkg, makeBaseMotion());
    expect(material.duration).toBe(pkg.choreo.frame_count / pkg.choreo.fps);
  });
});

describe('硬校验 ④ · choreo.tracks 允许为空数组（许可型）', () => {
  it('tracks: []（0 成员 / 0 帧）→ 不抛', () => {
    const pkg = makeBasePackage();
    pkg.choreo.tracks = [];
    pkg.choreo.members = [];
    // 0 成员的素材不该有指向成员的覆盖记录（否则会撞上 ⑪ —— 那条约束是**另一条**）。
    delete pkg.annotations;

    expect(() => parseMaterial(pkg, makeBaseMotion())).not.toThrow();
  });
});

describe('硬校验 ⑤ · beats[] 必须**严格**升序（审计 X5 裁决 A：重复拍时间也算非升序）', () => {
  it('拍时间倒序 → 报错', () => {
    const pkg = makeBasePackage();
    pkg.beats.beats.reverse();

    expect(() => parseMaterial(pkg, makeBaseMotion())).toThrow(HardCheckError);
    expect(() => parseMaterial(pkg, makeBaseMotion())).toThrow(/⑤/);
  });

  it('重复拍时间（非严格升序）→ 报错（否则两个拍序号映射到同一时间 → 8 拍组可能零长度）', () => {
    const pkg = makeBasePackage();
    // [0, 0.5, 0.5, 1.5, …]：下标 1 与 2 时间相同。
    pkg.beats.beats = [0, 0.5, 0.5, 1.5, 2, 2.5, 3, 3.5];

    expect(() => parseMaterial(pkg, makeBaseMotion())).toThrow(HardCheckError);
    expect(() => parseMaterial(pkg, makeBaseMotion())).toThrow(/⑤/);
  });
});

describe('硬校验 ⑥ · eight_counts 的 beat_end ≥ beat_start', () => {
  it('beat_end < beat_start → 报错', () => {
    const pkg = makeBasePackage();
    const group = firstGroup(pkg);
    group.beat_start = 3;
    group.beat_end = 1;

    expect(() => parseMaterial(pkg, makeBaseMotion())).toThrow(HardCheckError);
    expect(() => parseMaterial(pkg, makeBaseMotion())).toThrow(/⑥/);
  });
});

describe('硬校验 ⑦ · facing_overrides 的 start < end（**零长度不合法**）', () => {
  it('start > end → 报错', () => {
    const pkg = makeBasePackage();
    const override = firstOverride(pkg);
    override.start = 5;
    override.end = 1;

    expect(() => parseMaterial(pkg, makeBaseMotion())).toThrow(HardCheckError);
    expect(() => parseMaterial(pkg, makeBaseMotion())).toThrow(/⑦/);
  });

  it('start == end（**零长度**）→ 报错（审计 AF8：读侧与**写入侧**口径对称）', () => {
    const pkg = makeBasePackage();
    const override = firstOverride(pkg);
    override.start = 1;
    override.end = 1;

    // 导入路径（ajv + 硬校验）
    expect(() => parseMaterial(pkg, makeBaseMotion())).toThrow(HardCheckError);
    expect(() => parseMaterial(pkg, makeBaseMotion())).toThrow(/⑦/);
    // 读包路径（无 ajv）—— **同一条判据**（`runHardChecks` 两侧共用）
    expect(() => readMaterial(pkg, makeBaseMotion())).toThrow(HardCheckError);
    expect(() => readMaterial(pkg, makeBaseMotion())).toThrow(/⑦/);
  });
});

describe('硬校验 ⑧ · choreo.duration（若存在）必须 = frame_count ÷ fps（容差 ≤ 1 帧）', () => {
  it('duration 与推导值不符 → 报错', () => {
    const pkg = makeBasePackage();
    pkg.choreo.duration = 999;

    expect(() => parseMaterial(pkg, makeBaseMotion())).toThrow(HardCheckError);
    expect(() => parseMaterial(pkg, makeBaseMotion())).toThrow(/⑧/);
  });
});

describe('硬校验 ⑨ · members[] 的 member_id 必须对应某条轨', () => {
  it('孤立成员（没有任何轨与之对应）→ 报错', () => {
    const pkg = makeBasePackage();
    const members = pkg.choreo.members;
    if (members === undefined) throw new Error('基包缺少 members');
    members.push({ member_id: 'ghost' });

    expect(() => parseMaterial(pkg, makeBaseMotion())).toThrow(HardCheckError);
    expect(() => parseMaterial(pkg, makeBaseMotion())).toThrow(/⑨/);
  });
});

describe('硬校验 ⑩ · eight_counts 的拍序号必须落在 beats[] 的下标范围内', () => {
  it('拍序号越界 → 报错（数据损坏，不是「素材风格问题」）', () => {
    const pkg = makeBasePackage();
    firstGroup(pkg).beat_end = 99;

    expect(() => parseMaterial(pkg, makeBaseMotion())).toThrow(HardCheckError);
    expect(() => parseMaterial(pkg, makeBaseMotion())).toThrow(/⑩/);
  });
});

describe('硬校验 ⑪ · facing_overrides 的 member_id 必须对应某条轨', () => {
  it('覆盖记录指向不存在的成员 → 报错', () => {
    const pkg = makeBasePackage();
    firstOverride(pkg).member_id = 'ghost';

    expect(() => parseMaterial(pkg, makeBaseMotion())).toThrow(HardCheckError);
    expect(() => parseMaterial(pkg, makeBaseMotion())).toThrow(/⑪/);
  });
});

describe('硬校验 ⑫ · downbeats 的每一项应当是 beats[] 中的一项（警告型）', () => {
  it('downbeat 不在 beats[] 里 → 不抛 + 有 warning', () => {
    const pkg = makeBasePackage();
    pkg.beats.downbeats = [999];

    const material = parseMaterial(pkg, makeBaseMotion());

    expect(material.warnings.some((warning) => warning.code === 'downbeat_not_in_beats')).toBe(true);
  });
});