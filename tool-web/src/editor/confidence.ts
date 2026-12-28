/**
 * **低置信度区间**的收集（实施计划 **T22** · 时间轴）。
 *
 * ⚠️ **判据**：逐帧取该轨 **全部关节的平均置信度**；低于阈值即算「低置信度帧」；
 *   **连续**的低置信度帧合并成一段（**全局帧号**；结束帧是**开**区间）。
 *   → 取平均而不是取最小：某一个手指置信度低**不代表**整帧不可信
 *   （取最小 → 满屏都是低置信度 → 这条标记**没有信息量**）。
 * ⚠️ **阈值来自共享层**（`DEFAULT_CONFIDENCE_THRESHOLD`）→ **前端不许自带一个**
 *   （自带 = 两处阈值 → 同一个素材在两处显示不同 → **不报错**）。
 */
import type { LowConfidenceSpan } from './timeline-model';

/**
 * **能读置信度的轨**（**结构化口径**）。
 *
 * ⚠️ **为什么不用 `TrackView` 全类型**：那样单测就得**造一个完整的轨对象**
 *   → 造出来的东西大半是假的 → 测试会**顺着假实现**变绿。
 *   → 这里只写「本函数真正用到的那几个成员」→ 单测只需给这几个 ✓
 *   （`FullTrackView` **结构上满足**它 → 生产代码不用改一行）。
 */
export interface ConfidenceTrack {
  /** 成员 id。 */
  readonly memberId: string;
  /** 该轨在全局帧序列中的起始帧。 */
  readonly startIndex: number;
  /** 轨长（帧）。 */
  readonly frameCount: number;
  /** 关节数（full 轨 = 19）。 */
  readonly jointCount: number;
  /**
   * 读某关节的置信度（0 ~ 1）。
   *
   * @param frame 全局帧号
   * @param joint 关节下标
   * @returns 置信度
   */
  getConfidence(frame: number, joint: number): number;
}

/**
 * 收集**低置信度区间**（逐成员）。
 *
 * @param tracks **full 轨**（root 轨没有关节置信度 → 调用方**先滤掉**）
 * @param threshold 置信度阈值（**共享层那一份**）
 * @returns 低置信度区间（按成员、按起始帧排序）
 */
export function collectLowConfidenceSpans(
  tracks: readonly ConfidenceTrack[],
  threshold: number,
): readonly LowConfidenceSpan[] {
  const spans: LowConfidenceSpan[] = [];
  for (const track of tracks) {
    const jointCount = track.jointCount;
    let openStart: number | null = null;
    for (let frame = track.startIndex; frame < track.startIndex + track.frameCount; frame += 1) {
      let sum = 0;
      for (let joint = 0; joint < jointCount; joint += 1) {
        sum += track.getConfidence(frame, joint);
      }
      const mean = jointCount > 0 ? sum / jointCount : 1;
      if (mean < threshold) {
        if (openStart === null) openStart = frame;
        continue;
      }
      if (openStart !== null) {
        spans.push({ memberId: track.memberId, startFrame: openStart, endFrame: frame });
        openStart = null;
      }
    }
    if (openStart !== null) {
      spans.push({
        memberId: track.memberId,
        startFrame: openStart,
        endFrame: track.startIndex + track.frameCount,
      });
    }
  }
  return spans;
}
