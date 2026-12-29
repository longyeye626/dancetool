/**
 * **运动数据编辑的工具端接线**（纯逻辑单测 · 实施计划 **T24**）。
 *
 * ⚠️ **判据分型**：
 * · 「8 拍组 → 全局帧区间（半开 · 结束帧不少一帧）」= **公式型**；
 * · 「播放头落在哪一组 / 落在组外」= **许可型 / 降级型**；
 * · 「轨数据不在位 → 当场抛错」= **拒绝型**；
 * · 「工具端**必须**用共享层的计算（不许自己另写一份）」= **源码级守卫**。
 */
import { readFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

import { describe, expect, it } from 'vitest';

import {
  frameRangeOfGroup,
  groupAt,
  toBinary,
  trackValuesOf,
} from '../src/editor/motion-edit';

const HERE = dirname(fileURLToPath(import.meta.url));

/** 帧率（帧/秒）。 */
const FPS = 30;
/** 总帧数。 */
const FRAME_COUNT = 120;

describe('运动数据编辑 · 8 拍组 → 全局帧区间', () => {
  it('区间是**半开**的 `[start, end)`，结束帧**不少一帧**', () => {
    // ⚠️ `frameAt` 会夹到最后一帧 → 直接拿它当「开区间上界」会**少一帧**。
    const range = frameRangeOfGroup({ start: 2, end: 4 }, FPS, FRAME_COUNT);
    expect(range.start).toBe(60);
    expect(range.end).toBe(120);
  });

  it('第一组：起始帧 = 0，结束帧 = 该组的最后一帧 + 1', () => {
    const range = frameRangeOfGroup({ start: 0, end: 2 }, FPS, FRAME_COUNT);
    expect(range.start).toBe(0);
    expect(range.end).toBe(60);
  });

  it('末组的结束帧**不会超过总帧数**', () => {
    const range = frameRangeOfGroup({ start: 2, end: 4 }, FPS, 90);
    expect(range.end).toBe(90);
  });
});

describe('运动数据编辑 · 播放头落在哪一组', () => {
  const SPANS = [
    { start: 0, end: 2 },
    { start: 2, end: 4 },
  ];

  it('命中**包含播放头**的那一组', () => {
    expect(groupAt(SPANS, 0.5)).toEqual({ start: 0, end: 2 });
    expect(groupAt(SPANS, 2.5)).toEqual({ start: 2, end: 4 });
  });

  it('组边界上：落在**后一组**（半开区间 · 上界归下一组）', () => {
    expect(groupAt(SPANS, 2)).toEqual({ start: 2, end: 4 });
  });

  it('落在所有组之外 → **null**（不硬凑一组）', () => {
    expect(groupAt(SPANS, 9)).toBeNull();
    expect(groupAt([], 1)).toBeNull();
  });
});

describe('运动数据编辑 · 字节搬运', () => {
  it('轨数据不在位 → **当场抛错**（不返回空缓冲）', () => {
    const material = {
      motion: {},
    } as unknown as Parameters<typeof trackValuesOf>[0];
    const track = { data: 'motion/center.bin', memberId: 'center' } as unknown as Parameters<
      typeof trackValuesOf
    >[1];
    expect(() => trackValuesOf(material, track)).toThrow();
  });

  it('取出来的是轨数据的**副本**（运行时那块缓冲一个字节都不动）', () => {
    const buffer = new Float32Array([1, 2, 3]);
    const material = {
      motion: { 'motion/center.bin': buffer.buffer },
    } as unknown as Parameters<typeof trackValuesOf>[0];
    const track = { data: 'motion/center.bin', memberId: 'center' } as unknown as Parameters<
      typeof trackValuesOf
    >[1];
    const values = trackValuesOf(material, track);
    values[0] = 99;
    expect(buffer[0]).toBe(1);
  });

  it('转成字节后**逐字节相同**（float32 的位模式不变）', () => {
    const values = new Float32Array([0.5, -1.25, 3]);
    const bytes = toBinary(values);
    expect(bytes.byteLength).toBe(values.byteLength);
    const read = new Float32Array(bytes);
    expect(Array.from(read)).toEqual(Array.from(values));
  });
});

describe('运动数据编辑 · 工具端**必须**复用共享层的计算', () => {
  it('`use-motion-editor.ts` 从 `@material/material/tool` 导入原语（**不许自己另写一份**）', () => {
    const source = readFileSync(resolve(HERE, '../src/editor/use-motion-editor.ts'), 'utf8');
    expect(source).toContain("from '@material/material/tool'");
    for (const primitive of [
      'flipFacingInTrack',
      'overrideFacingPointInTrack',
      'setJointPositionInTrack',
      'setRootInTrack',
      'swapLeftRightInTrack',
      'FACING_SECTOR_ANGLES_RAD',
    ]) {
      expect(source).toContain(primitive);
    }
  });

  it('`use-motion-editor.ts` **不许**自己算帧号（帧号换算统一走共享层 `frameAt`）', () => {
    const source = readFileSync(resolve(HERE, '../src/editor/use-motion-editor.ts'), 'utf8');
    expect(source).not.toMatch(/Math\.floor\(\s*\w+\s*\*\s*\w+\s*\)/);
  });
});
