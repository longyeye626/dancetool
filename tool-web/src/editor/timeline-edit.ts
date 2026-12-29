/**
 * **时间轴的编辑动作**（实施计划 **T23** · 标注台）—— **纯函数**。
 *
 * ⚠️ **为什么抽成纯函数**：本仓**没有 jsdom**、**不新增依赖** → 组件本体没法测
 *   → **可测的那一半必须抽成纯函数**（与 clock.ts / source-video-sync.ts 同款理由）。
 * ⚠️ **一切以全局帧号登记**（计划 §7.10）：本模块只搬**秒**，
 *   「秒 ↔ 全局帧号」的换算**统一走共享层 frameAt**（前端不许自己写 floor(t*fps)）。
 * ⚠️ **写回时只碰包里那几块**（拍点 / 8 拍组 / 段落 / 招牌动作 / 提示点 /
 *   朝向覆盖 / 队形变化点）→ 其余的块**原样保留**。
 * ⚠️ **改拍点时间的语义**（计划 §5.5.2 ⑥ · 附录 B **T23**）：
 *   **只改该拍时间**；所属 8 拍组的 start/end **由首末拍点时间重算**；
 *   **beat_start / beat_end 不变**（编号只增不减 · R11）。
 * ⚠️ **强拍必须同步**（审计 **BS2 · P2**）：强拍时间 = **吸附后**的拍时间
 *   （后端硬校验 ⑫：`downbeats ⊆ beats`）→ 拖了强拍却不同步 → 后端**必拒**
 *   → 用户**这一拖白拖** → 所以移动拍点时**强拍一起动**。
 * ⚠️ **相邻组也要重算**（审计 **BS3 · P2**）：一组的 `end` = `beats[beat_end + 1]`
 *   = **下一组的首拍** → 拖下一组的首拍 → **上一组的 end 也变**
 *   → 只重算「所属组」会留下一条**陈旧的 end** → 落盘的包**自相矛盾**且**不报错**。
 */
import type { FacingOverrideReason, Material } from '@material/material/core/model';

import { narrowCues, narrowPointPart, narrowSections } from './narrow-annotations';

/** 一个 8 拍组（**草稿态**）。 */
export interface EightCountDraft {
  /** 8 拍编号（1 起 · 只增不减 · R11）。 */
  readonly index: number;
  /** 组起始（**秒**）。 */
  readonly start: number;
  /** 组结束（**秒** = 该组**之后**的边界）。 */
  readonly end: number;
  /** 组首拍序号（= beats 的下标）。 */
  readonly beatStart: number;
  /** 组末拍序号（闭区间）。 */
  readonly beatEnd: number;
}

/** 段落（**草稿态**）。 */
export interface SectionDraft {
  /** 段落标签（取值来自**后端**给的清单 · 前端不许自带一份）。 */
  readonly label: string;
  /** 显示名（可缺省）。 */
  readonly name: string | null;
  /** 起始（**秒**）。 */
  readonly start: number;
  /** 结束（**秒**）。 */
  readonly end: number;
}

/** 提示点（**草稿态**）。 */
export interface CueDraft {
  /** 时刻（**秒**）。 */
  readonly t: number;
  /** 提示类型（count_in / cue）。 */
  readonly type: string;
  /** 备注（可缺省）。 */
  readonly note: string | null;
}

/** 队形变化点（**草稿态**）。 */
export interface FormationEventDraft {
  /** 时刻（**秒**）。 */
  readonly t: number;
  /** 类型（v1 只有 formation_change）。 */
  readonly type: string;
  /** 备注（可缺省）。 */
  readonly note: string | null;
}

/** 朝向覆盖记录（**草稿态**）。 */
export interface FacingOverrideDraft {
  /** 成员 id（**按成员**）。 */
  readonly memberId: string;
  /** 起始（**秒**）。 */
  readonly start: number;
  /** 结束（**秒** · 开区间）。 */
  readonly end: number;
  /** 覆盖原因（三值枚举 · **与 schema 同源**）。 */
  readonly reason: FacingOverrideReason;
}

