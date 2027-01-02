/**
 * **8 拍组**的计算（纯函数 —— 本仓没有 jsdom，测得动的就是这一层）。
 *
 * ⚠️ **口径**（`AGENTS.md` §3.3 · R11）：
 *   · 8 拍组 = `beats.eight_counts[]` 里的一条（`index` / `start` / `end` /
 *     `beat_start` / `beat_end` / 可选 `label`）；
 *   · `beat_start` / `beat_end` 是**拍序号**（= `beats.beats[]` 的下标 · 闭区间）；
 *   · 组的时间区间 = `[start, end)`（**end 是开区间** —— 与 `facing_overrides` 的半开口径一致）；
 *   · **拍序号不得另立一套编号**（D6 不变式）→ 组内拍号 = 拍序号 − `beat_start` + 1。
 */
import type { Beats, EightCount } from '@material/material/core/model';

/** 一个 8 拍组 + 当前的展示态。 */
export interface EightCountView {
  /** 教学口径的组号（从 1 起）。 */
  readonly index: number;
  /** 组起始时间（秒 · 闭）。 */
  readonly start: number;
  /** 组结束时间（秒 · 开）。 */
  readonly end: number;
  /** 组内第一拍的拍序号。 */
  readonly beatStart: number;
  /** 组内最后一拍的拍序号。 */
  readonly beatEnd: number;
  /** 组内拍数（= `beat_end − beat_start + 1`）。 */
  readonly beatCount: number;
  /** 可选标签。 */
  readonly label?: string;
  /** 当前时刻是否落在本组内。 */
  readonly current: boolean;
  /** 当前时刻落在组内的第几拍（1 ~ `beatCount`；不在组内 / 还没到第一拍 → `null`）。 */
  readonly beatNumber: number | null;
}

/**
 * 找出「时刻 `time` 落在第几拍」（拍序号 = `beats.beats[]` 的下标）。
 *
 * @param beatTimes 拍时间（严格升序 · 非空）
 * @param time 时刻（秒）
 * @returns 拍序号；早于第一拍 → `-1`
 */
export function findBeatIndex(beatTimes: readonly number[], time: number): number {
  let index = -1;
  for (let i = 0; i < beatTimes.length; i += 1) {
    const beat = beatTimes[i];
    if (beat === undefined || beat > time) break;
    index = i;
  }
  return index;
}

/**
 * 算出每个 8 拍组在当前时刻的展示态。
 *
 * @param beats 包的 `beats` 块
 * @param time 当前时刻（秒）
 * @returns 各组的展示态（**按包里的顺序**）
 */
export function buildEightCountViews(beats: Beats, time: number): readonly EightCountView[] {
  const beatTimes = beats.beats;
  return beats.eight_counts.map((group: EightCount) => {
    const current = time >= group.start && time < group.end;
    const beatIndex = findBeatIndex(beatTimes, time);
    const inRange = beatIndex >= group.beat_start && beatIndex <= group.beat_end;
    const beatNumber = current && inRange ? beatIndex - group.beat_start + 1 : null;
    return {
      index: group.index,
      start: group.start,
      end: group.end,
      beatStart: group.beat_start,
      beatEnd: group.beat_end,
      beatCount: group.beat_end - group.beat_start + 1,
      ...(group.label !== undefined ? { label: group.label } : {}),
      current,
      beatNumber,
    };
  });
}

/**
 * 当前所在的 8 拍组（没有 → `null`）。
 *
 * @param views 各组的展示态
 * @returns 当前组
 */
export function findCurrentEightCount(
  views: readonly EightCountView[],
): EightCountView | null {
  for (const view of views) {
    if (view.current) return view;
  }
  return null;
}
