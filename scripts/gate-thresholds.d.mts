/**
 * **门禁阈值的类型声明**（阈值模块的类型面）。
 *
 * ⚠️ **为什么需要它**：那个模块是**门禁脚本**里的 JS（.mjs）→ TS 侧直接 import
 * 会报「没有声明文件」→ 于是调用方要么**抄一份阈值**（漂移），要么**不 import**。
 * → 这里**只声明形状**（**不声明数值**）→ 数值**只有一份**（在 .mjs 里）。
 *
 * ⚠️ **形状必须与 .mjs 一致** → 改了一边忘了另一边 → TS 会报错（好事）。
 */
export interface VisualThresholds {
  /** 最大差异像素占比（0 ~ 1）。 */
  readonly maxDiffRatio: number;
  /** 最大平均色差（0 ~ 1）。 */
  readonly maxAvgColorDeltaRatio: number;
  /** pixelmatch 的逐像素阈值。 */
  readonly pixelThreshold: number;
}

export interface MirrorThresholds {
  /** 红色重心翻转关系的容差（像素）。 */
  readonly centroidTolerancePx: number;
  /** 红色像素总数的相对容差（0 ~ 1）。 */
  readonly redCountToleranceRatio: number;
  /** 「结构一致」的最大差异占比（0 ~ 1）。 */
  readonly structureMaxDiffRatio: number;
  /** 「非空洞」的下限（0 ~ 1）。 */
  readonly minAsymmetryRatio: number;
  /** 「左右可区分」的最小红蓝间距（像素）。 */
  readonly minRedBlueGapPx: number;
}

export interface MirrorRealThresholds {
  /** 翻转版要比不翻转版高这么多才算「镜像」（相关分）。 */
  readonly mirrorMargin: number;
  /** 两条相关分之差至少要这么多；否则「判据分不开」。 */
  readonly minGap: number;
  /** 前景的亮度阈值。 */
  readonly lumaThreshold: number;
  /** 质量曲线重采样的长度。 */
  readonly profileLength: number;
}

export declare const VISUAL_THRESHOLDS: {
  readonly visual: VisualThresholds;
  readonly mirror: MirrorThresholds;
  readonly mirrorReal: MirrorRealThresholds;
};
