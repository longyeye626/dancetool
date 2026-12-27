/**
 * **镜像守门 ② 的叠加比对判据** —— 「源帧」与「渲染帧」的**左右结构**对照。
 *
 * ⚠️ **判据的口径（唯一一条）**：
 *   把源与渲染各自摊成一根**水平质量曲线**（每一片横向位置上有多重）→
 *   在**允许 ±1 帧时移**的范围内，比「**不翻转**」与「**水平翻转**」两种假设
 *   哪个与源**更吻合**（相关分更高）→
 *   **翻转版明显更吻合 = 判红**（说明渲染出来的左右与源**反了**）。
 *
 * ⚠️ **为什么用「相关分」而不是目视**：目视判断**不可复现**、**不可证伪**
 *   → 判据必须是**客观数值**（两条相关分 + 它们的差）。
 *
 * ⚠️ **为什么曲线要「重采样到同一长度」**：源与渲染的**尺度 / 位置 / 取景**都不同
 *   （源是视频画面，渲染是自动取景）→ 只有**曲线的形状**可比
 *   → 各自在自己的**支撑区间**上重采样到同一长度 → 与尺度、位移无关。
 *
 * ⚠️ **「分不开」也要判红**：若两条相关分**几乎相等**（画面左右本来就对称），
 *   这条判据**没有牙** → **判红**（换一个不对称的对象），**不许**默默放过。
 */
import { flipHorizontal, type Image } from './pixels.ts';

/** 一条质量样本（横坐标 + 质量）。 */
export interface ProfileSample {
  /** 横坐标（像素或米 —— **同一条曲线内部单位一致**即可）。 */
  readonly x: number;
  /** 该位置的质量。 */
  readonly mass: number;
}

/** 质量曲线（**按横坐标升序**）。 */
export interface MassProfile {
  /** 逐点样本。 */
  readonly samples: readonly ProfileSample[];
}

/** 判据的阈值（**唯一出处 = `scripts/gate-thresholds.mjs` 的 `VISUAL_THRESHOLDS.mirrorReal`**）。 */
export interface OverlayThresholds {
  /** 翻转版要比不翻转版高这么多才算「镜像」（相关分）。 */
  readonly mirrorMargin: number;
  /** 两条相关分之差至少要这么多；否则「判据分不开」→ **判红**。 */
  readonly minGap: number;
  /** 前景的亮度阈值（**低于**它算背景）。 */
  readonly lumaThreshold: number;
  /** 质量曲线重采样的长度（两条曲线都重采样到这个长度）。 */
  readonly profileLength: number;
}

/** 判定结果。 */
export interface OverlayVerdict {
  /** 是否判成「镜像」（= 翻转版明显更吻合）。 */
  readonly mirrored: boolean;
  /** 不翻转时的最高相关分。 */
  readonly identityScore: number;
  /** 水平翻转后的最高相关分。 */
  readonly flippedScore: number;
  /** 两条相关分之差（正 = 翻转更吻合）。 */
  readonly gap: number;
  /** 命中的帧下标（= 时移；**0** = 同帧）。 */
  readonly bestShift: number;
  /** 判据**能不能分开**（false = 「分不开」→ 判红）。 */
  readonly decisive: boolean;
}

/**
 * 从**渲染画面**取水平质量曲线（前景 = 亮度超阈值的像素）。
 *
 * @param image 画面（RGBA）
 * @param lumaThreshold 前景的亮度阈值
 * @returns 质量曲线
 */
export function profileFromImage(image: Image, lumaThreshold: number): MassProfile {
  const columns: number[] = new Array<number>(image.width).fill(0);
  for (let y = 0; y < image.height; y += 1) {
    for (let x = 0; x < image.width; x += 1) {
      const index = (y * image.width + x) * 4;
      const r = image.data[index] ?? 0;
      const g = image.data[index + 1] ?? 0;
      const b = image.data[index + 2] ?? 0;
      const luma = 0.2126 * r + 0.7152 * g + 0.0722 * b;
      if (luma >= lumaThreshold) columns[x] = (columns[x] ?? 0) + 1;
    }
  }
  // ⚠️ **支撑区间内的每一列都要有样本**（**含质量为 0 的间隙**）——
  //    否则重采样时线性插值会把「肢体之间的空隙」**填平** → 曲线形状失真
  //    → 相关分失真（实测踩过：曲���被填成一条常数 → 相关分恒为 0）。
  let first = -1;
  let last = -1;
  for (let x = 0; x < image.width; x += 1) {
    if ((columns[x] ?? 0) > 0) {
      if (first < 0) first = x;
      last = x;
    }
  }
  const samples: ProfileSample[] = [];
  if (first < 0) return { samples };
  for (let x = first; x <= last; x += 1) samples.push({ x, mass: columns[x] ?? 0 });
  return { samples };
}

/**
 * 从**样本对**（`[x, mass]`）造质量曲线（源 / 参照栅格用）。
 *
 * @param pairs 样本对（`[横坐标, 质量]`）
 * @returns 质量曲线
 */
export function profileFromPairs(pairs: readonly (readonly [number, number])[]): MassProfile {
  const samples: ProfileSample[] = pairs.map(([x, mass]) => ({ x, mass }));
  samples.sort((a, b) => a.x - b.x);
  return { samples };
}

