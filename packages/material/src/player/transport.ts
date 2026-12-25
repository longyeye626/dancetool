/**
 * **Transport** —— 时间轴状态（`AGENTS.md` §4 的「时钟由宿主注入」）。
 *
 * ⚠️ **只有一条时钟路径**（`实施方案.md` §4.3 · 审计 D13 的裁决）：
 *   · `tick(dtSeconds)` —— **宿主每帧推进**（**唯一的时钟来源**）；
 *   · `advanceTo(tSeconds)` —— 宿主自己算好时间时的**绝对定位**（离线导出 / 逐帧渲染）；
 *   · `opts.initialTime` —— 创建时的初始时间（**纯数据**，不是一个时钟）。
 *   → **没有** `clock` 选项、**没有** `performance.now()` / `Date.now()`（门禁 ⑬ 会红）。
 *
 * ⚠️ **纯计算**：同一个「(初始状态, 调用序列)」必须产出**逐位相同**的结果 ——
 *   全部状态都在本文件的对象里，**不读时钟、不用随机数、不依赖环境**。
 *
 * ⚠️ **`duration` 是单源**（`frame_count ÷ fps`，与 core 的 `Material.duration` 一致）——
 *   渲染器、导出、时间轴**共用**这一个数，不各算一份。
 */
import type { Material } from '@material/material/core/model';

import { PlayerError } from './errors.js';

/** 插值档位（`none` = 定格到帧，扒舞需要精确；`linear` = 帧间线性）。 */
export type InterpolationMode = 'none' | 'linear';

/** Transport 的事件名。 */
export type TransportEvent = 'change' | 'play' | 'pause' | 'rate';

/**
 * 时间轴状态（**宿主驱动**）。
 *
 * ⚠️ `play()` **只是置一个布尔标志** —— 真正的时间推进靠宿主调 `tick`。
 */
export interface Transport {
  /** 当前时间（**秒**）。 */
  readonly time: number;
  /** 当前帧号（= `floor(time × fps)`，并夹到最后一帧）。 */
  readonly frame: number;
  /** 素材时长（**秒**）= `frame_count ÷ fps`（**单源**）。 */
  readonly duration: number;
  /** 帧率（帧/秒）。 */
  readonly fps: number;
  /** 是否在播。 */
  readonly playing: boolean;
  /** 播放速率（倍速；必须 > 0）。 */
  readonly rate: number;
  /** 插值档位（**只读**；由 `setInterpolation` 改）。 */
  readonly interpolation: InterpolationMode;
  /** 开始播放。 */
  play(): void;
  /** 暂停。 */
  pause(): void;
  /** 播放 / 暂停切换。 */
  toggle(): void;
  /**
   * 定位到某个时间（**秒**）。
   *
   * @param t 目标时间（秒）；超出 `[0, duration]` 时**夹取**（不抛错）
   * @param opts `snap = true` 时**吸附到最近的帧边界**（`round(t × fps) ÷ fps`）
   */
  seek(t: number, opts?: { snap?: boolean }): void;
  /**
   * 逐帧步进（**帧**；正数向前、负数向后）。
   *
   * @param frames 步进的帧数（整数）
   */
  step(frames: number): void;
  /**
   * 设置播放速率。
   *
   * @param r 倍速（必须为**有限正数**）
   */
  setRate(r: number): void;
  /**
   * 设置循环区间（**秒**）；`null` = 不循环。
   *
   * @param range 循环区间（`start` 闭、`end` 开）；必须 `0 ≤ start < end`
   */
  setLoop(range: { start: number; end: number } | null): void;
  /**
   * 设置插值档位。
   *
   * @param mode `'none'` 或 `'linear'`
   */
  setInterpolation(mode: InterpolationMode): void;
  /**
   * **推进时间轴**（宿主每帧调用；**唯一的时钟来源**）。
   *
   * @param dtSeconds 距上一帧的时长（秒）
   */
  tick(dtSeconds: number): void;
  /**
   * **绝对定位**（宿主自己算好时间时用；离线导出 / 逐帧渲染）。
   *
   * @param tSeconds 目标时间（秒）；超出 `[0, duration]` 时**夹取**
   */
  advanceTo(tSeconds: number): void;
  /**
   * 订阅事件。
   *
   * @param event 事件名
   * @param cb 回调（无参数）
   * @returns 退订函数
   */
  on(event: TransportEvent, cb: () => void): () => void;
}

/**
 * 时间（秒）→ 帧号。
 *
 * ⚠️ **单源**：Transport 的 `frame`、Player 的 `renderAt`、Overlay 的 `frame` **都用它**。
 *   帧号 = `floor(time × fps)`，并**夹到最后一帧** ——
 *   `time = duration` 时 `floor` 会给出 `frame_count` → **越界**（读轨会抛 `TrackAccessError`）。
 *
 * @param t 时间（秒）
 * @param fps 帧率（帧/秒）
 * @param frameCount 总帧数
 * @returns 帧号（`0 ~ frameCount - 1`；空素材返回 0）
 */
export function frameAt(t: number, fps: number, frameCount: number): number {
  if (frameCount <= 0) return 0;
  const raw = Math.floor(t * fps);
  if (raw < 0) return 0;
  if (raw > frameCount - 1) return frameCount - 1;
  return raw;
}

