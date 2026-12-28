/**
 * **时间轴模型与标注收窄**（纯逻辑单测 · 实施计划 **T22**）。
 *
 * ⚠️ **判据分型**：
 * · 「帧号换算 = 共享层 `frameAt`」= **公式型**（自己写 `floor(t*fps)` → 差一帧 → 标记整体错位）；
 * · 「坏标注**丢弃**而不是**炸掉**」= **降级型**；
 * · 「低置信度帧合并成段」= **许可型**。
 */
import { describe, expect, it } from 'vitest';

import { collectLowConfidenceSpans, type ConfidenceTrack } from '../src/editor/confidence';
import { narrowCues, narrowPointPart, narrowSections } from '../src/editor/narrow-annotations';
import { buildTimelineModel, timeOfFrame, type TimelineInput } from '../src/editor/timeline-model';

const INPUT: TimelineInput = {
  fps: 30,
  frameCount: 300,
  duration: 10,
  beats: [0, 0.5, 1, 1.5],
  downbeats: [0, 2],
  eightCounts: [{ index: 1, start: 0, end: 4, beat_start: 0, beat_end: 7 }],
  sections: [{ label: 'intro', start: 0, end: 4 }],
  pointPart: { start: 2, end: 3 },
  cues: [{ t: 1.5, type: 'cue', note: '半拍' }],
  formationEvents: [{ t: 3, type: 'formation_change' }],
  lowConfidence: [{ memberId: 'center', startFrame: 10, endFrame: 20 }],
};

describe('时间轴模型', () => {
  it('帧号换算走共享层口径（fps=30 → 1 秒 = 第 30 帧）', () => {
    const model = buildTimelineModel(INPUT);
    const beat = model.beats.find((mark) => mark.time === 1);
    expect(beat?.frame).toBe(30);
  });

  it('超出时长的时刻 → 夹到最后一帧（不越界）', () => {
    const model = buildTimelineModel({ ...INPUT, cues: [{ t: 99, type: 'cue' }] });
    const cue = model.cues[0];
    expect(cue?.frame).toBe(INPUT.frameCount - 1);
  });

  it('8 拍组 / 段落 / 招牌动作 / 提示点 / 队形点 / 低置信度段**全部搬进模型**', () => {
    const model = buildTimelineModel(INPUT);
    expect(model.eightCounts[0]?.beatStart).toBe(0);
    expect(model.eightCounts[0]?.beatEnd).toBe(7);
    expect(model.sections[0]?.label).toBe('intro');
    expect(model.pointPart?.startFrame).toBe(60);
    expect(model.cues[0]?.note).toBe('半拍');
    expect(model.formationEvents[0]?.frame).toBe(90);
    expect(model.lowConfidence[0]?.endFrame).toBe(20);
  });

  it('帧号 → 时间 = 帧 ÷ fps（只此一处换算）', () => {
    expect(timeOfFrame(30, 30)).toBeCloseTo(1, 9);
    expect(timeOfFrame(30, 0)).toBe(0);
  });
});

describe('教学标注的收窄（降级型：坏项丢弃，不炸）', () => {
  it('段落：形状对的留下、坏的丢弃、**保序**', () => {
    const sections = narrowSections([
      { label: 'intro', start: 0, end: 1 },
      { label: 42, start: 0, end: 1 },
      { label: 'chorus', start: 'x', end: 2 },
      { label: 'bridge', start: 2, end: 3, name: '副歌桥' },
    ]);
    expect(sections.map((section) => section.label)).toEqual(['intro', 'bridge']);
    expect(sections[1]?.name).toBe('副歌桥');
  });

  it('段落：不是数组 → 空列表', () => {
    expect(narrowSections(undefined)).toEqual([]);
    expect(narrowSections({ label: 'intro' })).toEqual([]);
  });

  it('招牌动作：形状不对 → null（不是半个区间）', () => {
    expect(narrowPointPart({ start: 1, end: 2 })).toEqual({ start: 1, end: 2 });
    expect(narrowPointPart({ start: 1 })).toBeNull();
    expect(narrowPointPart(null)).toBeNull();
  });

  it('提示点：保序 + 丢坏项', () => {
    const cues = narrowCues([
      { t: 0, type: 'count_in' },
      { t: 1, type: 42 },
      { t: 2, type: 'cue', note: '半拍' },
    ]);
    expect(cues).toHaveLength(2);
    expect(cues[1]?.note).toBe('半拍');
  });
});

describe('低置信度区间', () => {
  /** 造一条**假轨**（置信度按帧给）。 */
  function fakeTrack(confidences: readonly number[]): ConfidenceTrack {
    return {
      memberId: 'center',
      startIndex: 0,
      frameCount: confidences.length,
      jointCount: 1,
      getConfidence: (frame: number): number => confidences[frame] ?? 1,
    };
  }

  it('连续的低置信度帧 → 合并成一段（结束帧是开区间）', () => {
    const spans = collectLowConfidenceSpans([fakeTrack([1, 0.1, 0.2, 1])], 0.5);
    expect(spans).toHaveLength(1);
    expect(spans[0]?.startFrame).toBe(1);
    expect(spans[0]?.endFrame).toBe(3);
  });

  it('低置信度一直持续到末尾 → 结束帧 = 轨长', () => {
    const spans = collectLowConfidenceSpans([fakeTrack([0.1, 0.1])], 0.5);
    expect(spans[0]?.endFrame).toBe(2);
  });

  it('置信度都够 → 没有区间', () => {
    expect(collectLowConfidenceSpans([fakeTrack([1, 1, 1])], 0.5)).toHaveLength(0);
  });

  it('阈值用**传进来的那一份**（前端不许自带一个）', () => {
    const spans = collectLowConfidenceSpans([fakeTrack([0.9, 0.9])], 0.95);
    expect(spans[0]?.startFrame).toBe(0);
    expect(spans[0]?.endFrame).toBe(2);
  });
});
