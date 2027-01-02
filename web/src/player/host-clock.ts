/**
 * **宿主时钟**（产品端 · 宿主侧）。
 *
 * ⚠️ **时钟只从 `requestAnimationFrame` 回调的 `timestamp` 参数取**
 *   （`AGENTS.md` §9「时钟由宿主注入」· 共享层**不读时钟**）→ **不许** `performance.now()` /
 *   `Date.now()` / 无参 `new Date()`。
 *
 * ⚠️ **唯一的推进路径**：`requestAnimationFrame` → `transport.tick(dt)` → `player.renderAt(t)`
 *   → **一个绝对时间 `t` 驱动所有层**（人偶 / 时间轴 / 8 拍）。
 */

/** 帧回调（`dtSeconds` = 距上一帧的时长，秒）。 */
export type FrameListener = (dtSeconds: number, timestampMs: number) => void;

/** **宿主时钟**（可启停；停掉后**不再**产生帧）。 */
export interface HostClock {
  /** 开始（**幂等**）。 */
  start: () => void;
  /** 停止（**幂等**）。 */
  stop: () => void;
  /** 是否在跑。 */
  readonly active: boolean;
}

/**
 * 算两帧之间的时长（秒）。
 *
 * ⚠️ **首帧 = 0**（第一帧没有「上一帧」→ 时长 0，不许猜一个值把时间轴推歪）。
 * ⚠️ **倒退 / 非有限 → 0**（时钟回拨不许让时间轴倒着跑）。
 *
 * @param previousTimestampMs 上一帧的 rAF 时间戳（`null` = 这是第一帧）
 * @param timestampMs 本帧的 rAF 时间戳（毫秒）
 * @returns 时长（秒；非正时为 0）
 */
export function computeDeltaSeconds(
  previousTimestampMs: number | null,
  timestampMs: number,
): number {
  if (previousTimestampMs === null) return 0;
  const delta = (timestampMs - previousTimestampMs) / 1000;
  if (!Number.isFinite(delta) || delta <= 0) return 0;
  return delta;
}

/**
 * 建一个**由 rAF 驱动**的宿主时钟。
 *
 * @param onFrame 每帧回调（收到 dt 与时间戳）
 * @returns 宿主时钟
 */
export function createHostClock(onFrame: FrameListener): HostClock {
  let handle: number | null = null;
  let previousTimestampMs: number | null = null;

  /** rAF 回调（`timestamp` 来自 rAF 本身）。 */
  const loop = (timestampMs: number): void => {
    const dtSeconds = computeDeltaSeconds(previousTimestampMs, timestampMs);
    previousTimestampMs = timestampMs;
    onFrame(dtSeconds, timestampMs);
    handle = window.requestAnimationFrame(loop);
  };

  return {
    start: (): void => {
      if (handle !== null) return;
      previousTimestampMs = null;
      handle = window.requestAnimationFrame(loop);
    },
    stop: (): void => {
      if (handle === null) return;
      window.cancelAnimationFrame(handle);
      handle = null;
      previousTimestampMs = null;
    },
    get active(): boolean {
      return handle !== null;
    },
  };
}
