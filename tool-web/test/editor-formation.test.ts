/**
 * **俯视队形图的坐标口径**（纯逻辑单测 · 实施计划 **T22**）。
 *
 * ⚠️ **判据分型**：
 * · 「+X 在右 / +Z 在下 / 非镜像」= **公式型**（方向写错 → 8 点方位整体对调、**不报错**）
 *   → 这几条是**方向的红线**，必须钉死；
 * · 「越界夹取」= **降级型**（不让标记跑出画面）；
 * · 「保序」= **许可型**。
 */
import { describe, expect, it } from 'vitest';

import {
  collectFormationPoints,
  projectStageToFormation,
  STAGE_X_RANGE_M,
  STAGE_Z_RANGE_M,
} from '../src/editor/formation-model';

describe('俯视队形图的坐标口径', () => {
  it('舞台中心 → 画面中心', () => {
    const point = projectStageToFormation(0, 0);
    expect(point.px).toBeCloseTo(0.5, 6);
    expect(point.py).toBeCloseTo(0.5, 6);
  });

  it('+X（角色左手）→ 画面**右**侧（非镜像）', () => {
    expect(projectStageToFormation(1, 0).px).toBeGreaterThan(0.5);
    expect(projectStageToFormation(-1, 0).px).toBeLessThan(0.5);
  });

  it('+Z（舞台前方）→ 画面**下**方', () => {
    expect(projectStageToFormation(0, 1).py).toBeGreaterThan(0.5);
    expect(projectStageToFormation(0, -1).py).toBeLessThan(0.5);
  });

  it('舞台四角 → 四边（0 / 1）', () => {
    const left = projectStageToFormation(STAGE_X_RANGE_M.min, STAGE_Z_RANGE_M.min);
    const right = projectStageToFormation(STAGE_X_RANGE_M.max, STAGE_Z_RANGE_M.max);
    expect(left.px).toBeCloseTo(0, 6);
    expect(left.py).toBeCloseTo(0, 6);
    expect(right.px).toBeCloseTo(1, 6);
    expect(right.py).toBeCloseTo(1, 6);
  });

  it('越界 → 夹取到画面内（降级，不抛错）', () => {
    const outside = projectStageToFormation(99, -99);
    expect(outside.px).toBe(1);
    expect(outside.py).toBe(0);
  });

  it('成员列表 → 投影后**保序**', () => {
    const points = collectFormationPoints([
      { memberId: 'a', x: 1, z: 0 },
      { memberId: 'b', x: 0, z: 1 },
    ]);
    expect(points.map((point) => point.memberId)).toEqual(['a', 'b']);
    expect(points[0]?.projection.px).toBeGreaterThan(0.5);
    expect(points[1]?.projection.py).toBeGreaterThan(0.5);
  });
});
