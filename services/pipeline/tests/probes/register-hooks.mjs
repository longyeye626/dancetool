// 注册上面的解析钩子（node ≥ 22.15 的同步版 `registerHooks`）。
import { registerHooks } from 'node:module';
import { resolve } from './ts-resolve-hook.mjs';

registerHooks({ resolve });
