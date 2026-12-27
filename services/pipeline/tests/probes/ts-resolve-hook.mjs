// Node 的 ESM 解析钩子：把 TS 源码里的 `./x.js` 说明符改写成 `./x.ts`。
//
// 为什么需要它：仓库的 `packages/material/src/core/**` 用 `.js` 后缀写同目录的 TS 导入
// （TypeScript 的 ESM 惯例），而 node 的类型剥离（`--experimental-strip-types`）**不做**
// 这个后缀改写 → 直接 import 会 `ERR_MODULE_NOT_FOUND`。
//
// ⚠️ 本文件是**探针的一部分**（跨层校验：组包产物必须能被共享层的解析器读），
// 不是共享层的一部分 → 不受 `AGENTS.md` §4 的红线约束。
export function resolve(specifier, context, nextResolve) {
  if (specifier.startsWith('.') && specifier.endsWith('.js') && context.parentURL) {
    const url = new URL(specifier, context.parentURL);
    const tsUrl = new URL(url.href.replace(/\.js$/, '.ts'));
    try {
      const resolved = nextResolve(tsUrl.href, context);
      if (resolved && typeof resolved.url === 'string') {
        return { ...resolved, shortCircuit: true };
      }
    } catch {
      // 真的没有同名 .ts 文件 → 交回 node 的默认解析
    }
  }
  return nextResolve(specifier, context);
}
