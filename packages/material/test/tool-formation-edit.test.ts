/**
 * **队形编辑**（实施计划 **T25** · `@material/tool`）的回归用例。
 *
 * ⚠️ **判据分型**：
 *   · 「8 点整数档」= **公式型**（落成扇区中心 → 落盘 float32 后**不翻面**）；
 *   · 「关键点折线」= **公式型**（中间**线性插值**，不是曲线）；
 *   · 「拖拽只改该改的」= **许可型**（走位平移**全部关节**、Y 不变）；
 *   · 「登记落进 `annotations.facing_overrides`」= **登记型**（走 core 的登记口）。
 */
import { describe, expect, it } from 'vitest';

import { facingIndex, normalizeFacing } from '../src/core/facing';
import { FACING_OFFSET, FULL_STRIDE, ROOT_STRIDE, XYZ_STRIDE } from '../src/core/stride';
import { readMaterial } from '../src/core/read';
import {
  applyFormationFacingEdit,
  applyFormationRootEdit,
  buildFormationRootTrack,
  formationFacingPointAngle,
  formationFacingPointIndex,
  formationFramesFromKeyPoints,
  recordFormationFacingOverride,
  upsertFormationKeyPoint,
  type MotionEditInput,
} from '../src/tool/index';
import {
  BASE_FRAME_COUNT,
  BASE_FPS,
  CENTER_DATA,
  LEFT_DATA,
  makeBaseMotion,
  makeBasePackage,
} from './helpers/base-package';

/** 读一份基包（full 轨 + root 轨）。 */
function readBase() {
  return readMaterial(makeBasePackage(), makeBaseMotion(BASE_FRAME_COUNT));
}

/** 取 full 轨的编辑输入。 */
function fullInput(material: ReturnType<typeof readMaterial>): MotionEditInput {
  const track = material.tracks[0];
  if (track === undefined || track.kind !== 'full') throw new Error('缺少 full 轨');
  const buffer = material.motion[CENTER_DATA];
  if (buffer === undefined) throw new Error('缺少 full 轨的运动数据');
  return { track, values: new Float32Array(buffer) };
}

/** 取 root 轨的编辑输入。 */
function rootInput(material: ReturnType<typeof readMaterial>): MotionEditInput {
  const track = material.tracks[1];
  if (track === undefined || track.kind !== 'root') throw new Error('缺少 root 轨');
  const buffer = material.motion[LEFT_DATA];
  if (buffer === undefined) throw new Error('缺少 root 轨的运动数据');
  return { track, values: new Float32Array(buffer) };
}

/** 某帧某关节的 x 分量。 */
function xOf(values: Float32Array, frame: number, joint: number): number {
  return values[frame * FULL_STRIDE + joint * XYZ_STRIDE] ?? Number.NaN;
}

/** 某帧某关节的 y 分量。 */
function yOf(values: Float32Array, frame: number, joint: number): number {
  return values[frame * FULL_STRIDE + joint * XYZ_STRIDE + 1] ?? Number.NaN;
}

/** 某帧的 `facing`。 */
function facingOf(values: Float32Array, frame: number): number {
  return values[frame * FULL_STRIDE + FACING_OFFSET] ?? Number.NaN;
}

describe('共享层 · 队形编辑 · 8 点整数档', () => {
  it('方位序号来自 **core 的 `facingIndex`**（不许手抄表）', () => {
    expect(formationFacingPointIndex(0)).toBe(0);
    expect(formationFacingPointIndex(-Math.PI / 2)).toBe(2);
    expect(formationFacingPointIndex(Math.PI)).toBe(4);
    expect(formationFacingPointIndex(Math.PI / 2)).toBe(6);
  });

  it('每个档位 → **扇区中心角**（落盘 float32 后不翻面）', () => {
    for (let index = 0; index < 8; index += 1) {
      const angle = formationFacingPointAngle(index);
      expect(facingIndex(angle)).toBe(index);
    }
    expect(formationFacingPointAngle(0)).toBeCloseTo(0, 6);
    expect(normalizeFacing(formationFacingPointAngle(2))).toBeCloseTo(-Math.PI / 2, 6);
    expect(normalizeFacing(formationFacingPointAngle(6))).toBeCloseTo(Math.PI / 2, 6);
  });

  it('拖朝向箭头 → 区间内每帧都落成**同一个 8 点整数档**', () => {
    const material = readBase();
    const input = fullInput(material);
    const result = applyFormationFacingEdit(input, 2, 6, 2);
    const expected = formationFacingPointAngle(2);
    for (let frame = 2; frame < 6; frame += 1) {
      expect(facingOf(result.values, frame)).toBeCloseTo(expected, 6);
      expect(facingIndex(facingOf(result.values, frame))).toBe(2);
    }
    // 区间外不动。
    expect(facingOf(result.values, 1)).toBe(facingOf(input.values, 1));
  });

  it('朝向覆盖**登记落进 `annotations.facing_overrides`**（走 core 的登记口）', () => {
    const material = readBase();
    const before = material.annotations?.facing_overrides?.length ?? 0;
    const input = fullInput(material);
    applyFormationFacingEdit(input, 2, 6, 2);
    const records = material.annotations?.facing_overrides ?? [];
    expect(records.length).toBe(before + 1);
    expect(records[records.length - 1]?.reason).toBe('manual_point');
  });
});

