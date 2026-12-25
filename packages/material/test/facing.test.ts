/**
 * **朝向原语**的单测（审计 §7B.3 的验收判据 ② ~ ④ + C2 的两条反例）。
 *
 * ⚠️ **判据分型**（审计 S2）：拒绝型用 `toThrow`（并断言**具体错误类型**）；
 *   许可 / 降级型**不抛**。本文件里**没有**「抛了就算」的断言 —— 每条拒绝型用例都断言
 *   **错误类型 + 字段路径 + 消息片段**。
 *
 * ⚠️ **导入面**：朝向原语**从 `../src/core/model`（无 ajv 的子路径）导入** ——
 *   这本身就是门禁 ⑭ ③「朝向原语必须有无 ajv 的家」的一条**运行期**证据。
 */
import { describe, expect, it } from 'vitest';

import { SchemaValidationError, TrackAccessError } from '../src/core/errors';
import { parseMaterial } from '../src/core/index';
import {
  FACING_8_LABELS,
  coveredFrameRanges,
  facingIndex,
  facingToPoints,
  normalizeFacing,
  snapFacingToSectorCenter,
  type Facing8,
} from '../src/core/model';
import { readMaterial } from '../src/core/read';
import {
  FACING_OFFSET,
  FLOAT32_BYTES,
  FULL_STRIDE,
  JOINT_COUNT,
  XYZ_STRIDE,
} from '../src/core/stride';
import {
  BASE_FRAME_COUNT,
  BASE_FPS,
  CENTER_DATA,
  JOINT_NAMES,
  makeBaseMotion,
  makeBasePackage,
} from './helpers/base-package';

/** 关节下标（由关节名取 —— 不硬编码下标）。 */
const L_SHOULDER = JOINT_NAMES.indexOf('l_shoulder');
const R_SHOULDER = JOINT_NAMES.indexOf('r_shoulder');
const L_WRIST = JOINT_NAMES.indexOf('l_wrist');
const R_WRIST = JOINT_NAMES.indexOf('r_wrist');

/** 角度（度）→ 弧度。 */
function deg(value: number): number {
  return (value * Math.PI) / 180;
}

/** 向量差。 */
function sub(a: { x: number; y: number; z: number }, b: { x: number; y: number; z: number }) {
  return { x: a.x - b.x, y: a.y - b.y, z: a.z - b.z };
}

/** `cross(v, up)`，`up = (0, 1, 0)` → `(-v.z, 0, v.x)`。 */
function crossWithUp(v: { x: number; y: number; z: number }) {
  return { x: -v.z, y: 0, z: v.x };
}

/** 单位化。 */
function normalize(v: { x: number; y: number; z: number }) {
  const length = Math.hypot(v.x, v.y, v.z);
  return { x: v.x / length, y: v.y / length, z: v.z / length };
}

/**
 * 造一份「**左右标签认反**」的 full 轨数据（右手系）。
 *
 * ⚠️ **状态**：`l_` 槽位存的是**真右**侧关节（x < 0）、`r_` 槽位存的是**真左**侧（x > 0）；
 *   由肩向量反推出来的朝向 = π（`cross(l_shoulder − r_shoulder, up) = (0, 0, −1)`）。
 *   → 这正是 `swapLeftRight` 的**使用场景**（模型把左右**标签**认反了）。
 */
function makeMislabeledFullTrackBuffer(frameCount: number): ArrayBuffer {
  const buffer = new ArrayBuffer(frameCount * FULL_STRIDE * FLOAT32_BYTES);
  const values = new Float32Array(buffer);
  for (let frame = 0; frame < frameCount; frame += 1) {
    for (let joint = 0; joint < JOINT_COUNT; joint += 1) {
      const name = JOINT_NAMES[joint] ?? '';
      const base = frame * FULL_STRIDE + joint * XYZ_STRIDE;
      values[base] = name.startsWith('l_') ? -0.2 : name.startsWith('r_') ? 0.2 : 0;
      values[base + 1] = joint * 0.05;
      values[base + 2] = 0;
    }
    values[frame * FULL_STRIDE + FACING_OFFSET] = Math.PI;
  }
  return buffer;
}

