/**
 * **Node 的 resolve 钩子** —— 把源码里的 `./xxx.js` 指向同名的 `./xxx.ts`。
 *
 * ⚠️ **为什么需要它**：本仓库的 TS 源码用 **ESM 的 `.js` 扩展名**写相对 import
 *   （`import { ... } from './errors.js'`）—— 那是**编译产物**的写法。
 *   Node 的**类型剥离**（`node xxx.ts`）**不解析 `.js` → `.ts`**（与 `tsc` 的行为不同）
 *   → 直接 `node` 跑会报 `ERR_MODULE_NOT_FOUND`。
 *   → 本钩子只在**同名的 `.ts` 确实存在**时改写（**不猜、不兜底**）→ 其余照常解析。
 *
 * ⚠️ **只影响预览脚本**（不参与门禁、不进共享层）。
 */
import { existsSync } from 'node:fs';
import { dirname, resolve as resolvePath } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

/**
 * 解析钩子（**同步** —— `module.registerHooks()` 的形状）。
 *
 * @param {string} specifier 请求的说明符
 * @param {{ parentURL?: string }} context 解析上下文
 * @param {(specifier: string, context: unknown) => unknown} nextResolve 下一步
 * @returns 解析结果
 */
export function resolve(specifier, context, nextResolve) {
  const parentURL = context?.parentURL;
  if (
    typeof parentURL === 'string' &&
    (specifier.startsWith('./') || specifier.startsWith('../')) &&
    specifier.endsWith('.js')
  ) {
    const candidate = resolvePath(
      dirname(fileURLToPath(parentURL)),
      `${specifier.slice(0, -3)}.ts`,
    );
    if (existsSync(candidate)) {
      return { url: pathToFileURL(candidate).href, shortCircuit: true };
    }
  }
  return nextResolve(specifier, context);
}