describe('共享层 · 队形编辑 · 关键点折线', () => {
  it('同一时刻的关键点 → **替换**（不追加）', () => {
    const points = upsertFormationKeyPoint([], { time: 1, x: 0, z: 0, facing: 0 });
    const next = upsertFormationKeyPoint(points, { time: 1, x: 2, z: 3, facing: 0 });
    expect(next).toHaveLength(1);
    expect(next[0]?.x).toBe(2);
    expect(next[0]?.z).toBe(3);
  });

  it('关键点按**时间升序**排列', () => {
    const points = upsertFormationKeyPoint(
      upsertFormationKeyPoint([], { time: 5, x: 0, z: 0, facing: 0 }),
      { time: 1, x: 0, z: 0, facing: 0 },
    );
    expect(points.map((point) => point.time)).toEqual([1, 5]);
  });

  it('关键点之间 → **线性插值**（折线，不是曲线）', () => {
    const frames = formationFramesFromKeyPoints(
      [
        { time: 0, x: 0, z: 0, facing: 0 },
        { time: 2, x: 2, z: 4, facing: 0 },
      ],
      0,
      3 * BASE_FPS,
      BASE_FPS,
    );
    expect(frames).toHaveLength(3 * BASE_FPS);
    // 第 1 帧 = 一半（BASE_FPS = 30 → 1 帧 = 1/30 秒，不是 1 秒）。
    const half = frames.find((frame) => frame.frame === BASE_FPS);
    expect(half?.x).toBeCloseTo(1, 6);
    expect(half?.z).toBeCloseTo(2, 6);
  });

  it('走位轨可以直接喂给 `drawFormation`（**一份模型**）', () => {
    const track = buildFormationRootTrack('m1', [{ time: 0, x: 1, z: 2, facing: 0 }]);
    expect(track.memberId).toBe('m1');
    expect(track.points).toHaveLength(1);
  });
});

describe('共享层 · 队形编辑 · 拖位置点', () => {
  it('full 轨：`hips` 落到新位置，**全部关节同步平移**，Y 不变', () => {
    const material = readBase();
    const input = fullInput(material);
    const before = xOf(input.values, 3, 0);
    const beforeY = yOf(input.values, 3, 0);
    const beforeWrist = xOf(input.values, 3, 7);
    const result = applyFormationRootEdit(input, 3, 5, -2);
    expect(xOf(result.values, 3, 0)).toBeCloseTo(5, 6);
    expect(yOf(result.values, 3, 0)).toBeCloseTo(beforeY, 6);
    expect(xOf(result.values, 3, 7) - beforeWrist).toBeCloseTo(5 - before, 6);
  });

  it('root 轨：直接写 (x, z)', () => {
    const material = readBase();
    const input = rootInput(material);
    const result = applyFormationRootEdit(input, 3, 1.5, -0.5);
    const base = 3 * ROOT_STRIDE;
    expect(result.values[base]).toBeCloseTo(1.5, 6);
    expect(result.values[base + 1]).toBeCloseTo(-0.5, 6);
  });

  it('原缓冲**一个字节都不动**', () => {
    const material = readBase();
    const input = fullInput(material);
    const snapshot = new Float32Array(input.values);
    applyFormationRootEdit(input, 3, 5, -2);
    expect(Array.from(input.values)).toEqual(Array.from(snapshot));
  });
});


describe('共享层 · 队形朝向的登记（审计 BX1）', () => {
  it('登记**落进 `annotations.facing_overrides`**（走 core 的登记口）', () => {
    const material = readBase();
    const track = material.tracks[0];
    if (track === undefined) throw new Error('缺少轨');
    const before = material.annotations?.facing_overrides?.length ?? 0;
    recordFormationFacingOverride(track, [2, 3, 4]);
    const records = material.annotations?.facing_overrides ?? [];
    expect(records.length).toBe(before + 1);
    expect(records[records.length - 1]?.reason).toBe('manual_point');
  });

  it('登记区间 = **实际写入的那些帧**（**不外扩** → 不变式 ⑧ 不会假绿）', () => {
    const material = readBase();
    const track = material.tracks[0];
    if (track === undefined) throw new Error('缺少轨');
    recordFormationFacingOverride(track, [2, 3, 4]);
    const records = material.annotations?.facing_overrides ?? [];
    const record = records[records.length - 1];
    expect(record?.start).toBeCloseTo(2 / BASE_FPS, 6);
    expect(record?.end).toBeCloseTo(5 / BASE_FPS, 6);
  });

  it('**不连续的帧** → 分段登记（连续段各一条，不合成一大条）', () => {
    const material = readBase();
    const track = material.tracks[0];
    if (track === undefined) throw new Error('缺少轨');
    const before = material.annotations?.facing_overrides?.length ?? 0;
    recordFormationFacingOverride(track, [2, 3, 10, 11]);
    const records = material.annotations?.facing_overrides ?? [];
    expect(records.length).toBe(before + 2);
  });

  it('一个帧都没写 → **不登记**（不许凭空多一条）', () => {
    const material = readBase();
    const track = material.tracks[0];
    if (track === undefined) throw new Error('缺少轨');
    const before = material.annotations?.facing_overrides?.length ?? 0;
    recordFormationFacingOverride(track, []);
    expect((material.annotations?.facing_overrides ?? []).length).toBe(before);
  });
});
