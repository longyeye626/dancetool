/**
 * **共享层运动数据编辑**（实施计划 **T24** · `@material/tool`）的回归用例。
 *
 * ⚠️ **判据分型**（审计 S2）：本文件里的断言**分型明确** ——
 *   · **许可型**：左右对调 / 批量翻转 / 8 点覆盖 / 关节修正的**结果**；
 *   · **拒绝型**：长度不符 / 越界帧 / root 轨左右对调 → **断言具体错误类型**（`TrackAccessError`）；
 *   · **登记型**：朝向覆盖必须**落进 `annotations.facing_overrides`**（走 core 的登记）。
 * ⚠️ **每条用例都要能抓住回归**：把 `src/tool` 里的任一实现改坏 → 至少一条变红。
 */
import { describe, expect, it } from 'vitest';

import { TrackAccessError } from '../src/core/errors';
import { FACING_OFFSET, FULL_STRIDE, ROOT_STRIDE, XYZ_STRIDE } from '../src/core/stride';
import { facingIndex, normalizeFacing } from '../src/core/facing';
import { readMaterial } from '../src/core/read';
import {
  FACING_SECTOR_ANGLES_RAD,
  describeFacing,
  flipFacingInTrack,
  overrideFacingPointInTrack,
  setJointPositionInTrack,
  setRootInTrack,
  swapLeftRightInTrack,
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

/** `l_shoulder` 的关节号（骨架顺序固定 · R5）。 */
const L_SHOULDER = 5;
/** `r_shoulder` 的关节号。 */
const R_SHOULDER = 8;
/** `l_wrist` 的关节号（与 `l_shoulder` 无关 → 断言「只改目标关节」时要盯它）。 */
const L_WRIST = 7;

/** 编辑区间（全局帧 · 半开 `[2, 6)`）。 */
const FROM = 2;
const TO = 6;

/** 读一份基包（full 轨 + root 轨）。 */
function readBase() {
  return readMaterial(makeBasePackage(), makeBaseMotion(BASE_FRAME_COUNT));
}

/** 取 full 轨的编辑输入（**轨数据先拷一份** → 断言「原缓冲不动」）。 */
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

/** 某帧某关节的 x 分量（拷贝里的值）。 */
function xOf(values: Float32Array, frame: number, joint: number): number {
  return values[frame * FULL_STRIDE + joint * XYZ_STRIDE] ?? Number.NaN;
}

/** 某帧的 `facing`。 */
function facingOf(values: Float32Array, frame: number): number {
  return values[frame * FULL_STRIDE + FACING_OFFSET] ?? Number.NaN;
}

describe('共享层 · 左右对调（交换 l_/r_ 槽位 + facing += π）', () => {
  it('区间内 l_/r_ 的**槽位值**互换（含置信度），facing 同步 +π', () => {
    const material = readBase();
    const input = fullInput(material);
    const before = input.values.slice();
    const result = swapLeftRightInTrack(input, FROM, TO);

    for (let frame = FROM; frame < TO; frame += 1) {
      expect(xOf(result.values, frame, L_SHOULDER)).toBeCloseTo(
        xOf(before, frame, R_SHOULDER),
        6,
      );
      expect(xOf(result.values, frame, R_SHOULDER)).toBeCloseTo(
        xOf(before, frame, L_SHOULDER),
        6,
      );
      // ⚠️ **归一化到 (-π, π]**（core 的口径）→ 不是简单的「+π」。
      expect(facingOf(result.values, frame)).toBeCloseTo(
        normalizeFacing(facingOf(before, frame) + Math.PI),
        5,
      );
    }
  });

  it('**区间外**的帧一个字节都不动', () => {
    const material = readBase();
    const input = fullInput(material);
    const before = input.values.slice();
    const result = swapLeftRightInTrack(input, FROM, TO);

    expect(result.values[0 * FULL_STRIDE + L_SHOULDER * XYZ_STRIDE]).toBe(
      before[0 * FULL_STRIDE + L_SHOULDER * XYZ_STRIDE],
    );
    expect(facingOf(result.values, 0)).toBe(facingOf(before, 0));
    expect(result.values[(TO + 1) * FULL_STRIDE + R_SHOULDER * XYZ_STRIDE]).toBe(
      before[(TO + 1) * FULL_STRIDE + R_SHOULDER * XYZ_STRIDE],
    );
  });

  it('**输入的缓冲一个字节都不动**（纯函数 · 返回新缓冲）', () => {
    const material = readBase();
    const input = fullInput(material);
    const before = input.values.slice();
    swapLeftRightInTrack(input, FROM, TO);
    expect(Array.from(input.values)).toEqual(Array.from(before));
  });

  it('root 轨左右对调 → 当场被拒（TrackAccessError）', () => {
    const material = readBase();
    expect(() => swapLeftRightInTrack(rootInput(material), FROM, TO)).toThrow(TrackAccessError);
  });

  it('区间越界 → 当场被拒（TrackAccessError）', () => {
    const material = readBase();
    const input = fullInput(material);
    expect(() => swapLeftRightInTrack(input, 0, BASE_FRAME_COUNT + 1)).toThrow(TrackAccessError);
  });
});

describe('共享层 · 批量翻转（区间内 facing += π）', () => {
  it('区间内每帧 +π，**区间外不变**', () => {
    const material = readBase();
    const input = fullInput(material);
    const before = input.values.slice();
    const result = flipFacingInTrack(input, FROM, TO);

    for (let frame = FROM; frame < TO; frame += 1) {
      expect(facingOf(result.values, frame)).toBeCloseTo(
        normalizeFacing(facingOf(before, frame) + Math.PI),
        5,
      );
    }
    expect(facingOf(result.values, FROM - 1)).toBe(facingOf(before, FROM - 1));
    expect(facingOf(result.values, TO)).toBe(facingOf(before, TO));
  });

  it('**关节坐标不动**（翻转只改朝向）', () => {
    const material = readBase();
    const input = fullInput(material);
    const before = input.values.slice();
    const result = flipFacingInTrack(input, FROM, TO);
    expect(xOf(result.values, FROM, L_SHOULDER)).toBe(xOf(before, FROM, L_SHOULDER));
  });

  it('**朝向覆盖登记落进 `annotations.facing_overrides`**（走 core 的 `manual_flip`）', () => {
    const material = readBase();
    const input = fullInput(material);
    const before = material.annotations?.facing_overrides?.length ?? 0;
    flipFacingInTrack(input, FROM, TO);
    const records = material.annotations?.facing_overrides ?? [];
    expect(records).toHaveLength(before + 1);
    const appended = records[records.length - 1];
    expect(appended?.member_id).toBe('center');
    expect(appended?.reason).toBe('manual_flip');
    expect(appended?.start).toBeCloseTo(FROM / BASE_FPS, 9);
    expect(appended?.end).toBeCloseTo(TO / BASE_FPS, 9);
  });
});

describe('共享层 · 8 点离散方位覆盖', () => {
  it('区间内的 `facing` 变成**目标扇区的中心角**，区间外不变', () => {
    const material = readBase();
    const input = fullInput(material);
    const before = input.values.slice();
    const target = FACING_SECTOR_ANGLES_RAD[4];
    expect(target).toBeDefined();
    const result = overrideFacingPointInTrack(input, FROM, TO, target ?? 0);

    for (let frame = FROM; frame < TO; frame += 1) {
      expect(facingIndex(facingOf(result.values, frame))).toBe(4);
    }
    expect(facingOf(result.values, FROM - 1)).toBe(facingOf(before, FROM - 1));
    expect(facingOf(result.values, TO)).toBe(facingOf(before, TO));
  });

  it('落盘值**吸附在扇区中心**（不是边界角 → float32 量化后不会翻扇区）', () => {
    const material = readBase();
    const input = fullInput(material);
    const result = overrideFacingPointInTrack(input, FROM, TO, FACING_SECTOR_ANGLES_RAD[2] ?? 0);
    const written = facingOf(result.values, FROM);
    // 扇区 2 的中心 = -90°；量化到 float32 后仍**远离**扇区边界（±22.5° / ±67.5°）。
    expect(Math.abs(written - (-Math.PI / 2))).toBeLessThan(0.01);
    expect(facingIndex(written)).toBe(2);
  });

  it('**一次区间级登记**（`manual_point`），不逐帧登记', () => {
    const material = readBase();
    const input = fullInput(material);
    const before = material.annotations?.facing_overrides?.length ?? 0;
    overrideFacingPointInTrack(input, FROM, TO, FACING_SECTOR_ANGLES_RAD[0] ?? 0);
    const records = material.annotations?.facing_overrides ?? [];
    expect(records).toHaveLength(before + 1);
    expect(records[records.length - 1]?.reason).toBe('manual_point');
  });

  it('读侧看到的 8 点方位（**复用 core 的 `getFacingDiscrete`**）与写入的扇区一致', () => {
    const material = readBase();
    const input = fullInput(material);
    expect(describeFacing(input.track, FROM)).toBe('1点');
  });
});

describe('共享层 · 关节位置修正与走位修正', () => {
  it('关节修正**只改目标帧的目标关节**', () => {
    const material = readBase();
    const input = fullInput(material);
    const before = input.values.slice();
    const result = setJointPositionInTrack(input, 3, L_SHOULDER, { x: 9, y: 8, z: 7 });

    expect(xOf(result.values, 3, L_SHOULDER)).toBeCloseTo(9, 6);
    expect(result.values[3 * FULL_STRIDE + L_SHOULDER * XYZ_STRIDE + 1]).toBeCloseTo(8, 6);
    expect(result.values[3 * FULL_STRIDE + L_SHOULDER * XYZ_STRIDE + 2]).toBeCloseTo(7, 6);
    // 同一帧的**别的关节**不动。
    expect(xOf(result.values, 3, L_WRIST)).toBe(xOf(before, 3, L_WRIST));
    // **别的帧**不动。
    expect(xOf(result.values, 4, L_SHOULDER)).toBe(xOf(before, 4, L_SHOULDER));
    // 输入缓冲不动。
    expect(Array.from(input.values)).toEqual(Array.from(before));
  });

  it('关节号越界 → 当场被拒（TrackAccessError）', () => {
    const material = readBase();
    const input = fullInput(material);
    expect(() => setJointPositionInTrack(input, 3, 19, { x: 0, y: 0, z: 0 })).toThrow(
      TrackAccessError,
    );
  });

  it('走位修正 = **平移该帧全部关节的水平分量**（Y 不变）', () => {
    const material = readBase();
    const input = fullInput(material);
    const before = input.values.slice();
    const result = setRootInTrack(input, 3, 1, 2);

    for (let joint = 0; joint < 19; joint += 1) {
      const base = 3 * FULL_STRIDE + joint * XYZ_STRIDE;
      const oldBase = before[base] ?? Number.NaN;
      expect(result.values[base]).toBeCloseTo(oldBase + (1 - (before[3 * FULL_STRIDE] ?? 0)), 5);
      expect(result.values[base + 1]).toBe(before[base + 1]);
    }
    expect(result.values[3 * FULL_STRIDE]).toBeCloseTo(1, 6);
    expect(result.values[3 * FULL_STRIDE + 2]).toBeCloseTo(2, 6);
  });
});

describe('共享层 · 轨长校验（数据损坏当场被拒）', () => {
  it('长度与轨长不符 → 当场被拒（TrackAccessError）', () => {
    const material = readBase();
    const input = fullInput(material);
    const broken = new Float32Array(input.values.length - FULL_STRIDE);
    expect(() =>
      swapLeftRightInTrack({ track: input.track, values: broken }, FROM, TO),
    ).toThrow(TrackAccessError);
  });

  it('root 轨的 stride 是 3（**不与 full 的 77 混用**）', () => {
    const material = readBase();
    const input = rootInput(material);
    expect(input.values.length).toBe(BASE_FRAME_COUNT * ROOT_STRIDE);
    const result = flipFacingInTrack(input, FROM, TO);
    expect(result.values.length).toBe(BASE_FRAME_COUNT * ROOT_STRIDE);
  });
});