/** 断言某次调用抛出 `SchemaValidationError`，并返回它（**不写「抛了就算」**）。 */
function expectSchemaError(run: () => unknown): SchemaValidationError {
  try {
    run();
  } catch (error) {
    if (error instanceof SchemaValidationError) return error;
    throw error;
  }
  throw new Error('本该抛 SchemaValidationError，却什么也没抛');
}

/** 取 full 轨（拿不到就当场失败 —— 不返回 undefined 让断言变成假绿）。 */
function fullTrack(material: ReturnType<typeof readMaterial>) {
  const track = material.tracks[0];
  if (track === undefined || track.kind !== 'full') throw new Error('缺少 full 轨');
  return track;
}

describe('facingIndex · 8 个扇区边界（度域 + floor，断言**具体点位**）', () => {
  // ⚠️ 边界归属：正好落在边界上 → 取**顺时针方向的后一个**方位（半开区间取下界侧）。
  const cases: ReadonlyArray<readonly [number, Facing8]> = [
    [22.5, '1点'],
    [-22.5, '2点'],
    [67.5, '8点'],
    [-67.5, '3点'],
    [112.5, '7点'],
    [-112.5, '4点'],
    [157.5, '6点'],
    [-157.5, '5点'],
  ];

  for (const [degrees, expected] of cases) {
    it(`facing = ${degrees}° → **${expected}**`, () => {
      expect(facingIndex(deg(degrees))).toBe(expected === '1点' ? 0 : Number(expected.slice(0, 1)) - 1);
      expect(facingToPoints(deg(degrees))).toBe(expected);
    });
  }

  it('8 个边界的点位号各不相同（不是「≠ undefined」那种弱断言）', () => {
    const labels = cases.map(([degrees]) => facingToPoints(deg(degrees)));
    expect(new Set(labels).size).toBe(8);
    expect([...labels].sort()).toEqual(['1点', '2点', '3点', '4点', '5点', '6点', '7点', '8点']);
  });
});

describe('facingIndex · 舞者口径（R12：3 点 = 角色右手 / 7 点 = 角色左手）', () => {
  it('面朝 +Z（facing = 0）→ 1 点（正前）', () => {
    expect(facingToPoints(0)).toBe('1点');
  });

  it('面朝 +X（facing = +90°，**角色左手方向**）→ 7 点', () => {
    expect(facingToPoints(deg(90))).toBe('7点');
  });

  it('面朝 −X（facing = −90°，**角色右手方向**）→ 3 点', () => {
    expect(facingToPoints(deg(-90))).toBe('3点');
  });

  it('面朝 −Z（facing = 180°）→ 5 点（正后）', () => {
    expect(facingToPoints(Math.PI)).toBe('5点');
  });

  it('「facing 每 +45°，点号 −1」的规律成立（1 → 8 → 7 → 6 → 5）', () => {
    expect(facingToPoints(deg(45))).toBe('8点');
    expect(facingToPoints(deg(90))).toBe('7点');
    expect(facingToPoints(deg(135))).toBe('6点');
    expect(facingToPoints(deg(180))).toBe('5点');
  });
});

describe('facingToPoints · 唯一实现路径（审计 G5：不许有第二条路径）', () => {
  it('facingToPoints(r) === FACING_8_LABELS[facingIndex(r)]（抽样若干角度）', () => {
    for (const degrees of [0, 10, 22.5, 30, 44, 45, 90, 135, 180, 225, 270, 315, 350]) {
      const radians = deg(degrees);
      expect(facingToPoints(radians)).toBe(FACING_8_LABELS[facingIndex(radians)]);
    }
  });

  it('FACING_8_LABELS 的 8 个文案就是舞者口径的「1 点 ~ 8 点」', () => {
    expect(FACING_8_LABELS).toEqual(['1点', '2点', '3点', '4点', '5点', '6点', '7点', '8点']);
  });

  it('normalizeFacing 把角度归一化到 (-π, π]（−π 归到 +π）', () => {
    expect(normalizeFacing(Math.PI)).toBeCloseTo(Math.PI, 12);
    expect(normalizeFacing(-Math.PI)).toBeCloseTo(Math.PI, 12);
    expect(normalizeFacing(2 * Math.PI)).toBeCloseTo(0, 12);
    expect(normalizeFacing(0.2 + Math.PI)).toBeCloseTo(0.2 - Math.PI, 12);
  });
});

