/**
 * **宿主时钟**的单测（纯函数那一半）。
 *
 * ⚠️ **不许读 `performance.now()` / `Date.now()`** → 时钟只来自 rAF 的时间戳。
 */
import { describe, expect, it } from 'vitest';

import { computeDeltaSeconds } from '../src/player/host-clock';

describe('computeDeltaSeconds', () => {
  it('首帧 → 0（没有「上一帧」，不许猜）', () => {
    expect(computeDeltaSeconds(null, 1000)).toBe(0);
  });

  it('正常间隔 → 秒', () => {
    expect(computeDeltaSeconds(1000, 1500)).toBeCloseTo(0.5, 10);
  });

  it('时钟回拨 → 0（不许让时间轴倒着跑）', () => {
    expect(computeDeltaSeconds(1500, 1000)).toBe(0);
  });

  it('非有限 → 0', () => {
    expect(computeDeltaSeconds(1000, Number.NaN)).toBe(0);
  });
});
