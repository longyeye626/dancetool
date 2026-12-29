/**
 * **导出页的构建**（vite → `workspace/export/`）。
 *
 * ⚠️ **为什么用 vite**：仓里已经有它（工具端的构建器）→ **不新增打包器依赖**；
 *   导出页与工具页**用同一个 `@material/player`**（R10：同一份代码）。
 *
 * ⚠️ **带哈希缓存**：同一份源码反复构建没有意义 → 按**源码内容**算哈希，命中就跳过。
 */
import { createHash } from 'node:crypto';
import {
  existsSync,
  readFileSync,
  readdirSync,
  renameSync,
  statSync,
  writeFileSync,
} from 'node:fs';
import { join, relative } from 'node:path';

import { build } from 'vite';

import { REPO_ROOT, TOOL_WEB_DIR } from '../visual/paths.ts';

import { EXPORT_BUILD_DIR, EXPORT_PAGE_ENTRY, EXPORT_SRC_DIR } from './paths.ts';

/** 参与哈希的源码目录（**导出页 + 共享渲染器**）。 */
const HASH_ROOTS = [
  EXPORT_SRC_DIR,
  join(REPO_ROOT, 'packages', 'material', 'src'),
];

/** 参与哈希的单个文件。 */
const HASH_FILES = [
  EXPORT_PAGE_ENTRY,
  join(TOOL_WEB_DIR, 'package.json'),
  join(REPO_ROOT, 'packages', 'material', 'package.json'),
];

/**
 * 递归列目录下的文件（**排序** → 哈希与遍历顺序无关）。
 *
 * @param dir 目录
 * @returns 文件绝对路径列表
 */
function listFiles(dir: string): string[] {
  if (!existsSync(dir)) return [];
  const out: string[] = [];
  for (const entry of readdirSync(dir)) {
    const full = join(dir, entry);
    if (statSync(full).isDirectory()) {
      out.push(...listFiles(full));
      continue;
    }
    out.push(full);
  }
  return out.sort();
}

/**
 * 算源码内容的哈希（**构建缓存的键**）。
 *
 * @returns 十六进制哈希
 */
function sourceHash(): string {
  const hash = createHash('sha256');
  const files = [
    ...HASH_ROOTS.flatMap((dir) => listFiles(dir)),
    ...HASH_FILES.filter((file) => existsSync(file)),
  ];
  for (const file of files) {
    hash.update(relative(REPO_ROOT, file));
    hash.update(readFileSync(file));
  }
  return hash.digest('hex');
}

/**
 * 确保导出页已构建（**幂等**：命中缓存就不重建）。
 *
 * ⚠️ **键在构建之后算**（审计 **AK10 · P3** 的同款口径）：构建期间源码被改动
 * → 键与产物**错位** → 缓存长期服务一份**旧 bundle** → 导出画面与源码**不一致**
 * → **不报错**。→ 前后取两次，不一致就**重建**；一直不一致 → **抛错**。
 *
 * @returns 是否真的重新构建了
 */
export async function ensureExportBuild(): Promise<boolean> {
  const hashFile = join(EXPORT_BUILD_DIR, '.build-hash');
  const indexFile = join(EXPORT_BUILD_DIR, 'export.html');
  for (let attempt = 0; attempt < 3; attempt += 1) {
    const before = sourceHash();
    if (existsSync(hashFile) && existsSync(indexFile)) {
      if (readFileSync(hashFile, 'utf8').trim() === before) return false;
    }

    await build({
      configFile: false,
      root: TOOL_WEB_DIR,
      base: './',
      logLevel: 'warn',
      build: {
        outDir: EXPORT_BUILD_DIR,
        emptyOutDir: true,
        target: 'es2022',
        minify: false,
        rollupOptions: {
          input: { export: EXPORT_PAGE_ENTRY },
        },
      },
    });

    const after = sourceHash();
    if (after !== before) {
      console.warn(
        `导出页构建：源码在构建期间发生了变化（第 ${attempt + 1} 次）→ 重建（键与产物错位 = 假绿风险）`,
      );
      continue;
    }
    const tempFile = hashFile + '.tmp';
    writeFileSync(tempFile, `${after}\n`, 'utf8');
    renameSync(tempFile, hashFile);
    return true;
  }
  throw new Error('导出页构建：源码在连续 3 次构建期间持续变化 → **判红**（键与产物必然错位）');
}