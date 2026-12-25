/**
 * **呈现调色板 / 线宽** —— 共享常量表（**不含 ajv**）。
 *
 * ⚠️ **为什么调色板住在 core 而不是 player**（门禁 ⑬ 的「硬编码色值」扫描）：
 *   · 门禁 ⑬ 的色值规则**只扫 `packages/material/src/player/`**（`scripts/check.mjs` 的
 *     `HARDCODED_COLOR_RULES` + `isPlayer` 判定）→ 调色板若写在 player 里
 *     （**哪怕只写在 `resolvePresentation` 的默认值里**）**当场变红**；
 *   · 而「颜色必须来自 `resolvePresentation`」（`AGENTS.md` §4 / R8）要求颜色**有地方定义**；
 *   · player **只准 import `@material/material/core/model`**（门禁 ⑭ ② 的白名单）
 *     → 调色板只能住在 **core 的无 ajv 子路径**里。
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
