/**
 * **像素分析** —— PNG 解码 / 颜色取证 / 结构掩码 / 两图比对。
 *
 * ⚠️ **断言的对象必须是「画面」（PNG 像素）**，不是渲染计划
 *   （审计 **AB6 · P3**：镜像守门 ① 守的是**渲染画面**）。
 *
 * ⚠️ **两个指标**（门禁 ① 的既有规格）：
 *   · **平均色差 < 0.1%**：逐像素的通道差均值 ÷ 255；
 *   · **最大差异像素占比 < 0.5%**：pixelmatch 判为不同的像素占比。
 */
import pixelmatch from 'pixelmatch';
import { PNG } from 'pngjs';

/** 一张位图（RGBA）。 */
export interface Image {
  /** 宽（像素）。 */
  readonly width: number;
  /** 高（像素）。 */
  readonly height: number;
  /** 像素数据（RGBA，每像素 4 字节）。 */
  readonly data: Buffer;
}

/** 两图的比对结果。 */
export interface CompareResult {
  /** pixelmatch 判为不同的像素数。 */
  readonly diffPixels: number;
  /** 总像素数。 */
  readonly totalPixels: number;
  /** 差异像素占比（0 ~ 1）。 */
  readonly diffRatio: number;
  /** 平均色差（0 ~ 1；逐像素通道差均值 ÷ 255）。 */
  readonly avgColorDeltaRatio: number;
}

/**
 * 解码 PNG。
 *
 * @param buffer PNG 字节
 * @returns 位图
 */
export function decodePng(buffer: Buffer): Image {
  const png = PNG.sync.read(buffer);
  return { width: png.width, height: png.height, data: png.data };
}

/**
 * 编码 PNG。
 *
 * @param image 位图
 * @returns PNG 字节
 */
export function encodePng(image: Image): Buffer {
  const png = new PNG({ width: image.width, height: image.height });
  image.data.copy(png.data);
  return PNG.sync.write(png);
}

/**
 * 水平翻转（**镜像的像素级等价物**）。
 *
 * @param image 位图
 * @returns 翻转后的位图
 */
export function flipHorizontal(image: Image): Image {
  const data = Buffer.alloc(image.data.length);
  for (let y = 0; y < image.height; y += 1) {
    for (let x = 0; x < image.width; x += 1) {
      const from = (y * image.width + x) * 4;
      const to = (y * image.width + (image.width - 1 - x)) * 4;
      image.data.copy(data, to, from, from + 4);
    }
  }
  return { width: image.width, height: image.height, data };
}

/**
 * **解剖学左（红）像素的统计**。
 *
 * ⚠️ **判据**：`r ≥ 40 && r > 1.6·g && r > 1.6·b` —— 深色主题的左色是 `#e5484d`（红系），
 *   右色是 `#3b82f6`（蓝系）、躯干是 `#e8eaed`（中性灰）→ 三者**互不重叠**；
 *   被明度 / 压暗层调暗后**色相不变** → 判据依然成立。
 *
 * @param image 位图
 * @returns 红色像素数与重心 x（像素）
 */
export function redStats(image: Image): { count: number; centroidX: number } {
  let count = 0;
  let sumX = 0;
  for (let y = 0; y < image.height; y += 1) {
    for (let x = 0; x < image.width; x += 1) {
      const index = (y * image.width + x) * 4;
      const r = image.data[index] ?? 0;
      const g = image.data[index + 1] ?? 0;
      const b = image.data[index + 2] ?? 0;
      if (r >= 40 && r > g * 1.6 && r > b * 1.6) {
        count += 1;
        sumX += x;
      }
    }
  }
  return { count, centroidX: count === 0 ? Number.NaN : sumX / count };
}

/**
 * **解剖学右（蓝）像素的统计**（与 {@link redStats} 同一套判据，色相反）。
 *
 * ⚠️ **用途**：镜像守门 ① 要断言「红重心**明显**在蓝重心右边」——
 *   只有「红在右半边」这一条**太弱**（假人偶的手臂离中线只有几十像素），
 *   加上「红蓝**可区分**」这一条，「左右同色」的变异才会**立刻**变红。
 *
 * @param image 位图
 * @returns 蓝色像素数与重心 x（像素）
 */
export function blueStats(image: Image): { count: number; centroidX: number } {
  let count = 0;
  let sumX = 0;
  for (let y = 0; y < image.height; y += 1) {
    for (let x = 0; x < image.width; x += 1) {
      const index = (y * image.width + x) * 4;
      const r = image.data[index] ?? 0;
      const g = image.data[index + 1] ?? 0;
      const b = image.data[index + 2] ?? 0;
      if (b >= 40 && b > r * 1.6 && b > g * 1.6) {
        count += 1;
        sumX += x;
      }
    }
  }
  return { count, centroidX: count === 0 ? Number.NaN : sumX / count };
}

/**
 * **结构掩码**（**非颜色结构**：亮度超阈值的像素 = 前景）。
 *
 * ⚠️ **为什么用亮度而不是「与背景色不同」**：渲染器**不画背景**（R13 → `scene.background = null`）
 *   → 画布的清屏色是**渲染器自己**决定的 → 「背景色」不是稳定量；
 *   而**前景（人偶）是亮的**、**背景与地面投影是暗的** → 亮度阈值稳定。
 *
 * @param image 位图
 * @param threshold 亮度阈值（0 ~ 255）
 * @returns 掩码位图（前景 = 白）
 */
export function luminanceMask(image: Image, threshold = 32): Image {
  const data = Buffer.alloc(image.width * image.height * 4);
  for (let y = 0; y < image.height; y += 1) {
    for (let x = 0; x < image.width; x += 1) {
      const index = (y * image.width + x) * 4;
      const r = image.data[index] ?? 0;
      const g = image.data[index + 1] ?? 0;
      const b = image.data[index + 2] ?? 0;
      const luma = 0.2126 * r + 0.7152 * g + 0.0722 * b;
      const value = luma >= threshold ? 255 : 0;
      const at = (y * image.width + x) * 4;
      data[at] = value;
      data[at + 1] = value;
      data[at + 2] = value;
      data[at + 3] = 255;
    }
  }
  return { width: image.width, height: image.height, data };
}

/**
 * 两图比对。
 *
 * @param a 图 A
 * @param b 图 B
 * @param pixelThreshold pixelmatch 的逐像素阈值（0 = 完全一致才算相同）
 * @returns 比对结果
 */
export function compareImages(a: Image, b: Image, pixelThreshold: number): CompareResult {
  if (a.width !== b.width || a.height !== b.height) {
    throw new Error(`两图尺寸不一致：${a.width}×${a.height} vs ${b.width}×${b.height}`);
  }
  const diffPixels = pixelmatch(a.data, b.data, null, a.width, a.height, {
    threshold: pixelThreshold,
    includeAA: true,
  });
  let sum = 0;
  for (let index = 0; index < a.data.length; index += 4) {
    const dr = Math.abs((a.data[index] ?? 0) - (b.data[index] ?? 0));
    const dg = Math.abs((a.data[index + 1] ?? 0) - (b.data[index + 1] ?? 0));
    const db = Math.abs((a.data[index + 2] ?? 0) - (b.data[index + 2] ?? 0));
    sum += (dr + dg + db) / 3;
  }
  const totalPixels = a.width * a.height;
  const avgColorDeltaRatio = sum / totalPixels / 255;
  return {
    diffPixels,
    totalPixels,
    diffRatio: diffPixels / totalPixels,
    avgColorDeltaRatio,
  };
}
