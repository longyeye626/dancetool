/**
 * **时间轴模型**（实施计划 **T22** · 编辑台）—— **纯函数**。
 *
 * ⚠️ **读什么一律从素材包读**（拍点 / downbeat / 8 拍组 / 段落 / point part / cue /
 *   队形变化点）→ 本模块只做「**包里的数据 → 时间轴元素**」的换算，**不另找数据源**。
 * ⚠️ **帧号换算统一走共享层 `frameAt(t, fps, frameCount)`**（计划 §7.10）
 *   → **前端不许自己写 `floor(t * fps)`**（自己写 = 两处口径 → 差一帧 → 标记整体错位、
 *   且**不报错**）。
 * ⚠️ **时间一律是秒**、**帧号一律是全局帧号**（`AGENTS.md` §3.3 / 计划 §7.10）。
 */
import { frameAt } from '@material/material/player';

/** 时间轴上的一个时间点（**秒** + **全局帧号**）。 */
export interface TimeMark {
  /** 时刻（**秒**）。 */
  readonly time: number;
  /** 全局帧号。 */
  readonly frame: number;
}

/** 8 拍组（**时间** + **拍序号区间**）。 */
export interface EightCountMark {
  /** 8 拍编号（1 起 · 只增不减 · R11）。 */
  readonly index: number;
  /** 组起始（**秒**）。 */
  readonly start: number;
  /** 组结束（**秒**）。 */
  readonly end: number;
  /** 组起始的全局帧号。 */
  readonly startFrame: number;
  /** 组结束的全局帧号。 */
  readonly endFrame: number;
  /** 组首拍序号（= `beats[]` 的下标）。 */
  readonly beatStart: number;
  /** 组末拍序号（闭区间）。 */
  readonly beatEnd: number;
}

/** 段落。 */
export interface SectionMark {
  /** 段落标签（`intro` / `chorus` …）。 */
  readonly label: string;
  /** 显示名（可缺省）。 */
  readonly name: string | null;
  /** 起始（**秒**）。 */
  readonly start: number;
  /** 结束（**秒**）。 */
  readonly end: number;
  /** 起始的全局帧号。 */
  readonly startFrame: number;
  /** 结束的全局帧号。 */
  readonly endFrame: number;
}

/** 时间区间（**秒** + **全局帧号**）。 */
export interface TimeRange {
  /** 起始（**秒**）。 */
  readonly start: number;
  /** 结束（**秒**）。 */
  readonly end: number;
  /** 起始的全局帧号。 */
  readonly startFrame: number;
  /** 结束的全局帧号。 */
  readonly endFrame: number;
}

/** 提示点。 */
export interface CueMark {
  /** 时刻（**秒**）。 */
  readonly time: number;
  /** 全局帧号。 */
  readonly frame: number;
  /** 提示类型（`count_in` / `cue`）。 */
  readonly type: string;
  /** 备注（可缺省）。 */
  readonly note: string | null;
}

/** 队形变化点。 */
export interface FormationMark {
  /** 时刻（**秒**）。 */
  readonly time: number;
  /** 全局帧号。 */
  readonly frame: number;
  /** 备注（可缺省）。 */
  readonly note: string | null;
}

/** 低置信度区间（**全局帧号**；结束帧是**开**区间）。 */
export interface LowConfidenceSpan {
  /** 成员 id。 */
  readonly memberId: string;
  /** 起始全局帧号（闭）。 */
  readonly startFrame: number;
  /** 结束全局帧号（**开**）。 */
  readonly endFrame: number;
}

/** 一个 8 拍组（**包里的原样字段**）。 */
export interface EightCountInput {
  readonly index: number;
  readonly start: number;
  readonly end: number;
  readonly beat_start: number;
  readonly beat_end: number;
}

/** 一个段落（**包里的原样字段**）。 */
export interface SectionInput {
  readonly label: string;
  readonly name?: string;
  readonly start: number;
  readonly end: number;
}

/** 招牌动作区间（**包里的原样字段**）。 */
export interface PointPartInput {
  readonly start: number;
  readonly end: number;
}

/** 一个提示点（**包里的原样字段**）。 */
export interface CueInput {
  readonly t: number;
  readonly type: string;
  readonly note?: string;
}