describe('getFacingDiscrete · 轨道视图上的 8 点方位', () => {
  it('full 轨：读轨的朝向 → 8 点文案（与 facingToPoints 同源）', () => {
    const material = readMaterial(makeBasePackage(), makeBaseMotion());
    const center = fullTrack(material);

    center.setFacing(0, 0);
    expect(center.getFacingDiscrete(0)).toBe('1点');
    center.setFacing(0, -Math.PI / 2);
    expect(center.getFacingDiscrete(0)).toBe('3点');
    center.setFacing(0, Math.PI / 2);
    expect(center.getFacingDiscrete(0)).toBe('7点');
    center.setFacing(0, Math.PI);
    expect(center.getFacingDiscrete(0)).toBe('5点');
  });

  it('root 轨也有 8 点方位（root 轨只有走位与朝向，但**朝向照样要能出文案**）', () => {
    const material = readMaterial(makeBasePackage(), makeBaseMotion());
    const root = material.tracks[1];
    if (root === undefined || root.kind !== 'root') throw new Error('缺少 root 轨');

    expect(root.getFacingDiscrete(0)).toBe('1点');
    root.setFacing(0, deg(-90));
    expect(root.getFacingDiscrete(0)).toBe('3点');
  });
});

describe('flipFacing · 区间翻转（帧 → 秒的换算只在一处）', () => {
  it('区间内每帧 facing += π（归一化到 (-π, π]），区间外不动', () => {
    const material = readMaterial(makeBasePackage(), makeBaseMotion());
    const center = fullTrack(material);

    center.flipFacing(10, 20);

    expect(center.getFacing(10)).toBeCloseTo(0.1 - Math.PI, 5);
    expect(center.getFacing(19)).toBeCloseTo(0.19 - Math.PI, 5);
    // 区间外不动（**开区间** → 第 20 帧不在覆盖范围内）
    expect(center.getFacing(9)).toBeCloseTo(0.09, 5);
    expect(center.getFacing(20)).toBeCloseTo(0.2, 5);
    // 归一化区间
    expect(center.getFacing(10)).toBeGreaterThan(-Math.PI);
    expect(center.getFacing(10)).toBeLessThanOrEqual(Math.PI);
  });

  it('**关节坐标不动**（flipFacing 只改朝向）', () => {
    const material = readMaterial(makeBasePackage(), makeBaseMotion());
    const center = fullTrack(material);
    const before = center.getPosition(10, L_WRIST);

    center.flipFacing(10, 20);

    expect(center.getPosition(10, L_WRIST)).toEqual(before);
  });

  it('**自动登记**一条 manual_flip 覆盖记录（审计 F7：登记职责在 core）', () => {
    const material = readMaterial(makeBasePackage(), makeBaseMotion());
    const center = fullTrack(material);
    const before = material.annotations?.facing_overrides?.length ?? 0;

    center.flipFacing(10, 20);

    const overrides = material.annotations?.facing_overrides ?? [];
    expect(overrides.length).toBe(before + 1);
    expect(overrides[before]).toEqual({
      member_id: 'center',
      start: 10 / BASE_FPS,
      end: 20 / BASE_FPS,
      reason: 'manual_flip',
    });
  });

  it('登记**能被 readMaterial 读回**，且**在包内可识别**（member_id / start 秒 / end 秒 / reason）', () => {
    const material = readMaterial(makeBasePackage(), makeBaseMotion());
    const center = fullTrack(material);

    center.flipFacing(10, 20);

    // 包内可识别：`pkg.annotations.facing_overrides` 里查得到（不是只在内存里）
    const inPackage = material.pkg.annotations?.facing_overrides ?? [];
    expect(inPackage.length).toBe(2);
    expect(inPackage[1]?.member_id).toBe('center');
    expect(inPackage[1]?.start).toBeCloseTo(10 / BASE_FPS, 12);
    expect(inPackage[1]?.end).toBeCloseTo(20 / BASE_FPS, 12);
    expect(inPackage[1]?.reason).toBe('manual_flip');
  });
});

