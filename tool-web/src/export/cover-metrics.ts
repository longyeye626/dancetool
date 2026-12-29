/**
 * **封面帧的指标**（从运行时素材包算）—— **纯函数**。
 *
 * ⚠️ **两个量的口径**（写死 · 与 `cover.ts` 的挑选口径**同一份**）：
 * · `footLift` = **双脚离地高度**（米）= 两个脚的最低点里**较高的那个**；
 * · `consistency` = **关节自洽性**（0~1）= 该帧**全部关节置信度**的平均。
 *
 * ⚠️ **挑选口径只有一份**（`cover.ts` 的 `selectCoverFrame`）
 * → 这里**只负责算指标**，判定在那边 → 不会分叉成两份。
 */
import type { Material } from '@material/material/core/model';

import { selectCoverFrame, type CoverCandidate } from './cover';

/**
 * **逐帧算封面指标**（**主成员** = 第一条 full 轨）。
 *
 * ⚠️ **没有 full 轨** → **一个指标都没有**（调用方据此取兜底帧 · 不猜）。
 *
 * @param material 运行时素材包
 * @returns 逐帧指标
 */
export function buildCoverCandidates(material: Material): CoverCandidate[] {
  const track = material.choreo.tracks.find((item) => item.kind === 'full');
  if (track === undefined || track.kind !== 'full') return [];
  const names = track.skeleton.joint_names;
  const candidates: CoverCandidate[] = [];
  for (let frame = 0; frame < track.frameCount; frame += 1) {
    const globalFrame = track.startIndex + frame;
    let left = Number.POSITIVE_INFINITY;
    let right = Number.POSITIVE_INFINITY;
    let confidenceSum = 0;
    for (let joint = 0; joint < track.jointCount; joint += 1) {
      const position = track.getPosition(globalFrame, joint);
      confidenceSum += track.getConfidence(globalFrame, joint);
      const jointName = names[joint];
      if (jointName === 'l_ankle' || jointName === 'l_toe') {
        left = Math.min(left, position.y);
      } else if (jointName === 'r_ankle' || jointName === 'r_toe') {
        right = Math.min(right, position.y);
      }
    }
    const leftLift = Number.isFinite(left) ? left : 0;
    const rightLift = Number.isFinite(right) ? right : 0;
    candidates.push({
      frame: globalFrame,
      footLift: Math.max(leftLift, rightLift),
      consistency: confidenceSum / track.jointCount,
    });
  }
  return candidates;
}

/**
 * **挑封面帧**（**纯函数** · 判定口径见 `cover.ts`）。
 *
 * @param candidates 逐帧指标
 * @param pointPart point part 区间（**没有就传 `null`**）
 * @param fps 帧率
 * @returns 帧号（**没有候选时为 `null`**）
 */
export function pickCoverFrame(
  candidates: readonly CoverCandidate[],
  pointPart: { readonly start: number; readonly end: number } | null,
  fps: number,
): number | null {
  return selectCoverFrame(candidates, pointPart, fps);
}