/**
 * **编辑台的人偶画布必须真的挂上去**（审计 **CB1 · P1** · 主会话人眼 + DOM 取证）。
 *
 * ⚠️ **这条守卫守的是什么**：共享层 player 的「getCanvas」是**唯一**创建 canvas 与
 *   WebGL 渲染器的地方（**懒创建**）→ 宿主**不调它** → renderAt 里
 *   「渲染器存在时才算画」**永远不成立** → **人偶面板一片空白**（DOM 里连 canvas
 *   都没有）**而且不报错**。渲染页与导出页都调了 → **只有编辑台漏过**。
 *
 * ⚠️ **为什么单测够不着**：本仓**无 jsdom** 且**不新增依赖** → 组件渲染不出来 →
 *   判据只能落在**源码结构**上（与 export-page-guards.test.ts 同款做法）。
 */
import { readFileSync, readdirSync } from 'node:fs';
import { dirname, join, relative, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

import { describe, expect, it } from 'vitest';

const TOOL_WEB_ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const SRC_ROOT = resolve(TOOL_WEB_ROOT, 'src');
const SESSION_TS = resolve(SRC_ROOT, 'editor', 'use-editor-session.ts');

/**
 * **剥掉注释**（只看真代码）。
 *
 * ⚠️ **为什么**：文件头的说明里就写着 renderAt 等 API 名 → 不剥注释，
 *   「调用点顺序」这类判据会被注释里的字面量顶掉。
 *
 * @param source 源码文本
 * @returns 去掉注释后的文本
 */
function codeOnly(source: string): string {
  return source.replace(/\/\*[\s\S]*?\*\//g, '').replace(/\/\/[^\n]*/g, '');
}

/**
 * **递归列出 src 下的所有 .ts / .tsx**（绝对路径）。
 *
 * @param dir 目录
 * @returns 文件路径清单
 */
function listSourceFiles(dir: string): readonly string[] {
  const out: string[] = [];
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    const full = join(dir, entry.name);
    if (entry.isDirectory()) out.push(...listSourceFiles(full));
    else if (entry.name.endsWith('.ts') || entry.name.endsWith('.tsx')) out.push(full);
  }
  return out;
}

describe('编辑台的人偶画布（审计 CB1 · P1）', () => {
  const code = codeOnly(readFileSync(SESSION_TS, 'utf8'));

  it('编辑台的播放器**必须**调 getCanvas（不调 = 人偶永远不出画）', () => {
    expect(code, '编辑台必须拿一次 canvas').toContain('getCanvas(');
  });

  it('getCanvas 必须在**第一次 renderAt 之前**（顺序反了 = 第一帧是黑的）', () => {
    const canvasAt = code.indexOf('getCanvas(');
    const renderAt = code.indexOf('renderAt(');
    expect(canvasAt, '编辑台必须拿一次 canvas').toBeGreaterThan(-1);
    expect(renderAt, '编辑台必须出画').toBeGreaterThan(-1);
    expect(canvasAt, '先挂画布，再出第一帧').toBeLessThan(renderAt);
  });

  it('**凡**建播放器的宿主**都必须**调 getCanvas（通用守卫 · 逐文件）', () => {
    const hosts = listSourceFiles(SRC_ROOT).filter((file) =>
      codeOnly(readFileSync(file, 'utf8')).includes('createPlayer('),
    );
    expect(hosts.length, '至少有一个宿主建播放器').toBeGreaterThan(0);
    for (const file of hosts) {
      expect(
        codeOnly(readFileSync(file, 'utf8')),
        relative(TOOL_WEB_ROOT, file) + ' 建了播放器就必须调 getCanvas',
      ).toContain('getCanvas(');
    }
  });

  it('画布**必须**按容器尺寸自适应（容器变了、画布不变 = 人偶被拉伸）', () => {
    expect(code, '编辑台必须按容器尺寸自适应').toMatch(/ResizeObserver|resize\(\)/);
  });
});