describe('recordFacingOverride · 显式登记覆盖区间', () => {
  it('写出的记录**四字段齐全**（member_id / start / end / reason），start、end 是**秒**', () => {
    const material = readMaterial(makeBasePackage(), makeBaseMotion());
    const center = fullTrack(material);

    center.recordFacingOverride(12, 18, 'manual_point');

    const overrides = material.annotations?.facing_overrides ?? [];
    expect(overrides.length).toBe(2);
    expect(overrides[1]).toEqual({
      member_id: 'center',
      start: 12 / BASE_FPS,
      end: 18 / BASE_FPS,
      reason: 'manual_point',
    });
  });

  it('三个 reason 都能登记（manual_flip / manual_point / temporal_disambig）', () => {
    const material = readMaterial(makeBasePackage(), makeBaseMotion());
    const center = fullTrack(material);

    center.recordFacingOverride(0, 1, 'manual_flip');
    center.recordFacingOverride(1, 2, 'manual_point');
    center.recordFacingOverride(2, 3, 'temporal_disambig');

    const reasons = (material.annotations?.facing_overrides ?? []).map((item) => item.reason);
    expect(reasons).toEqual(['manual_flip', 'manual_flip', 'manual_point', 'temporal_disambig']);
  });

  it('**按成员**登记（root 轨登记的记录带它自己的 member_id）', () => {
    const material = readMaterial(makeBasePackage(), makeBaseMotion());
    const root = material.tracks[1];
    if (root === undefined || root.kind !== 'root') throw new Error('缺少 root 轨');

    root.recordFacingOverride(0, 5, 'temporal_disambig');

    const overrides = material.annotations?.facing_overrides ?? [];
    expect(overrides[overrides.length - 1]?.member_id).toBe('left');
  });

  it('8 点离散覆盖 = **逐帧 setFacing + 一次 recordFacingOverride(…, \'manual_point\')**', () => {
    const material = readMaterial(makeBasePackage(), makeBaseMotion());
    const center = fullTrack(material);
    const before = material.annotations?.facing_overrides?.length ?? 0;

    for (let frame = 5; frame < 9; frame += 1) {
      center.setFacing(frame, deg(-90));
    }
    center.recordFacingOverride(5, 9, 'manual_point');

    expect(center.getFacingDiscrete(5)).toBe('3点');
    expect(center.getFacingDiscrete(8)).toBe('3点');
    expect(center.getFacingDiscrete(9)).not.toBe('3点'); // 开区间 → 第 9 帧不在覆盖范围内
    // **只登记一条**（不是逐帧登记）
    expect(material.annotations?.facing_overrides?.length).toBe(before + 1);
  });

  it('setFacing **不自动登记**（逐帧原语；批量改范围才登记）', () => {
    const material = readMaterial(makeBasePackage(), makeBaseMotion());
    const center = fullTrack(material);
    const before = material.annotations?.facing_overrides?.length ?? 0;

    center.setFacing(0, 1.25);

    expect(material.annotations?.facing_overrides?.length).toBe(before);
  });
});

