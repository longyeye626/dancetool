/**
 * **产品端的 URL 参数解析**（纯函数）。
 *
 * ⚠️ **为什么参数要走 URL**：读包要指明「哪个素材目录」；而**跨宿主 parity**（门禁 ②）
 *   要在**不改动任何代码**的前提下组合出「素材 × 帧 × 形态 × 机位 × 档位 × 视口 × 层开关 × 镜像」
 *   的全部组合 → 参数化是唯一能做到这件事的方式。
 *
 * ⚠️ **非法值一律回落到默认值并告警**（不抛错）—— 参数写错时应当「渲染出一个可辨认的画面」。
 */
import type { DeviceTier } from '@material/material/core/model';
import type { CameraMode } from '@material/material/player';

/** 人偶形态（与 `@material/player` 的 `FigureForm` 一致）。 */
export type FigureForm = 'silhouette' | 'skeleton' | 'both';

/** 深度线索的一层（与 `@material/player` 的 `DepthCue` 一致）。 */
export type DepthCue = 'painter' | 'stroke_width' | 'brightness' | 'back_dim';

/** 产品端的全部参数。 */
export interface AppParams {
  /** 素材目录名（相对素材根，如 `v1-minimal`）。 */
  readonly material: string;
  /** 素材根路径（默认 `/materials` —— v1 不做 CDN，R21）。 */
  readonly base: string;
  /** 人偶形态。 */
  readonly form: FigureForm;
  /** 机位（六档）。 */
  readonly camera: CameraMode;
  /** 设备档位（决定线宽等绝对值）。 */
  readonly tier: DeviceTier;
  /** 画布宽（像素）。 */
  readonly width: number;
  /** 画布高（像素）。 */
  readonly height: number;
  /** 深度线索的层（缺省 = 四层全开）。 */
  readonly cues: readonly DepthCue[];
  /** 是否镜像。 */
  readonly mirror: boolean;
  /** 起始帧（帧）。 */
  readonly frame: number;
  /** 是否为 parity 模式（**只出画、不出界面** —— 门禁 ② 的比对入口）。 */
  readonly parity: boolean;
}

/** 全部机位（与共享渲染器的六档一致）。 */
const CAMERAS: readonly CameraMode[] = ['front', 'back', 'side', 'top', 'free', 'follow'];

/** 全部形态。 */
const FORMS: readonly FigureForm[] = ['silhouette', 'skeleton', 'both'];

/** 全部档位。 */
const TIERS: readonly DeviceTier[] = ['low', 'mid', 'high'];

/** 全部深度线索层。 */
const CUES: readonly DepthCue[] = ['painter', 'stroke_width', 'brightness', 'back_dim'];

/** 默认参数。 */
export const DEFAULT_APP_PARAMS: AppParams = {
  material: 'v1-minimal',
  base: '/materials',
  form: 'both',
  camera: 'front',
  tier: 'mid',
  width: 960,
  height: 540,
  cues: CUES,
  mirror: false,
  frame: 0,
  parity: false,
};

/**
 * 从 query 串解析参数。
 *
 * @param search `location.search`（含前导 `?`）
 * @returns 参数（非法值已回落到默认值）
 */
export function parseAppParams(search: string): AppParams {
  const query = new URLSearchParams(search);
  const warnings: string[] = [];

  const material = query.get('material') ?? DEFAULT_APP_PARAMS.material;
  const base = query.get('base') ?? DEFAULT_APP_PARAMS.base;
  const frame = readInt(query, 'frame', DEFAULT_APP_PARAMS.frame, warnings);
  const width = readInt(query, 'width', DEFAULT_APP_PARAMS.width, warnings);
  const height = readInt(query, 'height', DEFAULT_APP_PARAMS.height, warnings);
  const form = readEnum(query, 'form', FORMS, DEFAULT_APP_PARAMS.form, warnings);
  const camera = readEnum(query, 'camera', CAMERAS, DEFAULT_APP_PARAMS.camera, warnings);
  const tier = readEnum(query, 'tier', TIERS, DEFAULT_APP_PARAMS.tier, warnings);
  const mirror = readBool(query, 'mirror', DEFAULT_APP_PARAMS.mirror, warnings);
  const cues = readCues(query, warnings);
  const parity = readBool(query, 'parity', DEFAULT_APP_PARAMS.parity, warnings);

  if (warnings.length > 0) {
    console.warn(`[web] 参数回落：${warnings.join('；')}`);
  }

  return { material, base, form, camera, tier, width, height, cues, mirror, frame, parity };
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
 * ⚠️ **`cues` 缺省 = 四层全开**；`cues=none` = 一层都不开。
 *
 * @param query query 串
 * @param warnings 告警收集器
 * @returns 生效的层
 */
function readCues(query: URLSearchParams, warnings: string[]): readonly DepthCue[] {
  const raw = query.get('cues');
  if (raw === null) return DEFAULT_APP_PARAMS.cues;
  const parts = raw
    .split(',')
    .map((part) => part.trim())
    .filter((part) => part !== '');
  if (parts.length === 0) {
    warnings.push('cues= 为空 → 用四层全开');
    return DEFAULT_APP_PARAMS.cues;
  }
  if (parts.length === 1 && parts[0] === 'none') return [];
  const result: DepthCue[] = [];
  for (const part of parts) {
    const cue = part as DepthCue;
    if ((CUES as readonly string[]).includes(part)) {
      if (!result.includes(cue)) result.push(cue);
      continue;
    }
    warnings.push(`cues 里多了「${part}」→ 已忽略`);
  }
  return result;
}