/** **可编辑的标注草稿**（时间轴上那几块）。 */
export interface TimelineEdits {
  /** 曲速（拍/分）—— 8 拍组末端边界用它推。 */
  readonly bpm: number;
  /** 总时长（**秒**）—— 拖拽时用它夹取。 */
  readonly duration: number;
  /** 帧率（帧/秒）—— **相邻两拍的最小间隔** = 一帧。 */
  readonly fps: number;
  /** 每一拍的绝对时间（**秒**）。 */
  readonly beats: readonly number[];
  /** 强拍的绝对时间（**秒**）。 */
  readonly downbeats: readonly number[];
  /** 8 拍分组。 */
  readonly eightCounts: readonly EightCountDraft[];
  /** 段落。 */
  readonly sections: readonly SectionDraft[];
  /** 招牌动作区间（**null** = 未设）。 */
  readonly pointPart: { readonly start: number; readonly end: number } | null;
  /** 提示点。 */
  readonly cues: readonly CueDraft[];
  /** 队形变化点。 */
  readonly formationEvents: readonly FormationEventDraft[];
  /** 朝向覆盖记录（**按成员**）。 */
  readonly facingOverrides: readonly FacingOverrideDraft[];
}

/** **写回后端**的 patch 文档（**键名 = 包内字段名**）。 */
export interface AnnotationsPatch {
  readonly beats?: readonly number[];
  readonly downbeats?: readonly number[];
  readonly eight_counts?: readonly {
    readonly index: number;
    readonly start: number;
    readonly end: number;
    readonly beat_start: number;
    readonly beat_end: number;
  }[];
  readonly sections?: readonly {
    readonly label: string;
    readonly name?: string;
    readonly start: number;
    readonly end: number;
  }[];
  readonly point_part?: { readonly start: number; readonly end: number } | null;
  readonly cues?: readonly {
    readonly t: number;
    readonly type: string;
    readonly note?: string;
  }[];
  readonly facing_overrides?: readonly {
    readonly member_id: string;
    readonly start: number;
    readonly end: number;
    readonly reason: string;
  }[];
  readonly formation_events?: readonly {
    readonly t: number;
    readonly type: string;
    readonly note?: string;
  }[];
}

/**
 * 把一个数夹到区间里（**倒置区间**时返回下限）。
 *
 * @param value 待夹的值
 * @param min 下限
 * @param max 上限
 * @returns 夹好的值
 */
export function clamp(value: number, min: number, max: number): number {
  if (max < min) return min;
  if (value < min) return min;
  if (value > max) return max;
  return value;
}

/**
 * 由**运行时素材包**建出编辑草稿（**读什么一律从包里读**）。
 *
 * @param material 运行时素材包
 * @returns 编辑草稿
 */
export function buildTimelineEdits(material: Material): TimelineEdits {
  const annotations = material.annotations;
  const formationEvents = material.choreo.formation_events ?? [];
  return {
    bpm: material.beats.bpm,
    duration: material.duration,
    fps: material.choreo.fps,
    beats: [...material.beats.beats],
    downbeats: [...material.beats.downbeats],
    eightCounts: material.beats.eight_counts.map((count) => ({
      index: count.index,
      start: count.start,
      end: count.end,
      beatStart: count.beat_start,
      beatEnd: count.beat_end,
    })),
    sections: narrowSections(annotations?.sections).map((section) => ({
      label: section.label,
      name: section.name ?? null,
      start: section.start,
      end: section.end,
    })),
    pointPart: narrowPointPart(annotations?.point_part),
    cues: narrowCues(annotations?.cues).map((cue) => ({
      t: cue.t,
      type: cue.type,
      note: cue.note ?? null,
    })),
    formationEvents: formationEvents.map((event) => ({
      t: event.t,
      type: event.type,
      note: event.note ?? null,
    })),
    facingOverrides: (annotations?.facing_overrides ?? []).map((record) => ({
      memberId: record.member_id,
      start: record.start,
      end: record.end,
      reason: record.reason,
    })),
  };
}

