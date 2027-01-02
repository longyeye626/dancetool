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
import {
  existsSync,
  mkdirSync,
  readFileSync,
  readdirSync,
  renameSync,
  rmSync,
  statSync,
  writeFileSync,
} from 'node:fs';
import { join, relative } from 'node:path';

import { build } from 'vite';

import { HARNESS_BUILD_DIR, REPO_ROOT, TOOL_WEB_DIR, WEB_BUILD_DIR, WEB_DIR } from './paths.ts';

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
 * ⚠️ **缓存键必须在构建**之后**算**（第三十八轮 · 审计 **AK10 · P3** · TOCTOU）：
 *   原实现「构建**前**取哈希 → 构建**后**写哈希」→ **构建期间源码被改动**时，
 *   键（构建前）与产物（构建中读的源码）**互不对应** → 缓存可以长期服务一个
 *   **与当前源码不一致**的 bundle → 门禁 ① 于是**拿旧画面**跟基线比 → **假绿**。
 *   → 现在：**构建前取一次 → 构建 → 再取一次**；两次**不一致**（源码在构建期间变了）
 *     → **重建**（最多 3 次）；一直不一致 → **抛错判红**（不许拿旧 bundle 冒充新构建）。
 *   → **写键用「先写临时文件、再 rename」**（原子）→ 崩溃时不会留下半截键。
 *
 * @returns 是否真的重新构建了
 */
export async function ensureHarnessBuild(): Promise<boolean> {
  const hashFile = join(HARNESS_BUILD_DIR, '.build-hash');
  const indexFile = join(HARNESS_BUILD_DIR, 'harness.html');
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
        outDir: HARNESS_BUILD_DIR,
        emptyOutDir: true,
        target: 'es2022',
        minify: false,
        rollupOptions: {
          input: { harness: join(TOOL_WEB_DIR, 'harness.html') },
        },
      },
    });

    // ⚠️ **键在构建之后算**：只有「构建前后源码一致」时，键才真的对应**被构建的那份源码**。
    const after = sourceHash();
    if (after !== before) {
      console.warn(
        '渲染页构建：源码在构建期间发生了变化（第 ' +
          (attempt + 1) +
          ' 次）→ 重建（键与产物错位 = 假绿风险，审计 AK10）',
      );
      continue;
    }
    // ⚠️ **原子写**：先写临时文件，再 rename（崩溃不会留下半截键）。
    const tempFile = hashFile + '.tmp';
    writeFileSync(tempFile, `${after}\n`, 'utf8');
    renameSync(tempFile, hashFile);
    return true;
  }
  throw new Error(
    '渲染页构建：源码在连续 3 次构建期间持续变化 → **判红**（键与产物必然错位 → 不许拿旧 bundle 冒充新构建）',
  );
}

/**
 * **产品端构建产物**参与哈希的源码目录（产品端 + 共享渲染器）。
 *
 * ⚠️ **为什么要单独一份**：产品端与工具端渲染页是**两个不同的页面**（不同的入口 HTML），
 *   但**共用同一份共享渲染器** → 共享渲染器一改，**两端都要重建**。
 */
const PRODUCT_HASH_ROOTS = [join(WEB_DIR, 'src'), join(REPO_ROOT, 'packages', 'material', 'src')];

/** 产品端构建产物参与哈希的单个文件。 */
const PRODUCT_HASH_FILES = [
  join(WEB_DIR, 'index.html'),
  join(WEB_DIR, 'package.json'),
  join(REPO_ROOT, 'packages', 'material', 'package.json'),
];

/**
 * 算产品端源码内容的哈希（**构建缓存的键**）。
 *
 * @returns 十六进制哈希
 */
function productSourceHash(): string {
  const hash = createHash('sha256');
  const files = [
    ...PRODUCT_HASH_ROOTS.flatMap((dir) => listFiles(dir)),
    ...PRODUCT_HASH_FILES.filter((file) => existsSync(file)),
  ];
  for (const file of files) {
    hash.update(relative(REPO_ROOT, file));
    hash.update(readFileSync(file));
  }
  return hash.digest('hex');
}

/**
 * 确保**产品端**已构建（**幂等**：命中缓存就不重建）。
 *
 * ⚠️ **与 {@link ensureHarnessBuild} 同口径**：键在**构建之后**算（构建期间源码变了 → 重建），
 *   键用「先写临时文件、再 rename」原子落盘（崩溃不留半截键）。
 *
 * ⚠️ **构建目录在仓外**（`workspace/web-build`）→ vite **不会**自动清空它
 *   （outDir 不在 root 内 → vite 只警告不删）→ **清空由我们自己做**
 *   （否则旧产物会混进新构建 → 门禁比对到**过期页面** → 假绿）。
 *
 * @returns 是否真的重新构建了
 */
export async function ensureProductBuild(): Promise<boolean> {
  const hashFile = join(WEB_BUILD_DIR, '.build-hash');
  const indexFile = join(WEB_BUILD_DIR, 'index.html');
  for (let attempt = 0; attempt < 3; attempt += 1) {
    const before = productSourceHash();
    if (existsSync(hashFile) && existsSync(indexFile)) {
      if (readFileSync(hashFile, 'utf8').trim() === before) return false;
    }

    rmSync(WEB_BUILD_DIR, { recursive: true, force: true });
    mkdirSync(WEB_BUILD_DIR, { recursive: true });
    await build({
      configFile: join(WEB_DIR, 'vite.config.ts'),
      root: WEB_DIR,
      logLevel: 'warn',
      build: {
        outDir: WEB_BUILD_DIR,
        emptyOutDir: true,
        target: 'es2022',
        minify: false,
      },
    });

    const after = productSourceHash();
    if (after !== before) {
      console.warn(
        '产品端构建：源码在构建期间发生了变化（第 ' +
          (attempt + 1) +
          ' 次）→ 重建（键与产物错位 = 假绿风险）',
      );
      continue;
    }
    const tempFile = hashFile + '.tmp';
    writeFileSync(tempFile, `${after}\n`, 'utf8');
    renameSync(tempFile, hashFile);
    return true;
  }
  throw new Error(
    '产品端构建：源码在连续 3 次构建期间持续变化 → **判红**（键与产物必然错位 → 不许拿旧 bundle 冒充新构建）',
  );
}

