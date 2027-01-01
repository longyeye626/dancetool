/**
 * **队形图的呈现参数与底色**（**唯一一份推导** · 工具台与导出端**共用**）。
 *
 * ⚠️ **为什么要有这个文件**（审计 **CB2 · P3**）：导出端（`formation.png`）与工具端
 *   （编辑台的队形图面板）**都要**用**同一套**颜色与**同一块**底色
 *   → 两处各写一份 → **迟早分叉**（一边纸底、一边黑底 · 且**不报错**）
 *   → 这里**导出成一份** → 两端**都调它** → 分叉**物理上不可能**（R10 的「一份实现」）。
 *
 * ⚠️ **底色从哪来**：**取自 \`resolvePresentation\` 的调色板**（\`ThemeColors.background\`）
 *   → **不许**在工具端写死色值（R8 · 门禁 ⑬）→ 主题一改，底色**跟着改**。
 *
 * ⚠️ **为什么主题是 \`paper\`**：\`formation.png\` 是**分享卡片**
 *   → 深色主题的**近白前景**（\`#e8eaed\`）落到**白底**上只有 **1.21:1** → **整体消失**
 *   （审计方实测 · 附录 ZBT.5）→ 纸底主题的四个信息色对白底 / 纸底**均 ≥ 3:1**
 *   （数字见计划 **§7.16.2** 的判据 **B2**）。
 */

import {
  createViewState,
  resolveFormationPresentation,
  resolvePresentation,
  type FormationPresentation,
} from '@material/material/player';

/** **队形图的主题**（**两端同一份** · 审计 **CB2 · P3**）。 */
export const FORMATION_THEME = 'paper' as const;

/** **队形图的呈现参数 + 底色**（**成对** · 少了底色就会退回透明底）。 */
export interface FormationThemePresentation {
  /** 队形图专用呈现参数（颜色 / 线宽 / 字号）。 */
  readonly presentation: FormationPresentation;
  /** **底色**（**不透明** · 取自调色板 · **不许写死**）。 */
  readonly background: string;
}

/**
 * 推导队形图的**呈现参数**与**底色**（**纯函数** · 导出端与工具端**共用这一份**）。
 *
 * ⚠️ **为什么用 \`createViewState({})\` 而不是复用宿主的 viewState**：队形图**不镜像**
 *   （俯视队形图永远是「正上方俯视 · 非镜像」）→ 宿主 viewState 里的 \`mirror\` 对它**无效**
 *   → 只需要**主题** → 这里**只锁主题**，其余一律取档位默认（**两端必然一致**）。
 *
 * @returns 呈现参数与底色
 */
export function resolveFormationThemePresentation(): FormationThemePresentation {
  const resolved = resolvePresentation(
    { ...createViewState({}), theme: FORMATION_THEME },
    'high',
  );
  return {
    presentation: resolveFormationPresentation(resolved),
    background: resolved.colors.background,
  };
}