/**
 * **重算**一个 8 拍组的 start / end（**拍序号不变**）。
 *
 * ⚠️ **口径与管线侧一致**（pipeline.beats.group_eight_counts）：
 *   start = beats[beat_start] · end = beats[beat_end + 1]
 *   （网格末端没有下一拍时 = beats[beat_end] + 60 / bpm —— §3.2 的「end 可越过最后一拍」）。
 *
 * @param group 组（草稿态）
 * @param beats 拍点时间（秒）
 * @param bpm 曲速（拍/分）
 * @returns 重算后的组
 */
export function recomputeEightCount(
  group: EightCountDraft,
  beats: readonly number[],
  bpm: number,
): EightCountDraft {
  const start = beats[group.beatStart] ?? group.start;
  const nextIndex = group.beatEnd + 1;
  const end =
    nextIndex < beats.length
      ? (beats[nextIndex] ?? group.end)
      : (beats[group.beatEnd] ?? group.end) + 60 / bpm;
  return { ...group, start, end };
}

/**
 * **某一拍是否影响这个 8 拍组**（**重算范围** · 审计 **BS3 · P2**）。
 *
 * ⚠️ **两类**：
 *   ① **所属组**（拍序号落在组内）—— 组首拍被拖 → 该组 `start` 变；
 *   ② **相邻组**（`beat_end + 1 === index`）—— 它的 `end` = `beats[beat_end + 1]`
 *      = **被拖的那一拍** → 不重算就留下一条**陈旧的 end**。
 *
 * @param group 组（草稿态）
 * @param index 拍序号（= beats 的下标）
 * @returns 受影响为 true
 */
export function isAffectedByBeat(group: EightCountDraft, index: number): boolean {
  if (index >= group.beatStart && index <= group.beatEnd) return true;
  return group.beatEnd + 1 === index;
}

/**
 * 8 拍组的**类名**（**交替底色** · 计划 §7.3 · 审计 **BS5 · P3**）。
 *
 * ⚠️ **为什么抽成纯函数**：本仓**没有 jsdom** → 组件本体渲染不出来
 *   → 「相邻两组底色相间」这条**只能**这样验（逻辑侧）
 *   （样式本身另用**静态源码核对**）。
 *
 * @param index 组在草稿里的下标
 * @returns 类名（**奇数下标**带交替底色）
 */
export function eightCountClassName(index: number): string {
  return index % 2 === 1
    ? 'timeline__band timeline__band--eight timeline__band--eight--alt'
    : 'timeline__band timeline__band--eight';
}

/**
 * 把被移动的拍点**同步**到强拍集合（**按拍序号**映射）。
 *
 * ⚠️ **为什么必须同步**（审计 **BS2 · P2**）：强拍时间 = **吸附后**的拍时间
 *   （后端硬校验 ⑫：`downbeats ⊆ beats`）→ 拖了强拍却不同步 → 后端**必拒**
 *   （400）→ 用户**这一拖白拖**。
 * ⚠️ **按拍序号映射**（不是拿时间值去猜）：拍时间**唯一**（严格升序）→ 映射唯一。
 * ⚠️ **数目守恒**：同步**只改时间**、**不增不减**强拍项。
 *
 * @param downbeats 强拍时间（秒）
 * @param beats **拖之前**的拍点时间（秒）
 * @param index 被移动的拍序号
 * @param next 新时间（秒）
 * @returns 同步后的强拍时间（秒）
 */
export function syncDownbeats(
  downbeats: readonly number[],
  beats: readonly number[],
  index: number,
  next: number,
): number[] {
  return downbeats.map((time) => (beats.indexOf(time) === index ? next : time));
}

