/**
 * **pngjs 的最小类型声明**（pngjs 7 **不带类型**，而本仓**禁止 `any`**）。
 *
 * ⚠️ 只声明**本仓实际用到**的那几个成员（不追求完整）——
 *   类型不完整比 `any` 更安全（用错就编译不过）。
 */
declare module 'pngjs' {
  /** 一张 PNG 位图。 */
  export class PNG {
    constructor(options?: { width?: number; height?: number });

    /** 宽（像素）。 */
    width: number;
    /** 高（像素）。 */
    height: number;
    /** 像素数据（RGBA）。 */
    data: Buffer;

    /** 同步读写。 */
    static sync: {
      read(buffer: Buffer): PNG;
      write(png: PNG): Buffer;
    };
  }
}
