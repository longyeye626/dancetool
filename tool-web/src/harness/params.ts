/**
 * **渲染页（harness）的 URL 参数解析** —— 视觉基线与镜像守门的**唯一入参口径**。
 *
 * ⚠️ **为什么参数要走 URL**：截图工具（Playwright）必须能在**不改动任何代码**的前提下
 *   组合出「fixture × 关键帧 × 形态 × 机位 × 档位 × 视口 × 层开关 × 镜像」的全部组合
 *   （覆盖轴表见 `后台工具实施计划.md` §4.7）→ 参数化是**唯一**能做到这件事的方式。
 *
 * ⚠️ **参数解析是纯函数**（不读时钟、不用随机数）→ 同一串 query → 同一份渲染参数。
 *
 * ⚠️ **非法值一律回落到默认值并告警**（不抛错）—— 截图工具是**调用方**，
 *   参数写错时应当「渲染出一个可辨认的画面 + 打印告警」，而不是整批截图失败。
 */
import type { CameraMode } from '@material/material/player';
import type { DeviceTier } from '@material/material/core/model';

/** 人偶形态（与 `@material/player` 的 `FigureForm` 一致）。 */
export type HarnessForm = 'silhouette' | 'skeleton' | 'both';

/** 深度线索的一层（四层；与 `@material/player` 的 `DepthCue` 一致）。 */
export type HarnessCue = 'painter' | 'stroke_width' | 'brightness' | 'back_dim';

/** 渲染页的全部参数。 */
export interface HarnessParams {
  /** fixture 名（`packages/material/fixtures/<fixture>`）。 */
  readonly fixture: string;
  /** 帧号（**帧**，不是秒）。 */
  readonly frame: number;
  /** 人偶形态。 */
  readonly form: HarnessForm;
  /** 机位（六档）。 */
  readonly camera: CameraMode;
  /** 设备档位（决定线宽等绝对值）。 */
  readonly tier: DeviceTier;
  /** 画布宽（**像素**；必须与 CSS 显示尺寸一致，不缩放）。 */
  readonly width: number;
  /** 画布高（**像素**）。 */
  readonly height: number;
  /** 深度线索的层（**逐层可关**；缺省 = 四层全开）。 */
  readonly cues: readonly HarnessCue[];
  /** 是否镜像。 */
  readonly mirror: boolean;
}

/** 全部机位（与共享渲染器的六档一致）。 */
const CAMERAS: readonly CameraMode[] = ['front', 'back', 'side', 'top', 'free', 'follow'];

/** 全部形态。 */
const FORMS: readonly HarnessForm[] = ['silhouette', 'skeleton', 'both'];

/** 全部档位。 */
const TIERS: readonly DeviceTier[] = ['low', 'mid', 'high'];

/** 全部深度线索层。 */
const CUES: readonly HarnessCue[] = ['painter', 'stroke_width', 'brightness', 'back_dim'];

/** 默认参数（与覆盖轴表的「基准组合」一致）。 */
export const DEFAULT_HARNESS_PARAMS: HarnessParams = {
  fixture: 'v1-minimal',
  frame: 0,
  form: 'both',
  camera: 'front',
  tier: 'mid',
  width: 960,
  height: 540,
  cues: CUES,
  mirror: false,
};

/**
 * 从 query 串解析参数。
 *
 * @param search `location.search`（含前导 `?`）
 * @returns 渲染参数（非法值已回落到默认值）
 */
export function parseHarnessParams(search: string): HarnessParams {
  const query = new URLSearchParams(search);
  const warnings: string[] = [];

  const fixture = query.get('fixture') ?? DEFAULT_HARNESS_PARAMS.fixture;
  const frame = readInt(query, 'frame', DEFAULT_HARNESS_PARAMS.frame, warnings);
  const width = readInt(query, 'width', DEFAULT_HARNESS_PARAMS.width, warnings);
  const height = readInt(query, 'height', DEFAULT_HARNESS_PARAMS.height, warnings);
  const form = readEnum(query, 'form', FORMS, DEFAULT_HARNESS_PARAMS.form, warnings);
  const camera = readEnum(query, 'camera', CAMERAS, DEFAULT_HARNESS_PARAMS.camera, warnings);
  const tier = readEnum(query, 'tier', TIERS, DEFAULT_HARNESS_PARAMS.tier, warnings);
  const mirror = readBool(query, 'mirror', DEFAULT_HARNESS_PARAMS.mirror, warnings);
  const cues = readCues(query, warnings);

  if (warnings.length > 0) {
    console.warn(`[harness] 参数回落：${warnings.join('；')}`);
  }

  return { fixture, frame, form, camera, tier, width, height, cues, mirror };
}

/**
 * 读一个整型参数。
 *
 * @param query query 串
 * @param key 参数名
 * @param fallback 缺省值
 * @param warnings 告警收集器
 * @returns 整数值
 */
function readInt(
  query: URLSearchParams,
  key: string,
  fallback: number,
  warnings: string[],
): number {
  const raw = query.get(key);
  if (raw === null) return fallback;
  const value = Number(raw);
  if (!Number.isInteger(value) || value < 0) {
    warnings.push(`${key}=${raw} 不是非负整数 → 用 ${fallback}`);
    return fallback;
  }
  return value;
}

/**
 * 读一个布尔参数（`1` / `0` / `true` / `false`）。
 *
 * @param query query 串
 * @param key 参数名
 * @param fallback 缺省值
 * @param warnings 告警收集器
 * @returns 布尔值
 */
function readBool(
  query: URLSearchParams,
  key: string,
  fallback: boolean,
  warnings: string[],
): boolean {
  const raw = query.get(key);
  if (raw === null) return fallback;
  if (raw === '1' || raw === 'true') return true;
  if (raw === '0' || raw === 'false') return false;
  warnings.push(`${key}=${raw} 不是 0/1 → 用 ${fallback}`);
  return fallback;
}

/**
 * 读一个枚举参数。
 *
 * @param query query 串
 * @param key 参数名
 * @param allowed 允许值
 * @param fallback 缺省值
 * @param warnings 告警收集器
 * @returns 枚举值
 */
function readEnum<T extends string>(
  query: URLSearchParams,
  key: string,
  allowed: readonly T[],
  fallback: T,
  warnings: string[],
): T {
  const raw = query.get(key);
  if (raw === null) return fallback;
  if ((allowed as readonly string[]).includes(raw)) return raw as T;
  warnings.push(`${key}=${raw} 不在允许值内 → 用 ${fallback}`);
  return fallback;
}

/**
 * 读深度线索的层（逗号分隔）。
 *
 * ⚠️ **`cues` 缺省 = 四层全开**（`AGENTS.md` §9：深度线索**用了多层**）；
 *   `cues=none` = **一层都不开**；其余按名字取子集。
 *
 * @param query query 串
 * @param warnings 告警收集器
 * @returns 生效的层
 */
function readCues(query: URLSearchParams, warnings: string[]): readonly HarnessCue[] {
  const raw = query.get('cues');
  if (raw === null) return CUES;
  const parts = raw
    .split(',')
    .map((part) => part.trim())
    .filter((part) => part !== '');
  if (parts.length === 0) {
    warnings.push('cues= 为空 → 用四层全开');
    return CUES;
  }
  if (parts.length === 1 && parts[0] === 'none') return [];
  const result: HarnessCue[] = [];
  for (const part of parts) {
    if ((CUES as readonly string[]).includes(part)) {
      const cue = part as HarnessCue;
      if (!result.includes(cue)) result.push(cue);
      continue;
    }
    warnings.push(`cues 里多了「${part}」→ 已忽略`);
  }
  return result;
}