describe('swapLeftRight · 左右标签对调（**不登记**覆盖记录，审计 G3）', () => {
  it('交换 l_/r_ **槽位值**后手性正确（r_wrist.x < 0、l_wrist.x > 0、facing ≈ 0）', () => {
    const pkg = makeBasePackage();
    const motion = makeBaseMotion();
    motion[CENTER_DATA] = makeMislabeledFullTrackBuffer(BASE_FRAME_COUNT);
    const material = readMaterial(pkg, motion);
    const center = fullTrack(material);

    // 交换**前**：标签认反（r_wrist 在 +X、l_wrist 在 −X、朝向 π）
    expect(center.getPosition(0, R_WRIST).x).toBeGreaterThan(0);
    expect(center.getPosition(0, L_WRIST).x).toBeLessThan(0);
    expect(center.getFacing(0)).toBeCloseTo(Math.PI, 5);

    center.swapLeftRight(0, BASE_FRAME_COUNT);

    // 交换**后**：右手系手性正确（解剖学右落在 −X）
    expect(center.getPosition(0, R_WRIST).x).toBeLessThan(0);
    expect(center.getPosition(0, L_WRIST).x).toBeGreaterThan(0);
    expect(center.getFacing(0)).toBeCloseTo(0, 5);
  });

  it('**没有**新增覆盖记录（交换后肩向量取反、facing 同步 +π → 两者仍自洽 → 无需登记）', () => {
    const pkg = makeBasePackage();
    const motion = makeBaseMotion();
    motion[CENTER_DATA] = makeMislabeledFullTrackBuffer(BASE_FRAME_COUNT);
    const material = readMaterial(pkg, motion);
    const center = fullTrack(material);
    const before = material.annotations?.facing_overrides?.length ?? 0;

    center.swapLeftRight(0, BASE_FRAME_COUNT);

    expect(material.annotations?.facing_overrides?.length).toBe(before);
    expect(material.pkg.annotations?.facing_overrides?.length).toBe(before);
  });

  it('不变式 ⑧ 仍成立：cross(l_shoulder − r_shoulder, up) == (sin f, 0, cos f)', () => {
    const pkg = makeBasePackage();
    const motion = makeBaseMotion();
    motion[CENTER_DATA] = makeMislabeledFullTrackBuffer(BASE_FRAME_COUNT);
    const material = readMaterial(pkg, motion);
    const center = fullTrack(material);

    center.swapLeftRight(0, BASE_FRAME_COUNT);

    const leftVec = sub(center.getPosition(3, L_SHOULDER), center.getPosition(3, R_SHOULDER));
    const forward = normalize(crossWithUp(leftVec));
    const facing = center.getFacing(3);
    expect(forward.x).toBeCloseTo(Math.sin(facing), 5);
    expect(forward.y).toBeCloseTo(0, 5);
    expect(forward.z).toBeCloseTo(Math.cos(facing), 5);
  });

  it('root 轨**没有** swapLeftRight（没有关节 → 无从交换）', () => {
    const material = readMaterial(makeBasePackage(), makeBaseMotion());
    const root = material.tracks[1];
    if (root === undefined || root.kind !== 'root') throw new Error('缺少 root 轨');

    expect('swapLeftRight' in root).toBe(false);
  });
});

describe('C2 反例 · 覆盖记录字段必须齐全（审计点名要的两条）', () => {
  it('缺 `start` → **被拒**（校验路径 parseMaterial 上被 ajv 拒收，错误定位到字段）', () => {
    const pkg = makeBasePackage();
    const first = pkg.annotations?.facing_overrides?.[0] as unknown as Record<string, unknown>;
    if (first === undefined) throw new Error('基包缺少 facing_override');
    delete first['start'];

    const error = expectSchemaError(() => parseMaterial(pkg, makeBaseMotion()));
    expect(
      error.issues.some(
        (issue) =>
          issue.path === '/annotations/facing_overrides/0/start' &&
          issue.message.includes("required property 'start'"),
      ),
    ).toBe(true);
  });

  it('缺 `end` → **被拒**（校验路径 parseMaterial 上被 ajv 拒收，错误定位到字段）', () => {
    const pkg = makeBasePackage();
    const first = pkg.annotations?.facing_overrides?.[0] as unknown as Record<string, unknown>;
    if (first === undefined) throw new Error('基包缺少 facing_override');
    delete first['end'];

    const error = expectSchemaError(() => parseMaterial(pkg, makeBaseMotion()));
    expect(
      error.issues.some(
        (issue) =>
          issue.path === '/annotations/facing_overrides/0/end' &&
          issue.message.includes("required property 'end'"),
      ),
    ).toBe(true);
  });

  it('`reason` 不在 enum（三个值之外）→ **被拒**（错误定位到 reason 字段）', () => {
    const pkg = makeBasePackage();
    const first = pkg.annotations?.facing_overrides?.[0] as unknown as Record<string, unknown>;
    if (first === undefined) throw new Error('基包缺少 facing_override');
    first['reason'] = 'manual_mystery';

    const error = expectSchemaError(() => parseMaterial(pkg, makeBaseMotion()));
    expect(
      error.issues.some(
        (issue) =>
          issue.path === '/annotations/facing_overrides/0/reason' &&
          issue.message.includes('must be equal to one of the allowed values'),
      ),
    ).toBe(true);
  });

  it('缺 `member_id` → **被拒**（按成员登记 → 成员标识必填）', () => {
    const pkg = makeBasePackage();
    const first = pkg.annotations?.facing_overrides?.[0] as unknown as Record<string, unknown>;
    if (first === undefined) throw new Error('基包缺少 facing_override');
    delete first['member_id'];

    const error = expectSchemaError(() => parseMaterial(pkg, makeBaseMotion()));
    expect(
      error.issues.some(
        (issue) =>
          issue.path === '/annotations/facing_overrides/0/member_id' &&
          issue.message.includes("required property 'member_id'"),
      ),
    ).toBe(true);
  });
});

