/**
 * **导出页的源码级守门**（实施计划 **§11** · 阶段 ⑧ · **T27**）。
 *
 * ⚠️ **为什么要有这个文件**：导出那一格有**两件事**是**源码级**的，
 *   而**单测**够不着（真跑要浏览器 + ffmpeg）：
 *
 * · **「画」与「读」必须在同一个 rAF 回调里**（§11.2）——
 *   WebGL 的 drawing buffer 在合成后即被清空 → 拆成两次 → **黑屏视频**，
 *   而且**不报错**（只是视频全黑）；
 * · **导出页不许有内联脚本** —— 门禁 ⑬ 扫的是「共享层 + 工具端 UI 的源码」，
 *   `*.html` 里的内联脚本**扫不到** → 内联脚本会**绕过**那两条禁令。
 *
 * ⚠️ **判据分型**：**拒绝型**（这些写法**不许**出现）。
 * ⚠️ **不锁措辞**：判据锚在**结构**上（同一个回调块里同时有「画」与「读」）
 *   → 注释怎么写、变量怎么改名都不影响。
 */
import { readFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

import { describe, expect, it } from 'vitest';

const TOOL_WEB_ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const MAIN_TS = resolve(TOOL_WEB_ROOT, 'src', 'export', 'main.ts');
const EXPORT_HTML = resolve(TOOL_WEB_ROOT, 'export.html');

/**
 * **取某个 `requestAnimationFrame(() => {` 回调块的正文**（按**大括号配平**切）。
 *
 * ⚠️ **为什么自己配平**：本仓**不新增依赖**（没有 TS 解析器）→
 * 而「画与读同回调」这件事**必须**判在**结构**上 → 按大括号切块是够用的最小手段。
 *
 * @param source 源码文本
 * @param startIndex `requestAnimationFrame(() => {` 的起始下标
 * @returns 回调块正文（不含开头那一句）
 */
function rAFCallbackBody(source: string, startIndex: number): string {
  const open = source.indexOf('{', startIndex);
  expect(open, 'rAF 回调必须有花括号').toBeGreaterThan(-1);
  let depth = 0;
  for (let index = open; index < source.length; index += 1) {
    const char = source[index];
    if (char === '{') depth += 1;
    else if (char === '}') {
      depth -= 1;
      if (depth === 0) return source.slice(open + 1, index);
    }
  }
  throw new Error('rAF 回调的花括号没配平');
}

/** 导出页的源码文本（**模块级** · 两个 describe 都要用）。 */
const source = readFileSync(MAIN_TS, 'utf8');

describe('导出页的源码级守门（§11.2 · 同一 rAF 回调）', () => {
  it('**「画」与「读」在同一个 rAF 回调里**（拆开 = 黑屏视频）', () => {
    const rafIndex = source.indexOf('requestAnimationFrame(() => {');
    expect(rafIndex, '导出页必须用 rAF 驱动逐帧渲染').toBeGreaterThan(-1);
    const body = rAFCallbackBody(source, rafIndex);
    expect(body, '「画」（renderAt）必须在 rAF 回调里').toContain('renderAt(');
    expect(body, '「读」（readPixels）必须在**同一个** rAF 回调里').toContain('readPixels(');
  });

  it('**读像素只发生一次**（不许在回调外再读一次）', () => {
    // ⚠️ **先去掉注释**（注释里提到 `readPixels()` 不算调用点）。
    const code = source.replace(/\/\*[\s\S]*?\*\//g, '').replace(/\/\/[^\n]*/g, '');
    const all = code.split('readPixels(').length - 1;
    const glCalls = code.split('gl.readPixels(').length - 1;
    const definitions = code.split('function readPixels(').length - 1;
    // ⚠️ **只数「真调用」**：`gl.readPixels(...)` 是 WebGL 的 API · `function readPixels(` 是定义。
    expect(all - glCalls - definitions, '读像素的调用点必须唯一').toBe(1);
  });

  it('队形图走**共享层**的 drawFormation（R10 · 第二个消费者）', () => {
    expect(source).toContain('drawFormation(');
    expect(source).toContain("from '@material/material/player'");
  });
});

describe('导出页不许有内联脚本（门禁 ⑬ 扫不到 html 文件）', () => {
  const html = readFileSync(EXPORT_HTML, 'utf8');

  it('每个 script 标签都**只**有 src（没有内联正文）', () => {
    const scriptTags = html.match(/<script[^>]*>/g) ?? [];
    expect(scriptTags.length, '导出页必须有一个模块脚本').toBeGreaterThan(0);
    for (const tag of scriptTags) {
      expect(tag, '脚本标签不许带内联正文').not.toMatch(/>[^<]/);
      expect(tag, '脚本必须走 src（不许内联）').toContain('src=');
    }
  });

  it('导出页**不挂 Overlay、不开置信度高亮**（R15 · 视频里只烧画面）', () => {
    expect(source).toContain('confidenceHighlight: false');
    expect(source).not.toContain('JointHandleOverlay');
  });
});