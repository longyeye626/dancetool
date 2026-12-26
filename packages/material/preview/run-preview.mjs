/**
 * **预览脚本的启动器** —— 注册 `./ts-resolve-hooks.mjs`（把 `.js` 的相对 import 指向 `.ts`），
 * 再跑真正的预览生成器（`./make-preview.ts`）。
 *
 * ⚠️ **为什么要有这一层**：Node 的类型剥离**不解析 `.js` → `.ts`** → 直接 `node make-preview.ts`
 *   会找不到 `'./errors.js'`。本启动器只做**这一件事**，不夹带别的逻辑。
 *
 * 用法（从仓根）：
 *   node packages/material/preview/run-preview.mjs
 */
import { registerHooks } from 'node:module';

import { resolve } from './ts-resolve-hooks.mjs';

registerHooks({ resolve });

await import('./make-preview.ts');
