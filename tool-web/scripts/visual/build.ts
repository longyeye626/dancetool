/**
 * **渲染页的构建**（vite → `workspace/harness/`）。
 *
 * ⚠️ **为什么用 vite**：仓里已经有它（工具端的构建器）→ **不新增打包器依赖**；
 *   渲染页与工具页**用同一个 `@material/player`**（R10：同一份代码）。
 *
 * ⚠️ **带哈希缓存**：同一份源码反复构建没有意义（门禁要跑两次：比对 + 镜像守门）
 *   → 按**源码内容**算哈希，命中就跳过构建。
 */
import { createHash } from 'node:crypto';
import { existsSync, readFileSync, readdirSync, statSync, writeFileSync } from 'node:fs';
import { join, relative } from 'node:path';

import { build } from 'vite';

import { HARNESS_BUILD_DIR, REPO_ROOT, TOOL_WEB_DIR } from './paths.ts';

/** 参与哈希的源码目录（**渲染页 + 共享渲染器**）。 */
const HASH_ROOTS = [
  join(TOOL_WEB_DIR, 'src', 'harness'),
  join(REPO_ROOT, 'packages', 'material', 'src'),
];

/** 参与哈希的单个文件。 */
const HASH_FILES = [
  join(TOOL_WEB_DIR, 'harness.html'),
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
 * 确保渲染页已构建（**幂等**：命中缓存就不重建）。
 *
 * @returns 是否真的重新构建了
 */
export async function ensureHarnessBuild(): Promise<boolean> {
  const hashFile = join(HARNESS_BUILD_DIR, '.build-hash');
  const hash = sourceHash();
  const indexFile = join(HARNESS_BUILD_DIR, 'harness.html');
  if (existsSync(hashFile) && existsSync(indexFile)) {
    if (readFileSync(hashFile, 'utf8').trim() === hash) return false;
  }

  await build({
    configFile: false,
    root: TOOL_WEB_DIR,
    base: './',
    logLevel: 'warn',
    build: {
      outDir: HARNESS_BUILD_DIR,
      emptyOutDir: true,
      target: 'es2022',
      minify: false,
      rollupOptions: {
        input: { harness: join(TOOL_WEB_DIR, 'harness.html') },
      },
    },
  });

  writeFileSync(hashFile, `${hash}\n`, 'utf8');
  return true;
}
