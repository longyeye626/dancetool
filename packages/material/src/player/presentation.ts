/**
 * **呈现与构图解析** —— `resolvePresentation` / `resolveFraming`（`实施方案.md` §4.6 / §4.7）。
 *
 * ⚠️ **优先级只有两层**（`AGENTS.md` §4 / R8）：**用户显式设置 > deviceTier 默认**。
 *   · 「包内 presentation」这一层**已经不存在**（R8：包内不存任何渲染参数）；
 *   · 用户显式设置过的字段用用户的值；**没设置过（`undefined`）**用 deviceTier 默认。
 *
 * ⚠️ **颜色与线宽从这里出去**（`AGENTS.md` §4「不得写死色值 / 线宽」）——
 *   渲染器只**读**本模块的产物；色值本身住在 `core/presentation.ts`（唯一一份）。
 *
 * ⚠️ **插值档位不在本模块**（审计 AD6 · P3）：运行期的插值档位由 `Transport` 持有
 *   （`transport.interpolation`，宿主用 `setInterpolation` 改）→ **单一真相源**。
 *   本模块**不再**输出 `interpolation` 字段（那是一个恒为 `'none'` 的第二真相源）。
 */
import {
  STROKE_WIDTHS_PX,
  THEME_COLORS,
  type DeviceTier,
  type ThemeColors,
  type ThemeName,
} from '@material/material/core/model';

import type { BackgroundMode, FigureForm, ViewState } from './view-state.js';

/** 深度线索的一层（`AGENTS.md` §9：**多层**，不是只靠其中一层）。 */
export type DepthCue = 'painter' | 'stroke_width' | 'brightness' | 'back_dim';

/**
 * **解析后的呈现参数** —— 渲染器据此装配场景（**唯一**的呈现参数来源）。
 */
export interface ResolvedPresentation {
  /** 主题。 */
  readonly theme: ThemeName;
  /** 人偶形态。 */
  readonly figure: FigureForm;
  /** 背景模式。 */
  readonly background: BackgroundMode;
  /** 是否画地面投影。 */
  readonly groundShadow: boolean;
  /** 是否镜像（**数据**，镜像的**施加**属 T09）。 */
  readonly mirror: boolean;
  /** 是否高亮低置信度关节。 */
  readonly confidenceHighlight: boolean;
  /** 置信度阈值。 */
  readonly confidenceThreshold: number;
  /** 是否显示朝向标记。 */
  readonly showFacing: boolean;
  // ⚠️ **这里没有 `interpolation` 字段**（审计 AD6 · P3）：
  //   插值档位的**唯一真相源**是 `Transport.interpolation`（宿主用 `setInterpolation` 改）。
  //   → 本类型**不再**带一个恒为 `'none'` 的同名字段（那会让「读哪一边」变成一道送命题）。
  /** 线宽（**绝对 px**，不是视口比例）。 */
  readonly strokeWidthPx: number;
  /** 颜色（**来自调色板**，渲染器不写死）。 */
  readonly colors: ThemeColors;
  /**
   * 深度线索的层（**多层**；**逐层可独立开关** —— T09）。
   *
   * ⚠️ **用户显式设置优先**（`viewState.depthCues`）；未设置 → **四层全开**
   *   （`AGENTS.md` §9：深度线索**用了多层**，不是只靠其中一层）。
   */
  readonly depthCues: readonly DepthCue[];
  /** 人偶是否**简化**（低档：省略手/脚小圆头等细节）。 */
  readonly simplifiedFigure: boolean;
  /** 是否**省略低置信度关节**（少关节绘制）。 */
  readonly omitLowConfidenceJoints: boolean;
  /** 人偶的肢体半径（米）。 */
  readonly figureRadiusM: number;
}

/** 一个档位的**默认呈现**（`AGENTS.md` §4.7 的 deviceTier 默认值 + 降级口径）。 */
interface TierDefaults {
  readonly theme: ThemeName;
  readonly figure: FigureForm;
  readonly background: BackgroundMode;
  readonly groundShadow: boolean;
  readonly simplifiedFigure: boolean;
  readonly omitLowConfidenceJoints: boolean;
  /** 该档位**允许**置信度高亮（低档强制关 —— 见文件头的降级口径）。 */
  readonly confidenceHighlightAllowed: boolean;
  readonly figureRadiusM: number;
}

