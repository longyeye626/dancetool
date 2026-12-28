/**
 * **前端「来源类型」只许有一份**（审计 `AUDIT.md` §0.84「T22 开工前置清单」第 6 条 · P3）。
 *
 * ⚠️ **病灶**：`api/client.ts` 与 `app/importForm.ts` **各有一份**来源类型的联合类型
 *   （两个取值的联合）→ 新增来源类型时**两处都会漏**
 *   → 两层各说各话、且**不报错**（审计 §0.84 第 7 条实测）。
 *   → 现在**只留一份**（唯一出处 = `api/client.ts`），本用例**守着**这件事。
 *
 * ⚠️ **判据分型**：本文件是**许可型 + 计数型**断言（不是「抛了就算」）。
 */
import { readFileSync, readdirSync } from 'node:fs';
import { dirname, join, relative, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

import { describe, expect, it } from 'vitest';

import { SOURCE_KINDS } from '../src/api/client';

/** 仓根（本文件在 `tool-web/test/` 下 → 上三层）。 */
const REPO_ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..', '..');

/** 扫描时跳过的目录名（依赖 / 构建产物 / 运行时数据）。 */
const SKIP_DIRS = new Set([
  'node_modules',
  'dist',
  '.git',
  '.venv',
  '__pycache__',
  'workspace',
  'coverage',
]);

/**
 * **要数的那个字面量**（来源类型的联合类型）。
 *
 * ⚠️ **为什么在这里拼出来、而不是直接写**：本用例要断言「这个字面量**全仓只出现一次**」
 *   → **本文件自己不许含它**（否则就把自己算成第二份）→ 用三段拼出来。
 */
const UNION_LITERAL = ["'url'", '|', "'local'"].join(' ');

/** 双引号写法（同样只许「一处」—— 唯一出处用的是单引号）。 */
const UNION_LITERAL_DOUBLE = ['"url"', '|', '"local"'].join(' ');

/**
 * 收集仓内**全部** TypeScript 源文件（相对仓根 · POSIX 路径）。
 *
 * @returns 相对路径列表（按路径排序）
 */
function collectTsSources(): string[] {
  const out: string[] = [];
  const walk = (dir: string): void => {
    let entries;
    try {
      entries = readdirSync(dir, { withFileTypes: true });
    } catch {
      return;
    }
    for (const entry of entries) {
      if (entry.isDirectory()) {
        if (SKIP_DIRS.has(entry.name)) continue;
        walk(join(dir, entry.name));
      } else if (entry.isFile() && /\.tsx?$/.test(entry.name)) {
        out.push(relative(REPO_ROOT, join(dir, entry.name)).split('\\').join('/'));
      }
    }
  };
  walk(REPO_ROOT);
  return out.sort();
}

/**
 * 某个字面量在仓内出现的位置（`相对路径:行号`）。
 *
 * @param needle 要数的字面量
 * @returns 命中位置列表
 */
function findOccurrences(needle: string): string[] {
  const hits: string[] = [];
  for (const file of collectTsSources()) {
    const lines = readFileSync(join(REPO_ROOT, file), 'utf8').split(/\r?\n/);
    lines.forEach((line, index) => {
      if (!line.includes(needle)) return;
      hits.push(`${file}:${index + 1}`);
    });
  }
  return hits;
}

describe('前端来源类型 · 字面量只许有一份（审计 §0.84 前置清单第 6 条）', () => {
  it('联合类型字面量全仓**只出现一次**（唯一出处 = tool-web/src/api/client.ts）', () => {
    const hits = findOccurrences(UNION_LITERAL);
    // ⚠️ **只断言「哪一处」，不断言行号**（行号会随注释改动漂移 → 那是**与本用例无关**的失败）。
    expect(hits.length).toBe(1);
    expect(hits[0]?.split(':')[0]).toBe('tool-web/src/api/client.ts');
  });

  it('双引号写法**一次都不许有**（避免同一份口径写成两种引号）', () => {
    expect(findOccurrences(UNION_LITERAL_DOUBLE)).toEqual([]);
  });

  it('取值机数组 = 那一份字面量的取值（改一处就要改另一处）', () => {
    expect([...SOURCE_KINDS]).toEqual(['url', 'local']);
  });

  it('app/importForm.ts **不再**自己定义 SourceKind（改成从唯一出处 import）', () => {
    const source = readFileSync(join(REPO_ROOT, 'tool-web', 'src', 'app', 'importForm.ts'), 'utf8');
    expect(source).not.toContain(`export type SourceKind =`);
    expect(source).toContain(`import type { SourceKind } from '../api/client';`);
  });
});
