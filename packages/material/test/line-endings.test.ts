/**
 * **行尾契约测试**（审计 AC6 · P3）—— 生成物与 fixture 的行尾**必须钉死**。
 *
 * ⚠️ **为什么要有这个文件**：Windows 的 `core.autocrlf=true` → 检出态 CRLF，
 *   而生成器写 LF → 跑一次门禁（它会**重新生成**类型与模型）后
 *   `git status --porcelain` 报**假 M**（内容逐字节一致，只是行尾不同）
 *   → 与「工作树必须干净」这条判据**自相矛盾**。
 *   → 修法是 `.gitattributes` 的 `text eol=lf`；**本文件守住那两行**：
 *   删掉 `.gitattributes` 的那两行 → **这里当场变红**。
 *
 * ⚠️ **判据分型**：本文件是**许可型 / 公式型**断言（不抛错，只比对内容）。
 */
import { execFileSync } from 'node:child_process';
import { readFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

import { describe, expect, it } from 'vitest';

/** 仓库根。 */
const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..', '..', '..');

/** 必须被钉成 LF 的**生成物**（门禁会重新生成它们）。 */
const GENERATED = [
  'packages/material/src/core/material.types.ts',
  'services/pipeline/src/pipeline/generated/material_models.py',
] as const;

/**
 * 读一个文本文件。
 *
 * @param relative 相对仓库根的路径
 * @returns 文件内容
 */
function read(relative: string): string {
  return readFileSync(resolve(ROOT, relative), 'utf8');
}

describe('行尾契约（审计 AC6）', () => {
  it('`.gitattributes` 把**两个生成物**钉成 `text eol=lf`', () => {
    const attributes = read('.gitattributes');
    for (const path of GENERATED) {
      expect(attributes).toMatch(
        new RegExp(`^${path.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')} text eol=lf$`, 'm'),
      );
    }
  });

  it('fixture 的 JSON 也钉成 `text eol=lf`（审计 AB1 的原口径）', () => {
    const attributes = read('.gitattributes');
    expect(attributes).toMatch(/^packages\/material\/fixtures\/\*\*\/\*\.json text eol=lf$/m);
  });

  it('TS 生成物的工作树副本**没有 CRLF**（→ 跑完门禁工作树仍然干净）', () => {
    const content = read('packages/material/src/core/material.types.ts');
    expect(content.includes('\r\n')).toBe(false);
  });

  it('Python 生成物的工作树副本**没有 CRLF**（审计 AD3 · P2：与 `text eol=lf` 的检出态一致）', () => {
    const content = read('services/pipeline/src/pipeline/generated/material_models.py');
    // ⚠️ **不再接受 CRLF**：生成器已改为写 LF，属性也要求 LF —— 三处必须一致，
    //   否则「跑完门禁后 `git status --porcelain` 为空」在**全新检出**上不成立（假 M）。
    expect(content.includes('\r')).toBe(false);
    expect(content.length).toBeGreaterThan(0);
  });

  it('两个生成物的工作树副本与**入库 blob 逐字节一致**（生成器产出 = 检出态 = blob）', () => {
    for (const path of GENERATED) {
      const blob = execFileSync('git', ['show', `HEAD:${path}`], { cwd: ROOT });
      const worktree = readFileSync(resolve(ROOT, path));
      expect(Buffer.compare(worktree, blob)).toBe(0);
    }
  });

  it('fixture 的 JSON 工作树副本也没有 CRLF', () => {
    const content = read('packages/material/fixtures/v1-full/package.json');
    expect(content.includes('\r\n')).toBe(false);
  });
});