/**
 * **降级口径（T08 写死）** —— 三个档位的差异**逐项**如下：
 *
 * | 项 | `low` | `mid` | `high` |
 * |---|---|---|---|
 * | 主题 / 人偶形态 / 背景 | dark / silhouette / none | 同左 | 同左 |
 * | 地面投影 | **关** | 开 | 开 |
 * | 人偶简化（省略手/脚小圆头） | **开** | 关 | 关 |
 * | 少关节绘制（省略低置信度关节） | **开** | **开** | 关 |
 * | 置信度高亮 | **强制关** | 随用户设置 | 随用户设置 |
 * | 线宽（绝对 px） | 3 | 4 | 5 |
 * | 肢体半径（米） | 0.05 | 0.055 | 0.06 |
 *
 * ⚠️ **降级只能收紧、不能放宽**：低档不得比高档「更花」（多关节 / 高亮 / 投影）。
 *   例外只有一处，且**只针对「诊断类」功能**：`low` 档**强制关**置信度高亮
 *   （小屏上高亮只会糊成一片；它**不是**编舞信息的一部分）。
 *   其余四项（主题 / 人偶形态 / 背景 / 地面投影）**用户显式设置一律优先**（含低档）。
 */
const TIER_DEFAULTS: Record<DeviceTier, TierDefaults> = {
  low: {
    theme: 'dark',
    figure: 'silhouette',
    background: 'none',
    groundShadow: false,
    simplifiedFigure: true,
    omitLowConfidenceJoints: true,
    confidenceHighlightAllowed: false,
    figureRadiusM: 0.05,
  },
  mid: {
    theme: 'dark',
    figure: 'silhouette',
    background: 'none',
    groundShadow: true,
    simplifiedFigure: false,
    omitLowConfidenceJoints: true,
    confidenceHighlightAllowed: true,
    figureRadiusM: 0.055,
  },
  high: {
    theme: 'dark',
    figure: 'silhouette',
    background: 'none',
    groundShadow: true,
    simplifiedFigure: false,
    omitLowConfidenceJoints: false,
    confidenceHighlightAllowed: true,
    figureRadiusM: 0.06,
  },
};

/** 深度线索的层（**全部档位一致** —— `AGENTS.md` §9 要求「多层」，不是只靠其中一层）。 */
const DEPTH_CUES: readonly DepthCue[] = ['painter', 'stroke_width', 'brightness', 'back_dim'];

/**
 * 解析呈现参数。
 *
 * @param viewState 全局观看状态（**用户显式设置**在四个可选项里；未设置 = `undefined`）
 * @param tier 设备档位（提供默认值与降级口径）
 * @returns 解析后的呈现参数
 */
export function resolvePresentation(viewState: ViewState, tier: DeviceTier): ResolvedPresentation {
  const defaults = TIER_DEFAULTS[tier];
  const theme = viewState.theme ?? defaults.theme;
  return {
    theme,
    figure: viewState.figure ?? defaults.figure,
    background: viewState.background ?? defaults.background,
    groundShadow: viewState.groundShadow ?? defaults.groundShadow,
    mirror: viewState.mirror,
    // ⚠️ 置信度高亮：用户设置 **且** 档位允许（`low` 强制关 —— 降级只能收紧）。
    confidenceHighlight: viewState.confidenceHighlight && defaults.confidenceHighlightAllowed,
    confidenceThreshold: viewState.confidenceThreshold,
    showFacing: viewState.showFacing,
    strokeWidthPx: STROKE_WIDTHS_PX[tier],
    colors: THEME_COLORS[theme],
    // ⚠️ **深度线索四层可逐层关掉**（用户显式设置 > 档位默认）→ 关掉哪层，画面**必须变**
    //   （审计 §7I.3 的判据 ④：「逐层单独关掉 → 画面必须变，否则那一层是假的」）。
    depthCues: viewState.depthCues ?? DEPTH_CUES,
    simplifiedFigure: defaults.simplifiedFigure,
    omitLowConfidenceJoints: defaults.omitLowConfidenceJoints,
    figureRadiusM: defaults.figureRadiusM,
  };
}

/** 实际比例（`'auto'` 被解析后的取值）。 */
export type ResolvedAspect = '16:9' | '9:16' | '1:1';

/** 构图模式（`full` = 撑满；`portrait_pad` = 竖屏留白）。 */
export type FramingMode = 'full' | 'portrait_pad';

/**
 * **构图参数**（`resolveFraming` 的产物）。
 */
