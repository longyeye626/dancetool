/**
 * **镜像守门 ② 的判据单测**（第五十三轮 **AZ7 · P3**）。
 *
 * **为什么要有这一条**（审计原文）：此前 `judgeOverlay` 这个**纯函数**
 * **一条 TS 单测都没有** → 「**判据分不开**」那条分支（`decisive === false`）
 * **没有反例钉住** → 有人把它废掉（改成恒真）**门禁照样绿**。
 * → 现在这条用例**直接把那个分支钉住**。
 *
 * ⚠️ **判据分型**：本文件里
 * · 「对称的一对 → `decisive === false`」= **拒绝型**（反例：把 `decisive` 改成恒真 → 变红）；
 * · 「不对称的一对 → `decisive === true`」与「翻转的一对 → `mirrored === true`」= **正控制**
 *   （防止上面那条**恒真放行**）。
 *
 * ⚠️ **阈值**：真值住在 `scripts/gate-thresholds.mjs`（**唯一出处**）→ 这里**读同一份**，
 * **不抄一份**（抄一份 = 两处漂移）。
 */
import { describe, expect, it } from 'vitest';

import { VISUAL_THRESHOLDS } from '../../scripts/gate-thresholds.mjs';
import {
  judgeOverlay,
  profileFromImage,
  type OverlayThresholds,
} from '../scripts/visual/overlay.ts';
import { flipHorizontal, type Image } from '../scripts/visual/pixels.ts';

/** 判据的阈值（= 门禁 ⑫ 真用的那一份）。 */
const THRESHOLDS: OverlayThresholds = {
  mirrorMargin: VISUAL_THRESHOLDS.mirrorReal.mirrorMargin,
  minGap: VISUAL_THRESHOLDS.mirrorReal.minGap,
  lumaThreshold: VISUAL_THRESHOLDS.mirrorReal.lumaThreshold,
  profileLength: VISUAL_THRESHOLDS.mirrorReal.profileLength,
};

/**
 * 造一张**竖条**画面。
 *
 * @param width 宽
 * @param height 高
 * @param bars 竖条（`[左边界, 右边界, 亮度]`）
 * @returns 画面
 */
function bars(width: number, height: number, bars: readonly (readonly [number, number, number])[]): Image {
  const data = Buffer.alloc(width * height * 4);
  for (const [left, right, luma] of bars) {
    for (let y = 8; y < height - 8; y += 1) {
      for (let x = left; x < right; x += 1) {
        const index = (y * width + x) * 4;
        data[index] = luma;
        data[index + 1] = luma;
        data[index + 2] = luma;
        data[index + 3] = 255;
      }
    }
  }
  return { width, height, data };
}

describe('镜像守门 ② 的判据（overlay.ts）', () => {
  it('左右对称的一对 → 判据分不开（decisive === false）', () => {
    // 一条**居中**的竖条 → 左右**完全对称** → 翻转前后**一模一样** → 两条相关分**相等**。
    const symmetric = bars(64, 64, [[30, 34, 220]]);
    const verdict = judgeOverlay(
      profileFromImage(symmetric, THRESHOLDS.lumaThreshold),
      [symmetric],
      THRESHOLDS,
    );
    expect(Math.abs(verdict.gap)).toBeLessThan(THRESHOLDS.minGap);
    expect(verdict.decisive).toBe(false);
    expect(verdict.mirrored).toBe(false);
  });

  it('左右不对称的一对 → 判据分得开（decisive === true）', () => {
    // 正控制：不对称 → 判据**有牙**（上面的用例不是恒真放行）。
    const source = bars(64, 64, [
      [6, 16, 220],
      [44, 50, 90],
    ]);
    const render = bars(64, 64, [
      [8, 18, 220],
      [46, 52, 90],
    ]);
    const verdict = judgeOverlay(
      profileFromImage(source, THRESHOLDS.lumaThreshold),
      [render],
      THRESHOLDS,
    );
    expect(verdict.decisive).toBe(true);
    expect(verdict.mirrored).toBe(false);
  });

  it('渲染画面被水平翻转 → 判成镜像（mirrored === true）', () => {
    // 正控制：判据**真的**能判出镜像（不是恒判「不镜像」）。
    const source = bars(64, 64, [
      [6, 16, 220],
      [44, 50, 90],
    ]);
    const render = bars(64, 64, [
      [8, 18, 220],
      [46, 52, 90],
    ]);
    const verdict = judgeOverlay(
      profileFromImage(source, THRESHOLDS.lumaThreshold),
      [flipHorizontal(render)],
      THRESHOLDS,
    );
    expect(verdict.mirrored).toBe(true);
  });
});
