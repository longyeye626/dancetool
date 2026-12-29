/**
 * **时间轴的编辑动作**（纯逻辑单测 · 实施计划 **T23**）。
 *
 * ⚠️ **判据分型**：
 * · 「改拍点只改那一拍 + 所属组由首末拍点重算 + 拍序号不变」= **公式型**；
 * · 「写回只带改动过的块」= **许可型**；
 * · 「拖到相邻拍点之外 → 被夹住（不制造后端一定拒的包）」= **降级型**。
 */
import { describe, expect, it } from 'vitest';

import {
  addCue,
  clearPointPart,
  recomputeEightCount,
  setBeatTime,
  setEightCountEdge,
  setPointPart,
  setSectionEdge,
  toPatch,
  type TimelineEdits,
} from '../src/editor/timeline-edit';

const DRAFT: TimelineEdits = {
  bpm: 120,
  duration: 10,
  fps: 30,
  beats: [0, 0.5, 1, 1.5, 2, 2.5, 3, 3.5, 4],
  downbeats: [0, 2, 4],
  eightCounts: [
    { index: 1, start: 0, end: 2, beatStart: 0, beatEnd: 7 },
    { index: 2, start: 2, end: 4, beatStart: 8, beatEnd: 15 },
  ],
  sections: [{ label: 'intro', name: null, start: 0, end: 2 }],
  pointPart: { start: 1, end: 2 },
  cues: [],
  formationEvents: [],
  facingOverrides: [],
};

describe('改拍点时间（公式型 · 计划 §5.5.2 ⑥）', () => {
  it('**只改那一拍**的时间', () => {
    const next = setBeatTime(DRAFT, 1, 0.55);
    expect(next.beats[1]).toBe(0.55);
    expect(next.beats[0]).toBe(0);
    expect(next.beats[2]).toBe(1);
  });

  it('**所属 8 拍组的 start / end 由首末拍点时间重算**，拍序号不变', () => {
    const next = setBeatTime(DRAFT, 1, 0.55);
    const group = next.eightCounts[0];
    // ⚠️ **start = 组首拍的时间**（拍 0 → 0 秒）。
    expect(group?.start).toBe(0);
    // ⚠️ **end = 组之后那一拍的时间**（拍 8 → 4 秒）。
    expect(group?.end).toBe(4);
    // ⚠️ **拍序号不变**（R11：编号只增不减、不重排）。
    expect(group?.beatStart).toBe(0);
    expect(group?.beatEnd).toBe(7);
  });

  it('改**末拍**时，网格末端没有下一拍 → end = 末拍时间 + 一拍（60 / bpm）', () => {
    const base: TimelineEdits = {
      ...DRAFT,
      beats: [0, 0.5, 1, 1.5, 2, 2.5, 3, 3.5],
      eightCounts: [{ index: 1, start: 0, end: 2, beatStart: 0, beatEnd: 7 }],
    };
    const next = setBeatTime(base, 7, 3.6);
    expect(next.eightCounts[0]?.end).toBeCloseTo(4.1, 9);
  });

  it('拖过相邻拍点 → **被夹住**（不制造后端一定拒的非升序包）', () => {
    const next = setBeatTime(DRAFT, 1, 5);
    expect(next.beats[1]).toBeLessThan(next.beats[2] ?? 1);
    expect(next.beats[1]).toBeGreaterThan(next.beats[0] ?? 0);
  });

  it('重算出来的组与 recomputeEightCount **一致**（一处口径）', () => {
    const next = setBeatTime(DRAFT, 1, 0.55);
    const expected = recomputeEightCount(DRAFT.eightCounts[0]!, next.beats, DRAFT.bpm);
    expect(next.eightCounts[0]).toEqual(expected);
  });
});

describe('拖 8 拍组 / 段落的边界', () => {
  it('拖 8 拍组的起点 → **只改那一组的 start**', () => {
    const next = setEightCountEdge(DRAFT, 0, 'start', 0.25);
    expect(next.eightCounts[0]?.start).toBe(0.25);
    expect(next.eightCounts[0]?.end).toBe(2);
    expect(next.beats).toEqual(DRAFT.beats);
  });

  it('拖段落的终点 → **只改那一段的 end**', () => {
    const next = setSectionEdge(DRAFT, 0, 'end', 3);
    expect(next.sections[0]?.end).toBe(3);
    expect(next.sections[0]?.start).toBe(0);
  });

  it('段落终点不得早于起点（**降级**：夹住，不炸）', () => {
    const next = setSectionEdge(DRAFT, 0, 'end', -5);
    expect(next.sections[0]?.end).toBe(0);
  });
});

describe('招牌动作（设 / 取消）', () => {
  it('「设」→ 以播放头为起点、长一个拍', () => {
    const next = setPointPart(DRAFT, 2);
    expect(next.pointPart?.start).toBe(2);
    expect(next.pointPart?.end).toBeCloseTo(2.5, 9);
  });

  it('「取消」→ 变成 null', () => {
    expect(clearPointPart(DRAFT).pointPart).toBeNull();
  });
});

describe('写回的 patch（许可型 · 只带改动过的块）', () => {
  it('没改过 → 空 patch（**不发请求**）', () => {
    expect(Object.keys(toPatch(DRAFT, DRAFT))).toHaveLength(0);
  });

  it('只改了段落 → **只带 sections**', () => {
    const next = { ...DRAFT, sections: [{ ...DRAFT.sections[0]!, label: 'chorus' }] };
    const patch = toPatch(next, DRAFT);
    expect(Object.keys(patch)).toEqual(['sections']);
    expect(patch.sections?.[0]?.label).toBe('chorus');
  });

  it('改了拍点 → **拍点 / 强拍 / 8 拍组 一起带**（后端要一起校验）', () => {
    const next = setBeatTime(DRAFT, 1, 0.55);
    const patch = toPatch(next, DRAFT);
    expect(Object.keys(patch).sort()).toEqual(['beats', 'downbeats', 'eight_counts']);
    expect(patch.beats?.[1]).toBe(0.55);
  });

  it('取消了招牌动作 → point_part 传 null（**删除也要能表达**）', () => {
    const patch = toPatch(clearPointPart(DRAFT), DRAFT);
    expect(patch.point_part).toBeNull();
  });

  it('加了提示点 → 只带 cues', () => {
    const patch = toPatch(addCue(DRAFT, 1.5), DRAFT);
    expect(Object.keys(patch)).toEqual(['cues']);
    expect(patch.cues?.[0]?.t).toBe(1.5);
  });
});