export interface FramingConfig {
  /** 实际比例（`'auto'` 已解析）。 */
  readonly aspect: ResolvedAspect;
  /** 人偶高度占画面**高度**的比例（0 ~ 1）。 */
  readonly figureHeightRatio: number;
  /**
   * 是否**上下留白**（只对竖屏为真）。
   *
   * ⚠️ **语义**：竖屏（9:16）时人偶只占画面高度的 52%，**上下留出空白**
   *   （人物**不撑满**）→ 小屏上能看清全身与走位；
   *   横屏 / 方屏时人偶**贴地**、按比例占满（`portraitPad = false`）。
   */
  readonly portraitPad: boolean;
}

/**
 * 构图表（`实施方案.md` §4.6 · **逐字**）。
 *
 * | | 16:9 | 9:16 | 1:1 |
 * |---|---|---|---|
 * | `figureHeightRatio` | 0.85 | 0.52 | 0.72 |
 * | `portraitPad` | 关 | 开 | 关 |
 */
const FRAMING_TABLE: Record<ResolvedAspect, { figureHeightRatio: number; portraitPad: boolean }> = {
  '16:9': { figureHeightRatio: 0.85, portraitPad: false },
  '9:16': { figureHeightRatio: 0.52, portraitPad: true },
  '1:1': { figureHeightRatio: 0.72, portraitPad: false },
};

/** 三种比例的数值（用于把视口比例映射到最近的一种）。 */
const ASPECT_VALUES: Record<ResolvedAspect, number> = {
  '16:9': 16 / 9,
  '9:16': 9 / 16,
  '1:1': 1,
};

/**
 * 解析构图参数。
 *
 * ⚠️ **同一个函数被两处调用**（工具离线导出 + 前端实时渲染）→ 构图必然一致（R10）。
 *
 * ⚠️ **`'auto'` 的解析口径**：
 *   · 给了 `viewport` → 取**视口比例最接近**的那一种（相对误差最小）；
 *   · 没给 `viewport` → 取**档位的默认比例**（`low`（移动端）→ `9:16`，`mid` / `high` → `16:9`）。
 *   → 无论哪条路径，`FramingConfig.aspect` **永远是解析后的实际比例**（不再是 `'auto'`）。
 *
 * @param aspect 请求的比例（`'auto'` = 由视口 / 档位决定）
 * @param tier 设备档位（只用于 `'auto'` 的兜底解析；表里的比例值与档位无关）
 * @param viewport 视口尺寸（像素；给了就按它解析 `'auto'`）
 * @returns 构图参数
 */
export function resolveFraming(
  aspect: 'auto' | ResolvedAspect,
  tier: DeviceTier,
  viewport?: { width: number; height: number },
): FramingConfig {
  const resolved = aspect === 'auto' ? resolveAutoAspect(tier, viewport) : aspect;
  const entry = FRAMING_TABLE[resolved];
  return {
    aspect: resolved,
    figureHeightRatio: entry.figureHeightRatio,
    portraitPad: entry.portraitPad,
  };
}

/**
 * 解析 `'auto'`：有视口按视口（最接近的一种），没视口按档位默认。
 *
 * @param tier 设备档位
 * @param viewport 视口尺寸（像素）
 * @returns 实际比例
 */
function resolveAutoAspect(tier: DeviceTier, viewport?: { width: number; height: number }): ResolvedAspect {
  if (viewport !== undefined && viewport.width > 0 && viewport.height > 0) {
    const ratio = viewport.width / viewport.height;
    let best: ResolvedAspect = '16:9';
    let bestError = Number.POSITIVE_INFINITY;
    for (const key of Object.keys(ASPECT_VALUES) as ResolvedAspect[]) {
      const error = Math.abs(ratio - ASPECT_VALUES[key]) / ASPECT_VALUES[key];
      if (error < bestError) {
        bestError = error;
        best = key;
      }
    }
    return best;
  }
  return tier === 'low' ? '9:16' : '16:9';
}

/**
 * 解析构图**模式**（`ViewConfig.framing` 的 `'auto'`）。
 *
 * ⚠️ 竖屏（9:16）默认**留白**（否则人偶被裁）；横屏 / 方屏默认**撑满**。
 *
 * @param mode 请求的模式
 * @param aspect 实际比例（`resolveFraming` 的产物）
 * @returns 构图模式
 */
export function resolveFramingMode(mode: 'auto' | FramingMode, aspect: ResolvedAspect): FramingMode {
  if (mode !== 'auto') return mode;
  return aspect === '9:16' ? 'portrait_pad' : 'full';
}
