/**
 * **8 拍组计算**的单测（纯逻辑 —— 本仓没有 jsdom，测得动的就是这一层）。
 *
 * ⚠️ **判据分型**：这里的断言多为**事实型**（算出来是什么就是什么），
 *   **拒绝型**只有一条（`findBeatIndex` 对空网格给出 `-1`）。
 */
import { describe, expect, it } from 'vitest';

import type { Beats } from '@material/material/core/model';

import {
  buildEightCountViews,
  findBeatIndex,
  findCurrentEightCount,
} from '../src/eight-count/eight-count';

/** 造一个 `beats` 块（只填本测试用得到的字段）。 */
function makeBeats(beatTimes: number[], groups: Beats['eight_counts']): Beats {
  return {
    bpm: 120,
    offset: 0,
    beats: beatTimes as Beats['beats'],
    downbeats: [beatTimes[0] ?? 0] as Beats['downbeats'],
    eight_counts: groups,
  };
}

/** 一个 8 拍组（0 ~ 7 拍 · 0 s ~ 4 s）。 */
const GROUP = {
  index: 1,
  start: 0,
  end: 4,
  beat_start: 0,
  beat_end: 7,
  label: '1',
};

describe('findBeatIndex', () => {
  it('早于第一拍 → -1（拒绝型：没有那一拍）', () => {
    expect(findBeatIndex([0, 0.5, 1], -0.1)).toBe(-1);
  });

  it('正好落在某一拍上 → 该拍的序号', () => {
    expect(findBeatIndex([0, 0.5, 1], 0.5)).toBe(1);
  });

  it('两拍之间 → 上一拍（拍是「区间」的起点）', () => {
    expect(findBeatIndex([0, 0.5, 1], 0.75)).toBe(1);
  });

  it('空网格 → -1', () => {
    expect(findBeatIndex([], 1)).toBe(-1);
  });
});

describe('buildEightCountViews', () => {
  const beats = makeBeats([0, 0.5, 1, 1.5, 2, 2.5, 3, 3.5], [GROUP]);

  it('组内第一拍 → 拍号 1', () => {
    const views = buildEightCountViews(beats, 0);
    expect(views[0]?.beatNumber).toBe(1);
    expect(views[0]?.current).toBe(true);
  });

  it('组内最后一拍 → 拍号 8', () => {
    const views = buildEightCountViews(beats, 3.5);
    expect(views[0]?.beatNumber).toBe(8);
  });

  it('组起点闭区间（start 当场就在组内）', () => {
    const views = buildEightCountViews(beats, 0);
    expect(views[0]?.current).toBe(true);
  });

  it('组终点开区间（end 当场**不在**组内）', () => {
    const views = buildEightCountViews(beats, 4);
    expect(views[0]?.current).toBe(false);
    expect(views[0]?.beatNumber).toBeNull();
  });

  it('组外 → 不是当前组、拍号为 null', () => {
    const views = buildEightCountViews(beats, 5);
    expect(views[0]?.current).toBe(false);
    expect(views[0]?.beatNumber).toBeNull();
  });

  it('组内但还没到第一拍 → 拍号 null（组内 ≠ 有拍）', () => {
    const views = buildEightCountViews(makeBeats([1, 1.5], [{ ...GROUP, start: 0, end: 4 }]), 0.5);
    expect(views[0]?.current).toBe(true);
    expect(views[0]?.beatNumber).toBeNull();
  });

  it('组数 = 拍数（beat_end − beat_start + 1）', () => {
    const views = buildEightCountViews(beats, 0);
    expect(views[0]?.beatCount).toBe(8);
  });

  it('包里的顺序原样保留', () => {
    const two = makeBeats([0, 0.5], [
      { ...GROUP, index: 1, start: 0, end: 1 },
      { ...GROUP, index: 2, start: 1, end: 2 },
    ]);
    const views = buildEightCountViews(two, 0);
    expect(views.map((view) => view.index)).toEqual([1, 2]);
  });

  it('没有 8 拍组 → 空数组（不编造）', () => {
    const views = buildEightCountViews(makeBeats([0], []), 0);
    expect(views).toEqual([]);
  });
});

describe('findCurrentEightCount', () => {
  it('只有一个组是当前的', () => {
    const views = buildEightCountViews(
      makeBeats([0, 0.5], [
        { index: 1, start: 0, end: 1, beat_start: 0, beat_end: 1 },
        { index: 2, start: 1, end: 2, beat_start: 2, beat_end: 3 },
      ]),
      1.2,
    );
    const current = findCurrentEightCount(views);
    expect(current?.index).toBe(2);
  });

  it('没有组覆盖该时刻 → null', () => {
    const views = buildEightCountViews(
      makeBeats([0, 0.5], [{ index: 1, start: 0, end: 1, beat_start: 0, beat_end: 1 }]),
      9,
    );
    expect(findCurrentEightCount(views)).toBeNull();
  });
});