/**
 * 创建时间轴状态。
 *
 * @param m 运行时素材包（读包路径的产物）
 * @param opts `initialTime` = 初始时间（秒；超出范围会被夹取）
 * @returns Transport
 */
export function createTransport(m: Material, opts?: { initialTime?: number }): Transport {
  const fps = m.choreo.fps;
  const frameCount = m.choreo.frame_count;
  // ⚠️ 单源：duration = frame_count ÷ fps（core 算好的那个值）。
  const duration = m.duration;

  let time = clamp(opts?.initialTime ?? 0, 0, duration);
  let playing = false;
  let rate = 1;
  let interpolation: InterpolationMode = 'none';
  let loop: { start: number; end: number } | null = null;

  const listeners: Record<TransportEvent, Array<() => void>> = {
    change: [],
    play: [],
    pause: [],
    rate: [],
  };

  /** 广播事件（**按订阅顺序**；回调里再改状态不影响本次广播的快照）。 */
  function emit(event: TransportEvent): void {
    for (const cb of [...listeners[event]]) cb();
  }

  /** 写时间（变了才广播 `change`）。 */
  function setTime(next: number): void {
    if (next === time) return;
    time = next;
    emit('change');
  }

  const transport: Transport = {
    get time(): number {
      return time;
    },
    get frame(): number {
      return frameAt(time, fps, frameCount);
    },
    get duration(): number {
      return duration;
    },
    get fps(): number {
      return fps;
    },
    get playing(): boolean {
      return playing;
    },
    get rate(): number {
      return rate;
    },
    get interpolation(): InterpolationMode {
      return interpolation;
    },
    play(): void {
      if (playing) return;
      playing = true;
      emit('play');
    },
    pause(): void {
      if (!playing) return;
      playing = false;
      emit('pause');
    },
    toggle(): void {
      if (playing) transport.pause();
      else transport.play();
    },
    seek(t: number, options?: { snap?: boolean }): void {
      const target = options?.snap === true ? Math.round(t * fps) / fps : t;
      setTime(clamp(target, 0, duration));
    },
    step(frames: number): void {
      if (!Number.isInteger(frames)) {
        throw new PlayerError('invalid-argument', `步进帧数必须是整数，收到 ${frames}`);
      }
      setTime(clamp(time + frames / fps, 0, duration));
    },
    setRate(r: number): void {
      if (typeof r !== 'number' || !Number.isFinite(r) || r <= 0) {
        throw new PlayerError('invalid-argument', `播放速率必须是有限正数，收到 ${String(r)}`);
      }
      if (r === rate) return;
      rate = r;
      emit('rate');
    },
    setLoop(range: { start: number; end: number } | null): void {
      if (range === null) {
        loop = null;
        return;
      }
      const { start, end } = range;
      if (!Number.isFinite(start) || !Number.isFinite(end) || start < 0 || end <= start) {
        throw new PlayerError(
          'invalid-argument',
          `循环区间非法：必须 0 ≤ start < end（秒），收到 start=${String(start)} end=${String(end)}`,
        );
      }
      if (duration <= 0) {
        throw new PlayerError('invalid-argument', '素材时长为 0，无法设置循环区间');
      }
      const clampedEnd = Math.min(end, duration);
      if (clampedEnd <= start) {
        throw new PlayerError('invalid-argument', '循环区间超出素材时长');
      }
      loop = { start, end: clampedEnd };
      // 当前时间不在区间里 → 拉回区间起点（否则循环会「跳」一段）。
      if (time < loop.start || time >= loop.end) setTime(loop.start);
    },
    setInterpolation(mode: InterpolationMode): void {
      if (mode !== 'none' && mode !== 'linear') {
        throw new PlayerError('invalid-argument', `插值档位只能是 'none' | 'linear'，收到 ${String(mode)}`);
      }
      interpolation = mode;
    },
    tick(dtSeconds: number): void {
      if (!Number.isFinite(dtSeconds)) {
        throw new PlayerError('invalid-argument', `dt 必须是有限数（秒），收到 ${String(dtSeconds)}`);
      }
      if (!playing) return;
      const next = time + dtSeconds * rate;
      if (loop !== null) {
        const span = loop.end - loop.start;
        let wrapped = next;
        if (wrapped >= loop.end) wrapped = loop.start + ((wrapped - loop.start) % span);
        if (wrapped < loop.start) wrapped = loop.start;
        setTime(wrapped);
        return;
      }
      if (next >= duration) {
        setTime(duration);
        if (playing) {
          playing = false;
          emit('pause');
        }
        return;
      }
      setTime(next);
    },
    advanceTo(tSeconds: number): void {
      if (!Number.isFinite(tSeconds)) {
        throw new PlayerError('invalid-argument', `目标时间必须是有限数（秒），收到 ${String(tSeconds)}`);
      }
      setTime(clamp(tSeconds, 0, duration));
    },
    on(event: TransportEvent, cb: () => void): () => void {
      const bucket = listeners[event];
      bucket.push(cb);
      return () => {
        const index = bucket.indexOf(cb);
        if (index >= 0) bucket.splice(index, 1);
      };
    },
  };

  return transport;
}

/**
 * 把数值夹到区间里。
 *
 * @param value 待夹的值
 * @param min 下界
 * @param max 上界
 * @returns 夹取后的值
 */
function clamp(value: number, min: number, max: number): number {
  if (value < min) return min;
  if (value > max) return max;
  return value;
}