/**
 * **改一拍的时间**（只改该拍 · 所属组由首末拍点时间重算 · 拍序号不变）。
 *
 * ⚠️ **拍点必须保持严格升序**（schema 契约）→ 新时间被**夹在相邻两拍之间**
 *   → 前端**不制造**后端一定会拒的包。
 *
 * @param edits 草稿
 * @param index 拍序号（= beats 的下标）
 * @param time 新时间（秒）
 * @returns 新草稿
 */
export function setBeatTime(
  edits: TimelineEdits,
  index: number,
  time: number,
): TimelineEdits {
  const beats = [...edits.beats];
  const current = beats[index];
  if (current === undefined) return edits;
  const gap = edits.fps > 0 ? 1 / edits.fps : 0;
  const min = index > 0 ? (beats[index - 1] ?? 0) + gap : 0;
  const max =
    index < beats.length - 1
      ? (beats[index + 1] ?? edits.duration) - gap
      : edits.duration;
  const next = clamp(time, Math.min(min, max), Math.max(min, max));
  if (next === current) return edits;
  beats[index] = next;
  // ⚠️ **强拍同步**（审计 **BS2**）：被移动的那一拍**若是强拍** → 强拍时间跟着改。
  const downbeats = syncDownbeats(edits.downbeats, edits.beats, index, next);
  // ⚠️ **重算范围 = 所属组 ∪ 相邻组**（审计 **BS3**）：相邻组的 `end` 就是被拖的那一拍。
  const eightCounts = edits.eightCounts.map((group) =>
    isAffectedByBeat(group, index) ? recomputeEightCount(group, beats, edits.bpm) : group,
  );
  return { ...edits, beats, downbeats, eightCounts };
}

/**
 * **拖 8 拍组的边界**（只改该组的 start / end · **不动拍点**）。
 *
 * @param edits 草稿
 * @param index 组序号（= eightCounts 的下标）
 * @param edge 拖哪一边
 * @param time 新时间（秒）
 * @returns 新草稿
 */
export function setEightCountEdge(
  edits: TimelineEdits,
  index: number,
  edge: 'start' | 'end',
  time: number,
): TimelineEdits {
  const group = edits.eightCounts[index];
  if (group === undefined) return edits;
  const next =
    edge === 'start'
      ? { ...group, start: clamp(time, 0, group.end) }
      : { ...group, end: clamp(time, group.start, edits.duration) };
  if (next.start === group.start && next.end === group.end) return edits;
  const eightCounts = [...edits.eightCounts];
  eightCounts[index] = next;
  return { ...edits, eightCounts };
}

/**
 * **拖段落的边界**（只改该段的 start / end）。
 *
 * @param edits 草稿
 * @param index 段落下标
 * @param edge 拖哪一边
 * @param time 新时间（秒）
 * @returns 新草稿
 */
export function setSectionEdge(
  edits: TimelineEdits,
  index: number,
  edge: 'start' | 'end',
  time: number,
): TimelineEdits {
  const section = edits.sections[index];
  if (section === undefined) return edits;
  const next =
    edge === 'start'
      ? { ...section, start: clamp(time, 0, section.end) }
      : { ...section, end: clamp(time, section.start, edits.duration) };
  if (next.start === section.start && next.end === section.end) return edits;
  const sections = [...edits.sections];
  sections[index] = next;
  return { ...edits, sections };
}

/**
 * **拖招牌动作的两端**（未设时**不生效** —— 先「设」再拖）。
 *
 * @param edits 草稿
 * @param edge 拖哪一头
 * @param time 新时间（秒）
 * @returns 新草稿
 */
export function setPointPartEdge(
  edits: TimelineEdits,
  edge: 'start' | 'end',
  time: number,
): TimelineEdits {
  const pointPart = edits.pointPart;
  if (pointPart === null) return edits;
  const next =
    edge === 'start'
      ? { start: clamp(time, 0, pointPart.end), end: pointPart.end }
      : { start: pointPart.start, end: clamp(time, pointPart.start, edits.duration) };
  if (next.start === pointPart.start && next.end === pointPart.end) return edits;
  return { ...edits, pointPart: next };
}

