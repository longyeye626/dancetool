/**
 * **依赖版本一致性**（审计 AD8 · P3）—— **类型与运行期必须同版本**。
 *
 * ⚠️ **为什么要有这条**：`@types/three@0.188.0` 配 `three@0.187.0` 时，
 *   TypeScript 会**放行**只存在于 0.188 的方法 → **运行期才炸**（不报错，直到运行）。
 *   → 这里直接读**装在磁盘上的两个版本号**并断言**相等**。
 *
 * ⚠️ **读的是安装后的真实版本**（不是 package.json 里的范围）——
 *   范围写着 `^0.187.0` 不代表装的就是 0.187.x。
 */
import { existsSync, readFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

import { describe, expect, it } from 'vitest';

/** `@material/material` 包目录。 */
const PACKAGE_ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..');
/** 仓库根目录。 */
const REPO_ROOT = resolve(PACKAGE_ROOT, '..', '..');

/**
 * 读一个 JSON 文件（**未知形状** → 收窄，不许 `any`）。
 *
 * @param path 绝对路径
 * @returns 解析结果
 */
function readJson(path: string): unknown {
  return JSON.parse(readFileSync(path, 'utf8')) as unknown;
}

/**
 * 取一个对象里的字符串字段（收窄用）。
 *
 * @param value 未知值
 * @param key 键名
 * @returns 字符串值（没有则 `undefined`）
 */
function stringField(value: unknown, key: string): string | undefined {
  if (typeof value !== 'object' || value === null) return undefined;
  const record = value as Record<string, unknown>;
  const field = record[key];
  return typeof field === 'string' ? field : undefined;
}

/**
 * 取一个依赖版本范围里的 `major.minor`（例如 `^0.187.0` → `0.187`）。
 *
 * @param range 版本范围
 * @returns `major.minor`
 */
function majorMinor(range: string): string {
  const match = /(\d+)\.(\d+)/.exec(range);
  if (match === null) throw new Error(`版本范围里看不出 major.minor：${range}`);
  return `${match[1]}.${match[2]}`;
}

/**
 * 取**装在磁盘上**的某个包版本。
 *
 * ⚠️ **两条候选路径**：包自己的 `node_modules`（pnpm 会建软链）→ 仓库根的 `node_modules`。
 *
 * @param name 包名（可带 scope）
 * @returns 版本号
 */
function installedVersion(name: string): string {
  const parts = name.split('/');
  const candidates = [
    resolve(PACKAGE_ROOT, 'node_modules', ...parts, 'package.json'),
    resolve(REPO_ROOT, 'node_modules', ...parts, 'package.json'),
  ];
  for (const candidate of candidates) {
    if (!existsSync(candidate)) continue;
    const version = stringField(readJson(candidate), 'version');
    if (version !== undefined) return version;
  }
  throw new Error(`找不到 ${name} 的安装版本（查过：${candidates.join('、')}）`);
}

describe('依赖版本一致性（审计 AD8）', () => {
  it('**@types/three 与运行期 three 同版本**（类型不得放行运行期不存在的方法）', () => {
    // ⚠️ **按 major.minor 比较**（审计 AE8 · P3）：两者的发版节奏**不必逐补丁同步**
    //   → 用精确相等会在 `@types/three` 发了补丁版而 `three` 没发时**假红**，
    //   把「类型放行运行期不存在的方法」这条判据**稀释成一次无关的卡顿**。
    //   口径与下一条断言**一致**（都用 major.minor）。
    expect(majorMinor(installedVersion('@types/three'))).toBe(majorMinor(installedVersion('three')));
  });

  it('package.json 里声明的版本范围也是**同一个 major.minor**', () => {
    const manifest = readJson(resolve(PACKAGE_ROOT, 'package.json'));
    const dependencies = manifest as { dependencies?: Record<string, string> };
    const devDependencies = manifest as { devDependencies?: Record<string, string> };
    const three = dependencies.dependencies?.['three'];
    const types = devDependencies.devDependencies?.['@types/three'];
    expect(three).toBeDefined();
    expect(types).toBeDefined();
    expect(majorMinor(types as string)).toBe(majorMinor(three as string));
  });
});