/** 一个队形变化点（**包里的原样字段**）。 */
export interface FormationEventInput {
  readonly t: number;
  readonly type: string;
  readonly note?: string;
}

/** 建时间轴模型所需的**输入**（**全部来自素材包**）。 */
export interface TimelineInput {
  /** 帧率（帧/秒）。 */
  readonly fps: number;
  /** 总帧数。 */
  readonly frameCount: number;
  /** 时长（**秒**）。 */
  readonly duration: number;
  /** 每一拍的绝对时间（**秒**）。 */
  readonly beats: readonly number[];
  /** 强拍的绝对时间（**秒**）。 */
  readonly downbeats: readonly number[];
  /** 8 拍分组。 */
  readonly eightCounts: readonly EightCountInput[];
  /** 段落。 */
  readonly sections: readonly SectionInput[];
  /** 招牌动作区间（可缺省）。 */
  readonly pointPart: PointPartInput | null;
  /** 提示点。 */
  readonly cues: readonly CueInput[];
  /** 队形变化点。 */
  readonly formationEvents: readonly FormationEventInput[];
  /** 低置信度区间。 */
  readonly lowConfidence: readonly LowConfidenceSpan[];
}

/** 时间轴模型（**界面直接消费**的那一份）。 */
export interface TimelineModel {
  readonly fps: number;
  readonly frameCount: number;
  readonly duration: number;
  readonly beats: readonly TimeMark[];
  readonly downbeats: readonly TimeMark[];
  readonly eightCounts: readonly EightCountMark[];
  readonly sections: readonly SectionMark[];
  readonly pointPart: TimeRange | null;
  readonly cues: readonly CueMark[];
  readonly formationEvents: readonly FormationMark[];
  readonly lowConfidence: readonly LowConfidenceSpan[];
}

/**
 * 帧号 → 时间（**秒**）。
 *
 * ⚠️ **只此一处**做「帧 → 秒」的换算（`frame ÷ fps`）→ 时间轴的读数与播放头**同一口径**。
 *
 * @param frame 全局帧号
 * @param fps 帧率（帧/秒）
 * @returns 时间（**秒**）
 */
export function timeOfFrame(frame: number, fps: number): number {
  if (fps <= 0) return 0;
  return frame / fps;
}

/**
 * 由**包里的数据**建出时间轴模型（**纯函数** · 不读时钟、不读全局）。
 *
 * @param input 输入（**全部来自素材包**）
 * @returns 时间轴模型
 */
export function buildTimelineModel(input: TimelineInput): TimelineModel {
  const { fps, frameCount } = input;
  /** 时间（秒）→ **全局帧号**（**统一走共享层**）。 */
  const toFrame = (time: number): number => frameAt(time, fps, frameCount);

  return {
    fps,
    frameCount,
    duration: input.duration,
    beats: input.beats.map((time) => ({ time, frame: toFrame(time) })),
    downbeats: input.downbeats.map((time) => ({ time, frame: toFrame(time) })),
    eightCounts: input.eightCounts.map((count) => ({
      index: count.index,
      start: count.start,
      end: count.end,
      startFrame: toFrame(count.start),
      endFrame: toFrame(count.end),
      beatStart: count.beat_start,
      beatEnd: count.beat_end,
    })),
    sections: input.sections.map((section) => ({
      label: section.label,
      name: section.name ?? null,
      start: section.start,
      end: section.end,
      startFrame: toFrame(section.start),
      endFrame: toFrame(section.end),
    })),
    pointPart:
      input.pointPart === null
        ? null
        : {
            start: input.pointPart.start,
            end: input.pointPart.end,
            startFrame: toFrame(input.pointPart.start),
            endFrame: toFrame(input.pointPart.end),
          },
    cues: input.cues.map((cue) => ({
      time: cue.t,
      frame: toFrame(cue.t),
      type: cue.type,
      note: cue.note ?? null,
    })),
    formationEvents: input.formationEvents.map((event) => ({
      time: event.t,
      frame: toFrame(event.t),
      note: event.note ?? null,
    })),
    lowConfidence: input.lowConfidence,
  };
}