/**
 * **设招牌动作**（以播放头为起点 · 长度 = 一拍）。
 *
 * ⚠️ **长度取一拍**：拍长是 musically 有意义的默认（schema 那边只要求 end > start）。
 *
 * @param edits 草稿
 * @param time 起点（秒）
 * @returns 新草稿
 */
export function setPointPart(edits: TimelineEdits, time: number): TimelineEdits {
  const start = clamp(time, 0, edits.duration);
  const beatLength = edits.beats.length > 1 ? (edits.beats[1] ?? 0) - (edits.beats[0] ?? 0) : 1;
  const end = clamp(start + Math.max(beatLength, 1 / 60), start, edits.duration);
  if (end <= start) return edits;
  return { ...edits, pointPart: { start, end } };
}

/**
 * **取消招牌动作**。
 *
 * @param edits 草稿
 * @returns 新草稿
 */
export function clearPointPart(edits: TimelineEdits): TimelineEdits {
  if (edits.pointPart === null) return edits;
  return { ...edits, pointPart: null };
}

/**
 * **拖队形变化点**。
 *
 * @param edits 草稿
 * @param index 下标
 * @param time 新时间（秒）
 * @returns 新草稿
 */
export function setFormationEventTime(
  edits: TimelineEdits,
  index: number,
  time: number,
): TimelineEdits {
  const event = edits.formationEvents[index];
  if (event === undefined) return edits;
  const next = { ...event, t: clamp(time, 0, edits.duration) };
  if (next.t === event.t) return edits;
  const formationEvents = [...edits.formationEvents];
  formationEvents[index] = next;
  return { ...edits, formationEvents };
}

/**
 * **打一个提示点**（在某一时刻）。
 *
 * @param edits 草稿
 * @param time 时刻（秒）
 * @param type 提示类型
 * @returns 新草稿
 */
export function addCue(
  edits: TimelineEdits,
  time: number,
  type: 'cue' | 'count_in' = 'cue',
): TimelineEdits {
  const t = clamp(time, 0, edits.duration);
  return { ...edits, cues: [...edits.cues, { t, type, note: null }] };
}

/**
 * **打一个段落**（从某一时刻到下一个段落 / 末尾）。
 *
 * @param edits 草稿
 * @param time 起点（秒）
 * @param label 段落标签（**取值来自后端给的清单**）
 * @returns 新草稿
 */
export function addSection(
  edits: TimelineEdits,
  time: number,
  label: string,
): TimelineEdits {
  const start = clamp(time, 0, edits.duration);
  const next = edits.sections
    .filter((section) => section.start > start)
    .reduce((soonest, section) => Math.min(soonest, section.start), edits.duration);
  const end = Math.max(next, start + 1 / 60);
  const sections = [...edits.sections, { label, name: null, start, end }].sort(
    (left, right) => left.start - right.start,
  );
  return { ...edits, sections };
}

/**
 * **打一个队形变化点**。
 *
 * @param edits 草稿
 * @param time 时刻（秒）
 * @returns 新草稿
 */
export function addFormationEvent(edits: TimelineEdits, time: number): TimelineEdits {
  const t = clamp(time, 0, edits.duration);
  return {
    ...edits,
    formationEvents: [...edits.formationEvents, { t, type: 'formation_change', note: null }],
  };
}

/**
 * **换掉一组朝向覆盖记录**（**登记本身在 core 里做** —— 这里只搬结果）。
 *
 * @param edits 草稿
 * @param records 新的记录（core 的登记口写出来的那一份）
 * @returns 新草稿
 */
export function setFacingOverrides(
  edits: TimelineEdits,
  records: readonly FacingOverrideDraft[],
): TimelineEdits {
  return { ...edits, facingOverrides: [...records] };
}

/**
 * **两段数字数组是否逐项相同**。
 *
 * @param left 左
 * @param right 右
 * @returns 相同为 true
 */
