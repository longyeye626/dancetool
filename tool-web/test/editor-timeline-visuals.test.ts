/**
 * **时间轴的视觉规格**（计划 §7.3 · 审计 **BS5 · P3**）。
 *
 * ⚠️ **为什么只能静态核对 + 逻辑侧**：本仓**没有 jsdom**、**不新增依赖**
 *   → 组件渲染不出来 → 「交替底色」「菱形标记」这两条只能这样验：
 *   ① **逻辑侧** = 纯函数 `eightCountClassName()` 的输出（**可证伪**）；
 *   ② **样式侧** = 读 `editor.css` 的**规则文本**（**静态源码核对**）。
 * ⚠️ **没人眼验证**：本机浏览器 MCP 不可用 → 这两个效果**本仓无人看过**
 *   → 结论只到「规则在位」，**不声称**「界面上一定好看 / 一定对」。
 */
import { readFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

import { describe, expect, it } from 'vitest';

import { eightCountClassName } from '../src/editor/timeline-edit';

/**
 * 编辑台样式表（**剥掉注释** —— 注释里会提到选择器本身）。
 */
const CSS_SOURCE = readFileSync(
  resolve(dirname(fileURLToPath(import.meta.url)), '..', 'src', 'app', 'editor.css'),
  'utf8',
)
  .replace(/\/\*[\s\S]*?\*\//g, '');

/**
 * 时间轴面板的源码（**剥掉注释** —— 注释里会提到类名本身）。
 */
const PANE_SOURCE = readFileSync(
  resolve(dirname(fileURLToPath(import.meta.url)), '..', 'src', 'panes', 'TimelinePane.tsx'),
  'utf8',
)
  .replace(/\/\*[\s\S]*?\*\//g, '')
  .replace(/^\s*\/\/.*$/gm, '');

/**
 * 取一条 CSS 规则的**声明块**（取**第一处**匹配）。
 *
 * @param selector 选择器
 * @returns 声明块文本（没有则空串）
 */
function cssBlock(selector: string): string {
  const escaped = selector.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  const match = CSS_SOURCE.match(new RegExp(escaped + '\\s*\\{([^}]*)\\}'));
  return match?.[1] ?? '';
}

describe('时间轴的视觉规格（静态源码核对 · 计划 §7.3）', () => {
  it('8 拍组**相邻两组底色相间**（逻辑侧 · 奇数下标带交替底色）', () => {
    expect(eightCountClassName(0)).not.toContain('timeline__band--eight--alt');
    expect(eightCountClassName(1)).toContain('timeline__band--eight--alt');
    expect(eightCountClassName(2)).not.toContain('timeline__band--eight--alt');
    expect(eightCountClassName(3)).toContain('timeline__band--eight--alt');
  });

  it('样式表里有 `.timeline__band--eight--alt` 且**给了底色**', () => {
    const block = cssBlock('.timeline__band--eight--alt');
    expect(block).not.toBe('');
    expect(block).toMatch(/background\s*:/);
  });

  it('队形变化点是**菱形**（`transform: rotate(45deg)`）', () => {
    const block = cssBlock('.timeline__marker--formation');
    expect(block).not.toBe('');
    expect(block).toMatch(/transform\s*:\s*rotate\(45deg\)/);
  });

  it('菱形**是正方形**（宽 = 高）且**没有圆角**', () => {
    const block = cssBlock('.timeline__marker--formation');
    const width = block.match(/\bwidth\s*:\s*(\d+)px/)?.[1];
    const height = block.match(/\bheight\s*:\s*(\d+)px/)?.[1];
    expect(width).toBeDefined();
    expect(width).toBe(height);
    expect(block).toMatch(/border-radius\s*:\s*0/);
  });

  it('面板**真的用**了 `eightCountClassName`（不许「写了没接上」）', () => {
    expect(PANE_SOURCE).toContain('eightCountClassName(index)');
  });
});