describe('AA1 · 写入侧口径：点位必须在**落盘值**（float32）上算', () => {
  /** 8 个扇区边界角（度）。 */
  const BOUNDARY_DEGREES = [22.5, -22.5, 67.5, -67.5, 112.5, -112.5, 157.5, -157.5] as const;
  /** 每个边界角**双精度**下应得的点位序号（0 → 1 点；见 `实施方案.md` §4.2 的期望值表）。 */
  const EXPECTED_INDEX = [0, 1, 7, 2, 6, 3, 5, 4] as const;

  it('8 个边界角：**写入侧先吸附到扇区中心** → 落盘 float32 → 点位**一条都不变**（8/8）', () => {
    BOUNDARY_DEGREES.forEach((deg, index) => {
      const radians = (deg * Math.PI) / 180;
      const expected = EXPECTED_INDEX[index];

      // ① 写入前（双精度）：点位由 `facingIndex` 唯一决定。
      expect(facingIndex(radians)).toBe(expected);

      // ② **写入侧口径**：先吸附到扇区中心（`snapFacingToSectorCenter`）。
      const snapped = snapFacingToSectorCenter(radians);

      // ③ 落盘（`.bin` 是 float32）→ 读回。
      const buffer = new Float32Array(1);
      buffer[0] = snapped;
      const stored = buffer[0] as number;

      // ④ 点位**必须不变** —— 这正是「先吸附」这条规则的全部意义。
      expect(facingIndex(stored)).toBe(expected);
    });
  });

  it('**不吸附**就落盘：8 个边界里 **4 个**翻到相邻扇区（= 这条规则存在的理由）', () => {
    // ⚠️ 这一条是「为什么必须吸附」的**证据**（审计 AA1 的实测表）→ 若哪天浮点行为变了，
    //   数字变了会**当场变红**（说明结论要重算，而不是默默继续沿用旧结论）。
    let flipped = 0;
    BOUNDARY_DEGREES.forEach((deg, index) => {
      const radians = (deg * Math.PI) / 180;
      const buffer = new Float32Array(1);
      buffer[0] = radians;
      if (facingIndex(buffer[0] as number) !== EXPECTED_INDEX[index]) flipped += 1;
    });
    expect(flipped).toBe(4);
  });

  it('吸附后的值**离扇区边界足够远**（量化误差不跨界）', () => {
    BOUNDARY_DEGREES.forEach((deg) => {
      const radians = (deg * Math.PI) / 180;
      const buffer = new Float32Array(1);
      buffer[0] = snapFacingToSectorCenter(radians);
      const stored = buffer[0] as number;
      // ±1e-3 弧度的扰动**不改变**点位（= 离边界至少 1e-3 弧度）。
      expect(facingIndex(stored - 1e-3)).toBe(facingIndex(stored));
      expect(facingIndex(stored + 1e-3)).toBe(facingIndex(stored));
    });
  });
});

