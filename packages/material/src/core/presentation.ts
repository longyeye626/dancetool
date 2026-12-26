/**
 * **呈现调色板 / 线宽** —— 共享常量表（**不含 ajv**）。
 *
 * ⚠️ **为什么调色板住在 core 而不是 player**（门禁 ⑬ 的「硬编码色值」扫描）：
 *   · 门禁 ⑬ 的色值规则**扫描共享层全量**（core + player + tool；审计 AD4 · P2）→
 *     调色板里的具体色值**必须登记在显式豁免登记表里**（`scripts/check.mjs` 的 `COLOR_EXEMPTIONS`）；
 *   · 豁免的**范围由登记表明写**（起止标记块，见下方 `>>> THEME_COLORS` / `<<< THEME_COLORS`）→
 *     调色板**声明块之外**出现色值**照样变红**（审计 AE1 / AE2：范围不得靠「猜」）；
 *   · 而「颜色必须来自 `resolvePresentation`」（`AGENTS.md` §4 / R8）要求颜色**有地方定义**；
 *   · player **只准 import `@material/material/core/model`**（门禁 ⑭ 的白名单）
 *     → 调色板住在 core 时，player 通过**同一个公开子路径**拿到它，**不拖 ajv**。
 *   → 结论：**调色板是数据，不是渲染行为** —— 渲染器只**读**它，绝不写死它。
 *
 * ⚠️ **色值本身当然是「写死的常量」** —— 那是**主题的定义**（R8 禁的是「把渲染参数写进素材包」，
 *   不是「主题没有具体颜色」）。每种主题的具体色值**只此一份**，渲染器与导出流程共用同一份。
 *
 * ⚠️ **本文件不得 import `ajv` / schema JSON**（门禁 ⑭ ①）—— 它只是常量表。
 */

/** 设备档位（低端机 / 中端机 / 高端机）—— 呈现降级的唯一依据。 */
export type DeviceTier = 'low' | 'mid' | 'high';

/** 主题名（`dark` / `light` / `paper`）。 */
export type ThemeName = 'dark' | 'light' | 'paper';

/** 一种主题的全部颜色（**十六进制字符串**）。 */
export interface ThemeColors {
  /** 背景色（`background = 'none'` 时**不进包**、由宿主决定；这里给的是「若用纯色背景」的色值）。 */
  readonly background: string;
  /** 中性部件（躯干 / 头）的颜色。 */
  readonly figure: string;
  /** **解剖学左侧**的颜色（红系）—— 颜色**始终**标记解剖学左右，镜像时不换边。 */
  readonly left: string;
  /** **解剖学右侧**的颜色（蓝系）。 */
  readonly right: string;
  /** 地面投影的颜色（淡）。 */
  readonly groundShadow: string;
  /** 低置信度高亮的颜色。 */
  readonly highlight: string;
}

// >>> THEME_COLORS
// ⚠️ **这两个标记必须各自独占一行**（门禁 ⑬ 的豁免范围**由登记表明写** —— 审计 AE2 · P2：
//   旧实现靠「声明块之后第一行 `};`」猜终点 → 收尾写法一变（`} as const;`）→ 豁免静默退化成整文件）。
//   范围 = 两个标记**之间**的行；标记之外出现色值**照样变红**。
/** 三种主题的调色板（`dark` 是 deviceTier 的默认主题）。 */
export const THEME_COLORS: Record<ThemeName, ThemeColors> = {
  dark: {
    background: '#14161a',
    figure: '#e8eaed',
    left: '#e5484d',
    right: '#3b82f6',
    groundShadow: '#0b0d10',
    highlight: '#f5a524',
  },
  light: {
    background: '#f5f6f8',
    figure: '#1c1f24',
    left: '#d13438',
    right: '#2563eb',
    groundShadow: '#c9ccd2',
    highlight: '#b45309',
  },
  paper: {
    background: '#f7f4ec',
    figure: '#2b2a26',
    left: '#b23b3b',
    right: '#2f5d9e',
    groundShadow: '#d8d2c4',
    highlight: '#8a5a1a',
  },
};
// <<< THEME_COLORS

/**
 * 线宽（**绝对 px**，不是视口比例 —— `AGENTS.md` §9）。
 *
 * ⚠️ 小屏糊、大屏粗的病根就是「线宽随视口比例走」→ 这里**每档一个绝对值**。
 */
export const STROKE_WIDTHS_PX: Record<DeviceTier, number> = {
  low: 3,
  mid: 4,
  high: 5,
};
