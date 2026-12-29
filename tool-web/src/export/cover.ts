/**
 * **封面帧的挑选**（实施计划 **§11.4**）—— **纯函数**。
 *
 * ⚠️ **规格（逐字）**：「从 point part 区间里自动挑一帧（取区间中点附近、
 *   **双脚离地高度最小 + 关节自洽性最高**的一帧）；**找不到 point part** 时
 *   取**全曲自洽性最高**的一帧。」
 *
 * ⚠️ **为什么抽成纯函数**：封面**必须**可单测（本仓**没有**浏览器 MCP）
 * → 挑选口径（哪一帧胜出）与「怎么量」分开 → 这里只管**挑选**。
 *
 * ⚠️ **两个量的口径**（**写死** → 不许各处各量各的）：
 * · `footLift` = **双脚离地高度**（米）= 两个脚的最低点里**较高的那个**
 *   （= 双脚**都**离开地面时的高度；一只脚还踩着地 → 这个值就是它的高度）
 *   → **越小越好**（踩在地上 = 0）；
 * · `consistency` = **关节自洽性**（0~1）= 该帧**全部关节置信度**的平均
 *   → **越大越好**（姿态最完整）。
 */

/** 一帧的**封面指标**。 */
export interface CoverCandidate {
  /** 帧号（全局帧号）。 */
  readonly frame: number;
  /** **双脚离地高度**（米 · 越小越好）。 */
  readonly footLift: number;
  /** **关节自洽性**（0~1 · 越大越好）。 */
  readonly consistency: number;
}

/** **point part** 区间（**秒** · 半开区间 `[start, end)`）。 */
export interface PointPartInterval {
  /** 起始（秒）。 */
  readonly start: number;
  /** 结束（秒 · **开**）。 */
  readonly end: number;
}

/**
 * **中点附近的窗口**（秒）—— 区间中点**附近**的范围。
 *
 * ⚠️ **为什么要有窗口**：point part 可能很长（整段副歌）→ 「区间中点附近」
 * 才是规格说的范围 → 整段都参与比较 = 挑到段首段尾去。
 */
export const COVER_MIDPOINT_WINDOW_SECONDS = 1.0;

/**
 * **挑封面帧**（**纯函数**）。
 *
 * ⚠️ **判定顺序（写死）**：
 * 1. 有 point part → 先**缩到区间内**（`[start, end)`），再**缩到中点附近**的窗口；
 *    窗口里一帧都没有 → **退回区间内**（不许因为窗口空了就挑全曲）；
 * 2. 排序键 = **双脚离地高度升序** → **关节自洽性降序** → **帧号升序**
 *    （前两个相等时取**靠前**的那帧 → 结果确定）；
 * 3. **没有 point part** → 在**全曲**里按「**自洽性降序** → 离地高度升序 → 帧号升序」挑。
 *
 * ⚠️ **反例**：把「自洽性最高」当唯一判据 → 挑到**半空**的一帧（离地很高）；
 * 把「离地高度最小」当唯一判据 → 挑到**关节全糊**的一帧 → 封面不可用。
 *
 * @param candidates 全部帧的指标
 * @param pointPart point part 区间（**没有就传 `null`**）
 * @param fps 帧率（帧号 ↔ 秒）
 * @returns 选中的帧号（**没有候选时为 `null`**）
 */
export function selectCoverFrame(
  candidates: readonly CoverCandidate[],
  pointPart: PointPartInterval | null,
  fps: number,
): number | null {
  if (candidates.length === 0) return null;

  if (pointPart === null) {
    // ⚠️ **没有 point part → 全曲自洽性最高**（§11.4）。
    let best = candidates[0] as CoverCandidate;
    for (const item of candidates) {
      if (item.consistency > best.consistency) best = item;
      else if (item.consistency === best.consistency && item.footLift < best.footLift) best = item;
      else if (
        item.consistency === best.consistency &&
        item.footLift === best.footLift &&
        item.frame < best.frame
      ) {
        best = item;
      }
    }
    return best.frame;
  }

  const inInterval = candidates.filter(
    (item) => {
      const time = item.frame / fps;
      return time >= pointPart.start && time < pointPart.end;
    },
  );
  if (inInterval.length === 0) {
    // ⚠️ **point part 里一帧都没有** → 退回「全曲自洽性最高」（不许挑不出）。
    return selectCoverFrame(candidates, null, fps);
  }
  const midpoint = (pointPart.start + pointPart.end) / 2;
  const nearMidpoint = inInterval.filter(
    (item) => Math.abs(item.frame / fps - midpoint) <= COVER_MIDPOINT_WINDOW_SECONDS,
  );
  const pool = nearMidpoint.length > 0 ? nearMidpoint : inInterval;

  let best = pool[0] as CoverCandidate;
  for (const item of pool) {
    if (item.footLift < best.footLift) best = item;
    else if (item.footLift === best.footLift && item.consistency > best.consistency) best = item;
    else if (
      item.footLift === best.footLift &&
      item.consistency === best.consistency &&
      item.frame < best.frame
    ) {
      best = item;
    }
  }
  return best.frame;
}