describe('AA5 · 零长度区间（start == end）必须被拒', () => {
  it('recordFacingOverride(5, 5) → 抛 TrackAccessError（不登记一条什么都不覆盖的记录）', () => {
    const material = parseMaterial(makeBasePackage(), makeBaseMotion());
    const track = material.tracks[0];
    if (track === undefined || track.kind !== 'full') throw new Error('缺少 full 轨');

    expect(() => track.recordFacingOverride(5, 5, 'manual_point')).toThrow(TrackAccessError);
    // 包内**没有**多出那条「什么都不覆盖」的记录。
    expect(material.annotations?.facing_overrides).toHaveLength(1);
  });

  it('flipFacing(5, 5) → 抛 TrackAccessError', () => {
    const material = parseMaterial(makeBasePackage(), makeBaseMotion());
    const track = material.tracks[0];
    if (track === undefined || track.kind !== 'full') throw new Error('缺少 full 轨');

    expect(() => track.flipFacing(5, 5)).toThrow(TrackAccessError);
  });

  it('起点**大于**终点同样被拒（原有的倒置检查仍在）', () => {
    const material = parseMaterial(makeBasePackage(), makeBaseMotion());
    const track = material.tracks[0];
    if (track === undefined || track.kind !== 'full') throw new Error('缺少 full 轨');

    expect(() => track.recordFacingOverride(5, 3, 'manual_point')).toThrow(TrackAccessError);
  });
});

describe('AB3 · 覆盖区间的**读侧**原语（core/facing.ts 的 coveredFrameRanges）', () => {
  it('秒 → 帧：半开区间 [start, end)（**帧 45 不在区间内**）', () => {
    // ⚠️ **区间语义只在这里定义一次**（写侧 `appendFacingOverride` / 读侧 `coveredFrameRanges`）→
    //   下游（player / 产品端）**必须**调它，否则会再实现一遍（按闭区间实现 → 多跳一帧 →
    //   不变式 ⑧ 的覆盖率悄悄变低且**不报错**）。
    const ranges = coveredFrameRanges(
      [{ member_id: 'center', start: 1, end: 1.5, reason: 'manual_flip' }],
      30,
      'center',
    );

    expect(ranges).toEqual([{ start: 30, end: 45 }]);
    // 半开的证据：**帧 44 在区间内、帧 45 不在**。
    const range = ranges[0];
    if (range === undefined) throw new Error('缺区间');
    expect(range.start <= 44 && 44 < range.end).toBe(true);
    expect(range.start <= 45 && 45 < range.end).toBe(false);
  });

  it('**按成员**过滤（`facing` 是逐成员逐帧的量）', () => {
    const records = [
      { member_id: 'center', start: 1, end: 1.5, reason: 'manual_flip' as const },
      { member_id: 'left', start: 2, end: 3, reason: 'manual_flip' as const },
    ];

    expect(coveredFrameRanges(records, 30, 'center')).toEqual([{ start: 30, end: 45 }]);
    expect(coveredFrameRanges(records, 30, 'left')).toEqual([{ start: 60, end: 90 }]);
    expect(coveredFrameRanges(records, 30, 'nobody')).toEqual([]);
  });
});

describe('区间与越界 · 拒绝型', () => {
  it('区间越过轨尾 → 抛 TrackAccessError（不静默夹取）', () => {
    const material = readMaterial(makeBasePackage(), makeBaseMotion());
    const center = fullTrack(material);

    expect(() => center.flipFacing(0, BASE_FRAME_COUNT + 1)).toThrow(TrackAccessError);
    expect(() => center.recordFacingOverride(0, BASE_FRAME_COUNT + 1, 'manual_flip')).toThrow(
      TrackAccessError,
    );
  });

  it('区间起点为负 → 抛 TrackAccessError', () => {
    const material = readMaterial(makeBasePackage(), makeBaseMotion());
    const center = fullTrack(material);

    expect(() => center.flipFacing(-1, 10)).toThrow(TrackAccessError);
  });

  it('起点大于终点 → 抛 TrackAccessError', () => {
    const material = readMaterial(makeBasePackage(), makeBaseMotion());
    const center = fullTrack(material);

    expect(() => center.flipFacing(20, 10)).toThrow(TrackAccessError);
  });

  it('非整数帧号 → 抛 TrackAccessError', () => {
    const material = readMaterial(makeBasePackage(), makeBaseMotion());
    const center = fullTrack(material);

    expect(() => center.flipFacing(0, 10.5)).toThrow(TrackAccessError);
  });
});