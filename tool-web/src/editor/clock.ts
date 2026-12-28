/**
 * **宿主时钟**（实施计划 **T22** · 编辑台）。
 *
 * ⚠️ **时钟只从 `requestAnimationFrame` 回调的 `timestamp` 参数取**
 * （`AGENTS.md` §9「时钟由宿主注入」+ 门禁 ⑬ 的「时钟 / 累加」禁令）：
 * → **不许** `performance.now()` / `Date.now()` / 无参 `new Date()`；
 * → 也**不许**在动画逻辑里**累加**时间（`t` 必须是**推导**出来的）。
 *
 * ⚠️ **唯一的推进路径**：`requestAnimationFrame` → `transport.tick(dt)` → `player.renderAt(t)`
 * → **一个绝对时间 `t` 驱动所有层**（人偶 / 时间轴 / 队形图）。
 */

/** 帧回调（`dt` = 距上一帧的时长，**秒**）。 */
export type FrameListener = (dtSeconds: number, timestampMs: number) => void;

/** **宿主时钟**（可启停；停掉后**不再**产生帧）。 */
export interface HostClock {
  /** 开始（**幂等** —— 已经在跑时什么都不做）。 */
  start(): void;
  /** 停止（**幂等**）。 */
  stop(): void;
  /**
   * 是否在跑。
   *
   * ⚠️ **为什么叫 `active` 而不是 `running`**：`running` 是**作业状态名**
   *   （唯一真相源 = 后端 `stages.JOB_STATUSES`）→ 前端源码里**不许**把它当标识符用
   *   （前端自带一份状态清单 = 各说各话 · 审计 **BL4**）→ 守门会当场判红。
   */
  readonly active: boolean;
}

/**
 * 算两帧之间的时长（**秒**）。
 *
 * ⚠️ **为什么单独抽成纯函数**：宿主时钟**没法在无 DOM 的环境里测**（本仓**没有 jsdom**
 *   → 门禁要求「不新增依赖」）→ 纯函数才是**可测**的那一半。
 * ⚠️ **首帧 = 0**：第一帧没有「上一帧」→ 时长 **0**（不许猜一个值把时间轴推歪）。
 * ⚠️ **倒退 / 非有限 → 0**：时钟回拨（系统时间被改）**不许**让时间轴倒着跑。
 *
 * @param previousTimestampMs 上一帧的 rAF 时间戳（`null` = 这是第一帧）
 * @param timestampMs 本帧的 rAF 时间戳（**毫秒**）
 * @returns 时长（**秒**；非正时为 0）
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
 * ⚠️ **时间戳只有一个来源**：rAF 回调的 `timestamp` **参数** → 别的都不许读。
 *
 * @param onFrame 每帧回调（收到 dt 与时间戳）
 * @returns 宿主时钟
 */
export function createHostClock(onFrame: FrameListener): HostClock {
  let handle: number | null = null;
  let previousTimestampMs: number | null = null;

  /** rAF 回调（**timestamp 来自 rAF 本身**）。 */
  const loop = (timestampMs: number): void => {
    const dtSeconds = computeDeltaSeconds(previousTimestampMs, timestampMs);
    previousTimestampMs = timestampMs;
    onFrame(dtSeconds, timestampMs);
    handle = window.requestAnimationFrame(loop);
  };

  return {
    start(): void {
      if (handle !== null) return;
      previousTimestampMs = null;
      handle = window.requestAnimationFrame(loop);
    },
    stop(): void {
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
