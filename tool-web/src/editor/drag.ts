/**
 * **时间轴的拖拽几何与拖拽会话**（实施计划 **T23** · 标注台）—— **纯函数**。
 *
 * ⚠️ **为什么抽成纯函数**：本仓**没有 jsdom**、**不新增依赖** → 组件本体没法测
 *   → **可测的那一半必须抽成纯函数**。
 * ⚠️ **松手才提交**（计划 §7.9）：拖拽过程中**不许**每次 mousemove 都发请求
 *   → 本模块把「什么时候允许提交」写成一个**纯判定**（isCommitDue）
 *   → 组件只准照它办事。
 */

/** 时间轴的**可视窗口**（**秒**）。 */
export interface TimelineViewport {
  /** 窗口起点（秒）。 */
  readonly start: number;
  /** 窗口终点（秒）。 */
  readonly end: number;
}

/**
 * 时间 → 窗口内的比例（0 ~ 1）。
 *
 * @param time 时刻（秒）
 * @param viewport 窗口
 * @returns 比例（**窗口退化时为 0**）
 */
export function timeToRatio(time: number, viewport: TimelineViewport): number {
  const span = viewport.end - viewport.start;
  if (span <= 0) return 0;
  return (time - viewport.start) / span;
}

/**
 * 窗口内的比例 → 时间。
 *
 * @param ratio 比例（0 ~ 1）
 * @param viewport 窗口
 * @returns 时刻（秒）
 */
export function ratioToTime(ratio: number, viewport: TimelineViewport): number {
  return viewport.start + ratio * (viewport.end - viewport.start);
}

/**
 * 像素位置 → 时间。
 *
 * @param pixel 横坐标（px）
 * @param width 轨道宽度（px）
 * @param viewport 窗口
 * @returns 时刻（秒）
 */
export function pixelToTime(pixel: number, width: number, viewport: TimelineViewport): number {
  if (width <= 0) return viewport.start;
  return ratioToTime(pixel / width, viewport);
}

/**
 * 时间 → 像素位置。
 *
 * @param time 时刻（秒）
 * @param width 轨道宽度（px）
 * @param viewport 窗口
 * @returns 横坐标（px）
 */
export function timeToPixel(time: number, width: number, viewport: TimelineViewport): number {
  return timeToRatio(time, viewport) * width;
}

/**
 * **缩放窗口**（以某个锚点为中心）。
 *
 * ⚠️ **为什么必须能缩放**（计划 §7.9）：60 秒素材挤在一屏**没法标**。
 *
 * @param viewport 当前窗口
 * @param factor 缩放系数（> 1 = 放大 = 看得更细）
 * @param anchorRatio 锚点在窗口里的比例
 * @returns 新窗口
 */
export function zoomViewport(
  viewport: TimelineViewport,
  factor: number,
  anchorRatio = 0.5,
): TimelineViewport {
  if (factor <= 0) return viewport;
  const anchorTime = ratioToTime(anchorRatio, viewport);
  const span = (viewport.end - viewport.start) / factor;
  const start = anchorTime - span * anchorRatio;
  return { start, end: start + span };
}

/** **可拖的目标**（时间轴上的那几样东西）。 */
export type DragTarget =
  | { readonly kind: 'playhead' }
  | { readonly kind: 'beat'; readonly index: number }
  | { readonly kind: 'eightCount'; readonly index: number; readonly edge: 'start' | 'end' }
  | { readonly kind: 'section'; readonly index: number; readonly edge: 'start' | 'end' }
  | { readonly kind: 'pointPart'; readonly edge: 'start' | 'end' }
  | { readonly kind: 'formationEvent'; readonly index: number };

/** **拖拽会话**（一次拖拽 = 一个会话）。 */
export interface DragSession {
  /** 拖的是谁。 */
  readonly target: DragTarget;
  /** 按下那一刻的时刻（秒）。 */
  readonly startTime: number;
  /** 当前时刻（秒）。 */
  readonly currentTime: number;
  /** **松手了没有**。 */
  readonly released: boolean;
}

/**
 * **开始一次拖拽**。
 *
 * @param target 拖的是谁
 * @param time 按下那一刻的时刻（秒）
 * @returns 会话
 */
export function beginDrag(target: DragTarget, time: number): DragSession {
  return { target, startTime: time, currentTime: time, released: false };
}

/**
 * **拖到某个时刻**（**不许提交** —— 松手才提交）。
 *
 * @param session 会话
 * @param time 新的时刻（秒）
 * @returns 新会话
 */
export function updateDrag(session: DragSession, time: number): DragSession {
  if (session.released) return session;
  return { ...session, currentTime: time };
}

/**
 * **松手**（**这一刻才允许提交**）。
 *
 * @param session 会话
 * @returns 新会话
 */
export function releaseDrag(session: DragSession): DragSession {
  if (session.released) return session;
  return { ...session, released: true };
}

/**
 * **现在该不该提交**（**许可型**：只有松手之后才是 true）。
 *
 * ⚠️ **这是「mousemove 不发请求」的守门**：拖拽过程中每一次移动都问一遍
 *   → 判据被改松（拖拽中也提交）→ 对应用例立刻变红。
 *
 * @param session 会话
 * @returns 该提交为 true
 */
export function isCommitDue(session: DragSession): boolean {
  return session.released;
}