function sameNumbers(left: readonly number[], right: readonly number[]): boolean {
  return left.length === right.length && left.every((value, index) => value === right[index]);
}

/**
 * **两组记录是否逐项相同**（**按字段逐个比** —— 不做「同一份引用」的捷径）。
 *
 * @param left 左
 * @param right 右
 * @param fields 取参与比较的字段（**按顺序**）
 * @returns 相同为 true
 */
function sameRecords<T>(
  left: readonly T[],
  right: readonly T[],
  fields: (item: T) => readonly unknown[],
): boolean {
  if (left.length !== right.length) return false;
  return left.every((item, index) => {
    const other = right[index];
    if (other === undefined) return false;
    const mine = fields(item);
    const theirs = fields(other);
    return mine.every((value, position) => value === theirs[position]);
  });
}

/**
 * **由草稿算出写回后端的 patch 文档**（**只带改动过的块**）。
 *
 * ⚠️ **只带改动过的块**：整包重发 → 后端会把**没改过的块**也校验一遍
 *   → 老包里本来就有的「不一致」（例如降级出来的 downbeats）会让**不相干的编辑**也写不进去。
 *
 * @param edits 当前草稿
 * @param baseline 上次落盘的基线（**用来算「哪些块改了」**）
 * @returns patch 文档（**没改过就返回空对象**）
 */
export function toPatch(
  edits: TimelineEdits,
  baseline: TimelineEdits,
): AnnotationsPatch {
  const patch: {
    -readonly [K in keyof AnnotationsPatch]: AnnotationsPatch[K];
  } = {};
  if (!sameNumbers(edits.beats, baseline.beats)) {
    patch.beats = [...edits.beats];
    patch.downbeats = [...edits.downbeats];
    patch.eight_counts = edits.eightCounts.map((group) => ({
      index: group.index,
      start: group.start,
      end: group.end,
      beat_start: group.beatStart,
      beat_end: group.beatEnd,
    }));
  } else if (!sameNumbers(edits.downbeats, baseline.downbeats)) {
    // ⚠️ **强拍单独变了也要带走**（审计 **BS2**）：否则「新增 / 删除强拍」这类改动
    //   永远不会到达后端 → 落盘的包与界面**不是一回事**。
    patch.downbeats = [...edits.downbeats];
  }
  if (
    !sameRecords(edits.sections, baseline.sections, (section) => [
      section.label,
      section.name,
      section.start,
      section.end,
    ])
  ) {
    patch.sections = edits.sections.map((section) => ({
      label: section.label,
      ...(section.name === null ? {} : { name: section.name }),
      start: section.start,
      end: section.end,
    }));
  }
  if (
    edits.pointPart === null
      ? baseline.pointPart !== null
      : baseline.pointPart === null ||
        edits.pointPart.start !== baseline.pointPart.start ||
        edits.pointPart.end !== baseline.pointPart.end
  ) {
    patch.point_part = edits.pointPart === null ? null : { ...edits.pointPart };
  }
  if (!sameRecords(edits.cues, baseline.cues, (cue) => [cue.t, cue.type, cue.note])) {
    patch.cues = edits.cues.map((cue) => ({
      t: cue.t,
      type: cue.type,
      ...(cue.note === null ? {} : { note: cue.note }),
    }));
  }
  if (
    !sameRecords(edits.formationEvents, baseline.formationEvents, (event) => [
      event.t,
      event.type,
      event.note,
    ])
  ) {
    patch.formation_events = edits.formationEvents.map((event) => ({
      t: event.t,
      type: event.type,
      ...(event.note === null ? {} : { note: event.note }),
    }));
  }
  if (
    !sameRecords(edits.facingOverrides, baseline.facingOverrides, (record) => [
      record.memberId,
      record.start,
      record.end,
      record.reason,
    ])
  ) {
    patch.facing_overrides = edits.facingOverrides.map((record) => ({
      member_id: record.memberId,
      start: record.start,
      end: record.end,
      reason: record.reason,
    }));
  }
  return patch;
}