/**
 * 把质量曲线**重采样**到固定长度（在它自己的**支撑区间**上）并归一化。
 *
 * ⚠️ **支撑区间** = 质量 > 0 的那段横坐标区间 → 与尺度 / 位移无关。
 *
 * @param profile 质量曲线
 * @param length 目标长度
 * @returns 归一化后的曲线（总和 = 1）
 * @throws Error 曲线为空 / 支撑区间退化时
 */
export function resampleProfile(profile: MassProfile, length: number): Float64Array {
  // ⚠️ **支撑区间 = 首末样本**（**不是**「质量 > 0 的样本」）：
  //    区间**内部**质量为 0 的间隙是**真实形状**的一部分，必须保留
  //    （否则插值会把空隙填平 → 曲线失真）。
  const support = profile.samples;
  if (support.length === 0) throw new Error('质量曲线是空的（没有前景）');
  const first = support[0];
  const last = support[support.length - 1];
  if (first === undefined || last === undefined) throw new Error('质量曲线的支撑区间不可用');
  const x0 = first.x;
  const x1 = last.x;
  if (!(x1 > x0)) throw new Error(`质量曲线的支撑区间退化（x0 = ${x0} · x1 = ${x1}）`);

  const out = new Float64Array(length);
  let cursor = 0;
  for (let i = 0; i < length; i += 1) {
    const x = x0 + ((i + 0.5) * (x1 - x0)) / length;
    while (cursor < support.length - 1) {
      const current = support[cursor];
      const next = support[cursor + 1];
      if (current === undefined || next === undefined) break;
      if (next.x >= x) break;
      cursor += 1;
    }
    const current = support[cursor];
    const next = support[Math.min(cursor + 1, support.length - 1)];
    if (current === undefined || next === undefined) break;
    if (x <= current.x) {
      out[i] = current.mass;
    } else if (x >= next.x) {
      out[i] = next.mass;
    } else {
      const span = next.x - current.x;
      const ratio = span === 0 ? 0 : (x - current.x) / span;
      out[i] = current.mass + (next.mass - current.mass) * ratio;
    }
  }
  let total = 0;
  for (const value of out) total += value;
  if (total > 0) {
    for (let i = 0; i < out.length; i += 1) out[i] = (out[i] ?? 0) / total;
  }
  return out;
}

/**
 * 两条等长曲线的**皮尔逊相关分**（-1 ~ 1）。
 *
 * @param a 曲线 A
 * @param b 曲线 B
 * @returns 相关分
 */
export function correlation(a: Float64Array, b: Float64Array): number {
  const n = Math.min(a.length, b.length);
  if (n === 0) return 0;
  let sumA = 0;
  let sumB = 0;
  for (let i = 0; i < n; i += 1) {
    sumA += a[i] ?? 0;
    sumB += b[i] ?? 0;
  }
  const meanA = sumA / n;
  const meanB = sumB / n;
  let num = 0;
  let varA = 0;
  let varB = 0;
  for (let i = 0; i < n; i += 1) {
    const da = (a[i] ?? 0) - meanA;
    const db = (b[i] ?? 0) - meanB;
    num += da * db;
    varA += da * da;
    varB += db * db;
  }
  if (varA === 0 || varB === 0) return 0;
  return num / Math.sqrt(varA * varB);
}

/**
 * 判定「源」与「渲染帧」是否**左右反了**。
 *
 * ⚠️ **`renders` 的顺序 = 时移顺序**（守门帧 −1 / 守门帧 / 守门帧 +1）
 *   → 允许 **±1 帧**时移（方案 §5.5.1 ⑥-b）。
 *
 * @param source 源（质量曲线）
 * @param renders 渲染帧（**时移顺序**）
 * @param thresholds 阈值
 * @returns 判定结果
 */
export function judgeOverlay(
  source: MassProfile,
  renders: readonly Image[],
  thresholds: OverlayThresholds,
): OverlayVerdict {
  const sourceCurve = resampleProfile(source, thresholds.profileLength);
  let identityScore = Number.NEGATIVE_INFINITY;
  let flippedScore = Number.NEGATIVE_INFINITY;
  let bestShift = 0;
  for (let index = 0; index < renders.length; index += 1) {
    const render = renders[index];
    if (render === undefined) continue;
    const identity = correlation(
      sourceCurve,
      resampleProfile(profileFromImage(render, thresholds.lumaThreshold), thresholds.profileLength),
    );
    const flipped = correlation(
      sourceCurve,
      resampleProfile(
        profileFromImage(flipHorizontal(render), thresholds.lumaThreshold),
        thresholds.profileLength,
      ),
    );
    if (identity > identityScore) {
      identityScore = identity;
      bestShift = index;
    }
    if (flipped > flippedScore) flippedScore = flipped;
  }
  if (!Number.isFinite(identityScore) || !Number.isFinite(flippedScore)) {
    throw new Error('没有可用的渲染帧（时移集合为空）');
  }
  const gap = flippedScore - identityScore;
  const decisive = Math.abs(gap) >= thresholds.minGap;
  const mirrored = decisive && gap > thresholds.mirrorMargin;
  return { mirrored, identityScore, flippedScore, gap, bestShift, decisive };
}
