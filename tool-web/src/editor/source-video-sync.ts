/**
 * **源视频跟随 `t`**（工具端私有 · 纯逻辑）—— 审计 **BO4 · P2** 的落点。
 *
 * ⚠️ **一句话**：源视频**只跟随** `t`（`video.currentTime = t`），
 *   **绝不**从 `video.currentTime` 取 `t` → **界面上只有一个时间源**。
 * ⚠️ **为什么抽成纯函数**：本仓**没有 jsdom**、**不新增依赖** → 组件本体没法测
 *   → **可测的那一半必须抽成纯函数**（与 `clock.ts` 同款理由）。
 */

/** **源视频元素**的最小形态（只声明用到的成员）。 */
export interface SourceVideoLike {
  /** 视频当前的播放位置（**秒**）。 */
  currentTime: number;
  /** 是否处于暂停态。 */
  readonly paused: boolean;
  /** 开始播放（**返回的 Promise 会被接住** → 浏览器拒绝自动播放时不炸）。 */
  play(): Promise<void>;
  /** 暂停。 */
  pause(): void;
}

/**
 * **视频与 `t` 的最大容许漂移**（**秒**）—— 超过它才纠正。
 *
 * ⚠️ **为什么有容差**：每帧都 `seek` → 视频**卡顿**（浏览器要重新解一段）。
 */
export const SOURCE_VIDEO_SYNC_TOLERANCE_SECONDS = 0.3;

/** **跟随一次**要什么。 */
export interface FollowSourceVideoInput {
  /** 视频元素。 */
  readonly video: SourceVideoLike;
  /** 目标时间（**秒**）—— **只来自 `transport.time`**。 */
  readonly timeSeconds: number;
  /** 是否在播（**只来自 `transport.playing`**）。 */
  readonly playing: boolean;
}

/**
 * 让源视频**跟随** `t`（并与播放状态同步）。
 *
 * ⚠️ **时间的唯一来源是 `timeSeconds`**（宿主给的 `transport.time`）：
 *   `video.currentTime` **只被读来做漂移测量**、**从不被当成 `t`**。
 *
 * @param input 跟随参数
 */
export function followSourceVideo(input: FollowSourceVideoInput): void {
  const { video, timeSeconds, playing } = input;
  if (Math.abs(video.currentTime - timeSeconds) > SOURCE_VIDEO_SYNC_TOLERANCE_SECONDS) {
    video.currentTime = timeSeconds;
  }
  if (playing && video.paused) {
    void video.play().catch(() => undefined);
  }
  if (!playing && !video.paused) {
    video.pause();
  }
}
