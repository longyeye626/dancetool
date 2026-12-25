/**
 * 播放器层的错误类型 —— **可定位**（哪个环节、什么原因）。
 *
 * ⚠️ **为什么不复用 core 的 `MaterialError`**：core 的错误是「**素材**的问题」；
 *   本文件是「**运行环境 / 调用方式**的问题」（没有 DOM、没有 WebGL、参数非法、已释放）。
 *   两者混在一起 → 调用方分不清「素材坏了」与「宿主环境不对」。
 */

/** 播放器错误码。 */
export type PlayerErrorCode =
  /** 环境里**没有 DOM**（Node / Worker / SSR）→ 拿不到 canvas。 */
  | 'no-dom'
  /** 有 DOM 但**拿不到 WebGL 上下文** → 不能出画。 */
  | 'webgl-unavailable'
  /** 调用方传了非法参数（速率、区间、插值档位…）。 */
  | 'invalid-argument'
  /** 对**已释放**的播放器继续调用。 */
  | 'disposed';

/** 播放器层错误。 */
export class PlayerError extends Error {
  /** 错误码（机器可判别）。 */
  readonly code: PlayerErrorCode;

  /**
   * @param code 错误码
   * @param message 人可读的说明（含**该做什么 / 为什么**）
   */
  constructor(code: PlayerErrorCode, message: string) {
    super(message);
    this.name = 'PlayerError';
    this.code = code;
  }
}
