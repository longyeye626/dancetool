/**
 * **宿主时钟的帧间时长**（纯逻辑单测 · 实施计划 **T22**）。
 *
 * ⚠️ **判据分型**：
 * · 「首帧时长为 0」= **许可型**（没有上一帧 → 不许猜一个值把时间轴推歪）；
 * · 「回拨 / 非有限 → 0」= **拒绝型**（反例：让时间轴倒着跑 → 变红）。
 *
 * ⚠️ **为什么只测纯函数**：本仓**没有 jsdom**、**不新增依赖** → 宿主时钟那一半
 *   （`requestAnimationFrame`）**没法**在单测里跑 → **可测的那一半必须抽成纯函数**。
 */
import { describe, expect, it } from 'vitest';

import { computeDeltaSeconds } from '../src/editor/clock';

describe('宿主时钟的帧间时长', () => {
  it('第一帧没有上一帧 → 时长为 0', () => {
    expect(computeDeltaSeconds(null, 1234)).toBe(0);
  });

  it('正常两帧 → 时长 = 时间戳差 ÷ 1000（秒）', () => {
    expect(computeDeltaSeconds(1000, 1016)).toBeCloseTo(0.016, 6);
    expect(computeDeltaSeconds(0, 500)).toBeCloseTo(0.5, 6);
  });

  it('时钟回拨 → 时长为 0（不许让时间轴倒着跑）', () => {
    expect(computeDeltaSeconds(1000, 900)).toBe(0);
  });

  it('时间戳相同 → 时长为 0', () => {
    expect(computeDeltaSeconds(1000, 1000)).toBe(0);
  });

  it('非有限时间戳 → 时长为 0', () => {
    expect(computeDeltaSeconds(1000, Number.NaN)).toBe(0);
    expect(computeDeltaSeconds(Number.POSITIVE_INFINITY, 1000)).toBe(0);
  });
});
