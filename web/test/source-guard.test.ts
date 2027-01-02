/**
 * **源码级守卫**（产品端不许自己另写一份）。
 *
 * ⚠️ **为什么要有它**：R10「共享渲染器由工具与产品共用同一份代码」——
 *   产品端一旦**自己**解析包 / 自己算帧号 / 自己画人偶 → 「工具所见 ≠ 用户所见」且**不报错**。
 *
 * ⚠️ **先剥注释再匹配**（审计 J4 的同款坑）：源码里**写着禁令本身**的注释
 *   （「不许 `performance.now()`」）会被 naive 扫描当成违规 → **假红**。
 */
import { readdirSync, readFileSync, statSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

import { describe, expect, it } from 'vitest';

/**
 * 读产品端的一个源文件。
 *
 * @param relative 相对 `web/src/` 的路径
 * @returns 源码文本
 */
function readSource(relative: string): string {
  return readFileSync(fileURLToPath(new URL('../src/' + relative, import.meta.url)), 'utf8');
}

/**
 * 收集产品端 `src/` 下的全部源文件（**已剥注释**）。
 *
 * @param dir 目录（URL）
 * @returns 源码文本列表
 */
function collectSources(dir: URL = new URL('../src/', import.meta.url)): string[] {
  const out: string[] = [];
  for (const entry of readdirSync(dir)) {
    const child = new URL(entry + '/', dir);
    if (statSync(child).isDirectory()) {
      out.push(...collectSources(child));
      continue;
    }
    if (entry.endsWith('.ts') || entry.endsWith('.tsx')) {
      out.push(stripComments(readFileSync(child, 'utf8')));
    }
  }
  return out;
}

/**
 * 去掉注释（块注释 + 行注释）；**字符串不动**。
 *
 * ⚠️ 这是本仓的老坑（审计 J4）：naive 扫描会把**红线注释自身**当成违规 → 假红。
 *
 * @param text 源码文本
 * @returns 去掉注释后的文本
 */
function stripComments(text: string): string {
  return text.replace(/\/\*[\s\S]*?\*\//g, '').replace(/\/\/[^\n]*/g, '');
}

describe('产品端的源码级守卫', () => {
  it('读包**必须**走共享层的 readMaterial（不许自己写解析器）', () => {
    const source = readSource('material/load.ts');
    expect(source).toContain('readMaterial');
    expect(source).toContain('@material/material/core/model');
  });

  it('出画**必须**走共享渲染器 @material/player', () => {
    const source = readSource('player/StagePlayer.tsx');
    expect(source).toContain('@material/material/player');
    expect(source).toContain('createPlayer');
  });

  it('**不许**在产品端自己算帧号（换算统一走共享层）', () => {
    for (const source of collectSources()) {
      expect(source).not.toMatch(/\bframeAt\s*\(/);
    }
  });

  it('**不许**在产品端自取时钟（时钟由宿主注入 · rAF 时间戳）', () => {
    for (const source of collectSources()) {
      expect(source).not.toMatch(/performance\s*\.\s*now/);
      expect(source).not.toMatch(/Date\s*\.\s*now/);
      expect(source).not.toMatch(/new\s+Date\s*\(\s*\)/);
    }
  });

  it('**不许**用 Math.random（渲染与读包都要可复现）', () => {
    for (const source of collectSources()) {
      expect(source).not.toMatch(/Math\s*\.\s*random/);
    }
  });
});
