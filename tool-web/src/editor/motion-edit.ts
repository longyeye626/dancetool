/**
 * **运动数据编辑的工具端接线**（实施计划 **T24** · 标注台）—— **纯函数**那一半。
 *
 * ⚠️ **帧号换算统一走共享层 `frameAt`**（计划 §7.10）→ 前端**不许**自己写 `floor(t * fps)`。
 * ⚠️ **区间一律用【全局帧号】**（`AGENTS.md` §3.3）→ 登记与写回**同一套基准**。
 * ⚠️ **本文件不读时钟、不累加**（门禁 ⑬ 的「时钟 / 累加」两族）。
 */
import type { Material, TrackView } from '@material/material/core/model';
import { frameAt } from '@material/material/player';

/**
 * 一段**全局帧**区间（半开 `[start, end)`）。
 */
export interface FrameRange {
  /** 区间起始**全局帧号**（闭）。 */
  readonly start: number;
  /** 区间结束**全局帧号**（**开**）。 */
  readonly end: number;
}

/**
 * 一个 8 拍组的**时间边界**（秒）。
 */
export interface EightCountSpan {
  /** 组起始（秒）。 */
  readonly start: number;
  /** 组结束（秒 · **开**）。 */
  readonly end: number;
}

/**
 * 8 拍组的时间边界 → **全局帧区间**（半开）。
 *
 * ⚠️ **结束帧怎么算**：`frameAt` 会**夹到最后一帧** → 直接拿它当「开区间上界」
 *   会**少一帧**（`end` 正好落在下一组的第一帧上时）。
 *   → 这里给 `frameAt` 一个**多一帧**的总数（`frameCount + 1`）→ 它就不夹了
 *   → 再用 `Math.min` 兜住真正的上界。
 *
 * @param span 8 拍组的时间边界
 * @param fps 帧率（帧/秒）
 * @param frameCount 总帧数
 * @returns 全局帧区间（半开）
 */
export function frameRangeOfGroup(
  span: EightCountSpan,
  fps: number,
  frameCount: number,
): FrameRange {
  const start = frameAt(span.start, fps, frameCount);
  const end = Math.min(frameCount, frameAt(span.end, fps, frameCount + 1));
  return { start, end };
}

/**
 * 找出**包含播放头**的那个 8 拍组（没有就 `null`）。
 *
 * @param spans 8 拍组的时间边界（保序）
 * @param playheadTime 播放头的时刻（秒）
 * @returns 命中的 8 拍组（没有则 `null`）
 */
export function groupAt(
  spans: readonly EightCountSpan[],
  playheadTime: number,
): EightCountSpan | null {
  for (const span of spans) {
    if (playheadTime >= span.start && playheadTime < span.end) return span;
  }
  return null;
}

/**
 * 取某条轨的**原始字节**（拷一份 → 运行时的那块缓冲**一个字节都不动**）。
 *
 * ⚠️ **为什么拷贝**：共享层的编辑函数是**纯函数**（返回新缓冲）→ 输入必须是**它自己的**那份。
 *
 * @param material 运行时素材包
 * @param track 轨道视图
 * @returns 轨数据的 float 视图
 * @throws Error 轨数据不在位时
 */
export function trackValuesOf(material: Material, track: TrackView): Float32Array {
  const buffer = material.motion[track.data];
  if (buffer === undefined) {
    throw new Error(`成员 ${track.memberId} 的运动数据不在位（${track.data}）`);
  }
  // ⚠️ **真的是一份拷贝**：`new Float32Array(arrayBuffer)` 只是**视图** → 改它会改到运行时那块。
  return new Float32Array(buffer.slice(0));
}

/**
 * 把 float 缓冲变成**可上传的字节**（**自己的** `ArrayBuffer`）。
 *
 * @param values float 缓冲
 * @returns 字节
 */
export function toBinary(values: Float32Array): ArrayBuffer {
  return new Float32Array(values).buffer;
}
