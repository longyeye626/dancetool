/**
 * **目录边界判定**（实施计划 **§11** · 阶段 ⑧ · **审计 CC6 · P3**）。
 *
 * ⚠️ **为什么不能用前缀比较**：`target.startsWith(base)` 会把
 *   「**兄弟目录同前缀**」（`.../materials/abc` 与 `.../materials/abc_secret`）
 *   **放行** → 目录穿越防护**形同虚设**（审计方实测：兄弟同前缀 → **200** 且送出了文件内容）。
 * → 正确口径 = **按路径段**判：`path.relative` 之后**不许以 `..` 开头**。
 */

import { isAbsolute, relative, sep } from 'node:path';

/**
 * **某个路径是不是在某个目录里**（**按路径段**判 · 不按字符串前缀）。
 *
 * @param baseDir 基准目录（**绝对路径**）
 * @param target 待判的路径（**绝对路径**）
 * @returns 在目录里（且**不是**目录本身）时为 `true`
 */
export function isInsideDirectory(baseDir: string, target: string): boolean {
  const rel = relative(baseDir, target);
  // ⚠️ **空** = 目标就是目录本身 → 那不是文件 → 不许放行。
  if (rel === '') return false;
  // ⚠️ **跨盘符**（Windows）→ `relative` 返回绝对路径 → 一律不许。
  if (isAbsolute(rel)) return false;
  // ⚠️ **按路径段判**（不是按字符串前缀）：`..` 与 `..\xxx` / `../xxx` 都出界；
  //   而 `..foo`（一个**恰好叫** `..foo` 的子文件）**合法** → 不许误伤。
  if (rel === '..') return false;
  if (rel.startsWith(`..${sep}`)) return false;
  return true;
}
